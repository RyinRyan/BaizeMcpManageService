# 验证记录：日志切换到 loguru

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-01（Asia/Shanghai） |
| 关联设计 | [../design/logging-loguru.md](../design/logging-loguru.md) |
| 变更范围 | `main.py`、`src/utils/common_logger.py`、`src/mcp_runtime/app.py`、`src/mcp_management/services/tool_service.py`、`src/mcp_management/services/server_service.py`、`src/mcp_management/routers/api_marketplace.py`、`requirements.txt`、`README.md`、`tests/test_logging.py` |
| 结论 | 有条件通过：本机可执行的验证全部通过；fastmcp 4.2.6、完整服务冒烟、Docker 构建 3 项需在企业环境补验 |

## 1. 验证范围

| 编号 | 要证明的点 |
|---|---|
| V1 | 单元测试全部通过，`tests/test_logging.py` 11 项覆盖时间戳与 UTC+8、标准 logging 拦截与调用位置、堆栈只打印一次、花括号保留、级别过滤（含小写配置值）、非法级别不破坏配置、接管自建 logger、重复配置幂等、默认 sink 指向当前 stderr、异步队列排空 |
| V2 | 真实启动链路（导入 fastmcp → `setup_logging` → uvicorn `log_config=None`）下所有日志统一格式并带时间戳，fastmcp 自建 logger 被接管 |
| V3 | 改动文件语法编译通过，README 与 AGENTS.md 同步 |
| V4 | 设计文档第 7 节 V4 的企业环境补验项 |

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3 |
| 关键依赖版本 | loguru 0.7.3、uvicorn 0.46.0、fastapi 0.136.1、fastmcp 3.2.4（requirements 固定 4.2.6）、SQLAlchemy 2.x |
| 缺失依赖 | `httpx2`、`fastapi_pagination`、`psycopg` 的 pq 包装（未装 `psycopg[binary]`）；`nacos-sdk-python` 装的是 3.2.0，导入名为 `v2.nacos` 而非 `nacos`。因此完整服务 `python main.py` 无法在本机启动 |
| 数据库 / Nacos | 不可用，未连接 |
| 执行限制 | 验证在 DSH 会话中进行：沙箱模式禁止命名管道，loguru `enqueue=True` 依赖的 `multiprocessing.SimpleQueue` 在沙箱内报 `PermissionError`；涉及队列的测试与启动验证改为不受限模式执行 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1-a | 单元测试 | `python -m unittest discover -s tests -v` | `OK`，仅环境用例跳过 |
| V1-b | 日志用例 | `python -m unittest tests.test_logging -v` | 11 项通过 |
| V2 | 启动链路 | 临时脚本：`import fastmcp` → 打印 `fastmcp` logger 状态 → `setup_logging("INFO")` → 再打印 → `uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=18765, log_config=None))` 启动，访问 `/ok`、`/docs`、`/boom`（抛未处理异常）、`/api_mkt/tool`（404）后关闭，stderr 重定向到文件后读取 | 每行 `时间 +08:00 \| 级别 \| 来源:函数:行号 - 消息`；`fastmcp` logger 由 `propagate=False`、2 个 RichHandler 变为 `propagate=True`、无 handler |
| V3-a | 语法 | `python -m compileall -q main.py src tests` | 无输出，退出码 0 |
| V3-b | 文档 | 人工检查 README「日志」小节、配置表、源码入口与 AGENTS.md 日志规范 | 与实现一致 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1-a | 通过 | 不受限模式：`Ran 38 tests … OK (skipped=2)`。跳过项：`test_fastmcp_live`（缺 httpx2）、`test_database_roundtrip`（未开启开关且无数据库）。沙箱模式：37 通过、1 error（`test_default_sink_queues_writes`，命名管道 `PermissionError`），属环境限制 |
| V1-b | 通过 | 11 项全部通过 |
| V2 | 通过 | uvicorn 启动、访问、关闭日志与业务日志、库日志、fastmcp 日志格式一致；`logger.exception` 与 uvicorn 未处理异常的堆栈各打印一次，无变量值 |
| V3-a | 通过 | 无输出，退出码 0 |
| V3-b | 通过 | README 新增「日志」小节并更新 `server.log_level` 说明；AGENTS.md 固化日志规范 |
| V4 | 未执行 | 见第 6 节 |

