# 需求设计：日志切换到 loguru 并统一加时间戳

| 项 | 内容 |
|---|---|
| 状态 | 已实现，待提交 |
| 日期 | 2026-12-01（Asia/Shanghai） |
| 基线提交 | bc7de94 |
| 关联验证记录 | [../verify/logging-loguru.md](../verify/logging-loguru.md) |
| 变更范围 | `main.py`、`src/utils/common_logger.py`、`src/mcp_runtime/app.py`、`src/mcp_management/services/tool_service.py`、`src/mcp_management/services/server_service.py`、`src/mcp_management/routers/api_marketplace.py`、`requirements.txt`、`README.md`、`tests/test_logging.py` |

## 1. 背景与需求

需求：优化日志方案，切换到 loguru，并给日志加上时间。

基线 bc7de94 的问题：

1. `main.py` 用 `logging.basicConfig(level=...)`，默认格式 `LEVEL:name:message` 没有时间戳；业务代码通过 `GeneralLogger().get_logger()` 拿到的 `baize` logger 输出的全部日志都没有时间。
2. uvicorn 自带 handler 按自己的格式输出（有时间），与业务日志格式不一致；FastMCP 在 import 时给 `fastmcp` logger 挂 RichHandler 并设置 `propagate=False`，输出 `级别: 消息`，没有时间且绕过 root logger。
3. `GeneralLogger` 只是对 `logging.getLogger("baize")` 的包装；`tool_service.py` 中混用 `%s` 占位。
4. 容器时区为 UTC，日志时间若依赖系统时区，会与按 UTC+8 写入的数据库记录对不上。

## 2. 目标与非目标

目标：

- G1 全进程一种日志格式，每行带时间戳，覆盖业务代码、uvicorn、FastMCP 与其他经标准 `logging` 输出的库。
- G2 `server.log_level` 同时控制业务日志与框架日志。
- G3 时间固定为 UTC+8，不随宿主或容器时区变化。
- G4 日志不泄露敏感信息（堆栈不输出变量值，不记录凭据）。
- G5 配置可重复调用、可单元测试。

非目标：不落日志文件（容器以 stderr 为日志出口）；不做结构化 JSON；不改级别体系。

## 3. 现状分析

| 路径 | 基线行为 |
|---|---|
| `main.py` | `logging.basicConfig(level=server["log_level"].upper())`，`uvicorn.run(create_app(), host, port)` 使用 uvicorn 默认 `LOGGING_CONFIG` |
| `src/utils/common_logger.py` | `GeneralLogger.get_logger()` 返回 `logging.getLogger("baize")` |
| `src/mcp_runtime/app.py` | `logging.getLogger(__name__)`，`logger.exception("MCP usage recording failed")` |
| `services/tool_service.py`、`services/server_service.py`、`routers/api_marketplace.py` | `logger = GeneralLogger().get_logger()`，日志以 f-string 为主，一处 `%s` |
| `fastmcp/__init__.py`（3.2.4） | `settings.log_enabled` 为 true 时在 import 时调用 `configure_logging`：`fastmcp` logger `propagate=False`，挂 RichHandler 或 StreamHandler |
| `config.yaml` | `server.log_level: INFO`，`settings._server` 只校验非空字符串 |

## 4. 方案设计

### 4.1 总体

`src/utils/common_logger.py` 提供 `setup_logging(level, sink=None, *, enqueue=True)` 作为唯一配置入口，在 `main.py` 中于导入 `src.mcp_runtime.app` 之后、`uvicorn.run` 之前调用；`uvicorn.run` 传 `log_config=None`，uvicorn 不再安装自己的 handler，其记录与业务日志走同一条链路。业务代码统一 `from src.utils.common_logger import logger`。

### 4.2 关键决策