## 5. 证据

V2 捕获的日志（节选，已去除颜色标记）：

    2026-12-01 10:49:30.577 +08:00 | INFO     | uvicorn.error:_serve:92 - Started server process [73516]
    2026-12-01 10:49:30.577 +08:00 | INFO     | uvicorn.error:startup:48 - Waiting for application startup.
    2026-12-01 10:49:30.577 +08:00 | INFO     | uvicorn.error:startup:62 - Application startup complete.
    2026-12-01 10:49:30.578 +08:00 | INFO     | uvicorn.error:_log_started_message:224 - Uvicorn running on http://127.0.0.1:18765 (Press CTRL+C to quit)
    2026-12-01 10:49:30.609 +08:00 | INFO     | __main__:ok:27 - tool demo parsed
    2026-12-01 10:49:30.609 +08:00 | INFO     | sqlalchemy.engine:ok:28 - stdlib record from a library
    2026-12-01 10:49:30.609 +08:00 | INFO     | fastmcp.tools:ok:29 - record from the real fastmcp logger
    2026-12-01 10:49:30.610 +08:00 | INFO     | uvicorn.access:send:484 - 127.0.0.1:52656 - "GET /ok HTTP/1.1" 200
    2026-12-01 10:49:30.612 +08:00 | INFO     | uvicorn.access:send:484 - 127.0.0.1:52657 - "GET /docs HTTP/1.1" 200
    2026-12-01 10:49:30.615 +08:00 | ERROR    | __main__:boom:38 - MCP usage recording failed
    Traceback (most recent call last):
    > File ".verify_logging.py", line 36, in boom
        1 / 0
    ZeroDivisionError: division by zero
    2026-12-01 10:49:30.654 +08:00 | INFO     | uvicorn.access:send:484 - 127.0.0.1:52658 - "GET /boom HTTP/1.1" 500
    2026-12-01 10:49:30.655 +08:00 | ERROR    | uvicorn.error:run_asgi:426 - Exception in ASGI application
    …
    2026-12-01 10:49:30.927 +08:00 | INFO     | uvicorn.error:shutdown:272 - Shutting down
    2026-12-01 10:49:31.056 +08:00 | INFO     | uvicorn.error:shutdown:67 - Waiting for application shutdown.
    2026-12-01 10:49:31.056 +08:00 | INFO     | uvicorn.error:shutdown:76 - Application shutdown complete.
    2026-12-01 10:49:31.057 +08:00 | INFO     | uvicorn.error:_serve:102 - Finished server process [73516]

V2 中 `fastmcp` logger 的状态：

    fastmcp logger after import:        propagate=False handlers=[<RichHandler (NOTSET)>, <RichHandler (NOTSET)>]
    fastmcp logger after setup_logging: propagate=True  handlers=[]

V1-a 的跳过原因（来自 `unittest -v` 输出）：

    skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'
    skipped 'requires FastMCP 4.2.6 + httpx2'

## 6. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| fastmcp 4.2.6 下 import 时自建 logger 的行为 | 本机只有 fastmcp 3.2.4 | 企业环境安装 `requirements.txt` 后重复 V2，确认 fastmcp 日志进入统一格式 |
| 完整服务 `python main.py` 冒烟（真实数据库与 Nacos） | 本机缺多个依赖且无数据库、Nacos | 按 AGENTS.md「每次改动必做」第 3 条执行：`/docs` 返回 200，stderr 全部为统一格式 |
| Docker 镜像构建与启动 | 本机未执行 docker | `docker build -t baize-service:4 .` 后启动镜像，确认 loguru 安装成功且日志格式正确 |
| 高频访问日志下 `enqueue` 队列与调用栈遍历的开销 | 未压测 | 灰度前观察事件循环延迟；如有需要再评估去掉 `{function}:{line}` |

## 7. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-01 | 首次记录 | 待提交（基线 bc7de94） |