| 决策 | 选择 | 理由 | 代价与缓解 |
|---|---|---|---|
| 出口 | loguru 单 sink 写 stderr，`enqueue=True` | 事件循环线程不被写 I/O 阻塞，线程安全 | 进程被强杀时可能丢最后几行；正常 SIGTERM 走 atexit 排空队列 |
| 标准 logging 接入 | `InterceptHandler` 挂在 root，`logger.opt(depth=...)` 还原真实调用位置，`logger.bind(logger_name=record.name)` 保留来源 logger | 一次接入覆盖 uvicorn、FastMCP、SQLAlchemy、httpx 等 | 每条记录遍历调用栈，微秒级，访问日志高频场景可接受 |
| 时间戳 | patcher 把 `record["time"]` 转为 `TZ_UTC_8`，格式 `YYYY-MM-DD HH:mm:ss.SSS Z` | 与项目 `TZ_UTC_8`、数据库时间一致；显式偏移避免与 `docker logs -t` 的 UTC 时间混淆 | 固定 UTC+8，跨时区团队需改 `TZ_UTC_8` |
| 来源字段 | patcher 对 `extra[logger_name]` 做 `setdefault` 为模块名；拦截记录由 `bind` 提供 | 拦截记录显示 `uvicorn.access`、`sqlalchemy.engine` 比显示库内部模块名更可读 | 格式不能含 `{exception}`，否则堆栈打印两遍（已实测） |
| 接管自建 logger | 清空 handler、`propagate=True`、级别 `NOTSET`，范围为 `uvicorn*`、`fastmcp*` | 消除无时间戳的第二种格式；统一受 `log_level` 控制 | 必须在导入 fastmcp 之后调用；若 fastmcp 4.2.6 不再自建 logger，此步为空操作 |
| 级别 | 校验 `LEVELS`（TRACE…CRITICAL，大小写均可），root logger 设数值级别 | `SUCCESS`、`TRACE` 也能正确过滤标准 logging 记录 | 非法值在启动时抛 `ValueError` 并列出可选项 |
| 安全 | `diagnose=False`、`backtrace=True` | 堆栈不打印变量值，避免泄露 apiKey、数据库密码 | 排障时少一层信息，需要时临时开启 |
| 调用约束 | `setup_logging` 必须在导入 `src.mcp_runtime.app` 之后调用，`uvicorn.run(..., log_config=None)` 必须保留 | 否则 fastmcp logger 被重新接管、uvicorn 重新安装 handler | 写入 AGENTS.md 与 README |

### 4.3 兼容与影响

- 业务代码：`GeneralLogger` 删除，改为直接导入 `logger`；占位符 `{}`，不支持 `%s`；`logger.exception` 自动附带堆栈。
- 配置：`server.log_level` 词汇扩展为 TRACE、DEBUG、INFO、SUCCESS、WARNING、ERROR、CRITICAL，默认 INFO 不变。
- 依赖：`requirements.txt` 新增 `loguru>=0.7,<1`。
- 文档：README 新增「日志」小节；AGENTS.md 固化日志规范。

## 5. 备选方案与取舍

| 备选 | 结论 | 原因 |
|---|---|---|
| 增加轮转文件 sink | 放弃 | 容器以 stderr 为日志出口，由日志驱动收集；文件需要卷与清理策略 |
| 用 `TZ` 环境变量或 `tzset` 设置进程时区 | 放弃 | Windows 无 `tzset`；Docker 需改镜像与 tzdata |
| 只给业务 logger 换 loguru，不拦截标准 logging | 放弃 | uvicorn、FastMCP 日志仍无时间或格式不一，正是现状问题 |
| 格式里显式写 `{exception}` | 放弃 | loguru 0.7.3 无条件再追加一次，堆栈打印两遍 |
| `sink=sys.stderr` 作为默认参数 | 放弃 | 默认参数在定义时绑定对象，替换 stderr 后不生效；改为 `None` 并在调用时取当前 `sys.stderr` |
| 不遍历调用栈，只显示来源 logger | 放弃 | 业务日志会失去函数与行号 |

## 6. 风险、兼容性与回退

- 风险：`enqueue=True` 在 Windows 上依赖 `multiprocessing.SimpleQueue` 的命名管道，禁止命名管道的受限沙箱中会失败；真实环境（Linux 容器、普通 Windows）无影响。
- 风险：fastmcp 4.2.6 的 import 时日志配置未在本机实测（本机为 3.2.4），接管逻辑按名称匹配，无自建 logger 时为空操作。
- 兼容：日志行格式变化会影响依赖旧格式的日志解析规则，需同步更新采集侧。
- 回退：`git revert` 相关提交即可；无数据迁移、无配置变化。

## 7. 验证要求

| 编号 | 要求 |
|---|---|
| V1 | `python -m unittest discover -s tests -v` 全部通过，`tests/test_logging.py` 覆盖时间戳、拦截、堆栈、级别、接管、幂等、队列 |
| V2 | 真实启动链路（导入 fastmcp → `setup_logging` → uvicorn `log_config=None`）输出统一格式，fastmcp logger 被接管 |
| V3 | 语法编译通过，README 与 AGENTS.md 同步 |
| V4 | 企业环境补验：fastmcp 4.2.6、完整服务冒烟、Docker 构建 |

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-01 | 实现并回溯成文 | 待提交（基线 bc7de94） |
| 2026-12-08 | 运行日志改为写入 `server.log_dir` 下的文件，第 2 节「不落日志文件」的非目标被 [log-file-storage.md](log-file-storage.md) 取代；stderr 仅在交互式终端中输出 | 见该文档 |
