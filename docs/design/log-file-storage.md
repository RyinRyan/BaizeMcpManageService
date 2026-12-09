# 需求设计：运行日志落文件（日志规范化存储）

| 项 | 内容 |
|---|---|
| 状态 | 已实现 |
| 日期 | 2026-12-08（Asia/Shanghai） |
| 基线提交 | 99a084e（工作区同时存在未提交的用户目录改动，本次改动不涉及它们） |
| 关联验证记录 | [../verify/log-file-storage.md](../verify/log-file-storage.md) |
| 变更范围 | `src/utils/common_logger.py`、`src/config/settings.py`、`main.py`、`config.yaml`、`app.sh`、`.gitignore`、`tests/test_logging.py`、`tests/test_config.py`、`README.md`、`AGENTS.md` |

## 1. 背景与需求

需求：本服务部署后需要对接公司统一的日志观测平台，平台对日志路径有明确的输出要求。

1. 运行日志需要输出到 `./applog/logs/*.log` 下。
2. 日志打印路径需要支持配置。

基线 99a084e 的现状：

1. `setup_logging` 只安装一个 stderr sink，进程不落日志文件（[logging-loguru.md](logging-loguru.md) 当初的非目标）。
2. `app.sh` 把标准输出与标准错误一起追加到 `../applog/terminal.log`。路径写死在脚本里，文件不滚动、不清理，运行日志与进程原始输出混在一起，无法满足平台对采集目录的要求。
3. 重构前（br_xingyun_Rel）的 `GeneralLogger` 用环境变量在 `/applog/logs`（平台）与 `<项目根>/applog/logs`（本地）之间切换。新服务不读环境变量，这一开关不能照搬。

## 2. 目标与非目标

目标：

- G1 运行日志（uvicorn、FastMCP、业务代码及三方库，全部经 loguru）写入日志目录下的 `.log` 文件，行格式与现在完全一致。
- G2 日志目录由 `config.yaml` 的 `server.log_dir` 配置，默认 `./applog/logs`；相对路径以服务目录为基准，与进程的当前工作目录无关；部署时按平台要求填写绝对路径。
- G3 日志文件自动滚动并按期清理，磁盘占用有上界；滚动产生的文件同样以 `.log` 结尾。
- G4 日志目录不可写时启动失败，不静默退化为「没有日志」。
- G5 `terminal.log` 只保留日志接管之前的进程原始输出，不再重复一份运行日志。

非目标：不改日志行格式与级别体系；不做 JSON 结构化日志；不拆分单独的 error 文件；不改请求诊断 JSON 文件的目录（仍为服务工作目录下的 `logs/request-errors/`）；不引入新的日志框架。

## 3. 现状分析

| 路径 | 基线行为 |
|---|---|
| `src/utils/common_logger.py` | `setup_logging(level, sink=None, *, enqueue=True)`：`logger.remove()` 后只加一个 sink，`sink` 为空时取当前 `sys.stderr`；返回该 sink 的 handler id |
| `main.py` | `settings()["server"]` 取 `log_level` 后调用 `setup_logging`，再 `uvicorn.run(..., log_config=None)` |
| `src/config/settings.py` | `server` 段校验 `host`、`port`、`log_level`、`context_path`；`CONFIG_PATH` 定位到服务目录下的 `config.yaml` |
| `app.sh` | `cd` 到脚本所在目录，`mkdir -p ../applog`，`exec python3 -u main.py >>../applog/terminal.log 2>&1` |
| `.gitignore` | 忽略 `logs/` 与 `*.log`，未忽略 `applog/` |

## 4. 方案设计

### 4.1 总体

`setup_logging` 成为唯一的日志出口配置点，按需安装两个 sink，二者使用同一个 `LOG_FORMAT` 与级别：

- 控制台 sink：调用方显式传入 `sink` 时用它（测试）；否则在没有文件 sink 时写 `sys.stderr`，在有文件 sink 时仅当 `sys.stderr` 是交互终端才写。
- 文件 sink：`log_dir` 非空时写 `<log_dir>/baize-mcp-manage.log`。

`main.py` 把 `settings()["server"]["log_dir"]` 传给 `setup_logging`。`app.sh` 的重定向保持不变。

### 4.2 关键决策

| 决策 | 选择 | 理由 | 代价与缓解 |
|---|---|---|---|
| 配置键 | `server.log_dir`，默认 `./applog/logs` | 与 `server.log_level` 同属进程引导配置：启动最早就要用，且取值随主机部署位置变化，只能来自随包发布的 `config.yaml`，不能来自 Nacos | 引导配置仍是 `server`、`testing`、`nacos` 三段，不新增配置段 |
| 相对路径基准 | 服务目录（`main.py` 与 `config.yaml` 所在目录） | `./app.sh`、在仓库根目录执行 `python main.py`、从其他目录用绝对路径启动，三种方式得到同一个目录 | 在其他目录用相对路径启动时，日志不会落在当前工作目录；README 写明 |
| 文件名 | 固定为 `baize-mcp-manage.log`（常量 `LOG_FILE_NAME`） | 平台只约定 `*.log`；单进程单文件，不需要第二个配置项 | 改名需要改代码常量 |
| 控制台输出去留 | `sys.stderr` 是交互终端时同时输出，否则只写文件 | 开发者在终端里启动时仍能直接看到日志；经 `app.sh` 启动（stderr 被重定向到 `terminal.log`）时不再写第二份 | 手工把 stderr 重定向到文件时控制台没有输出；README 写明 |
| 滚动 | 一条记录所属的 UTC+8 日期与文件最近写入日期不同，或写入后超过 100 MB 时滚动 | 每个文件对应一个北京时间日期，便于按天排查；大小上限避免 DEBUG 级别的请求体日志把单文件撑得过大 | 自定义滚动函数（约十行），由单元测试直接覆盖 |
| 滚动文件命名 | 沿用 loguru：`baize-mcp-manage.<创建时间>.log` | 仍匹配平台的 `*.log` | 文件名中的时间是文件创建时间 |
| 保留 | 30 天（`LOG_RETENTION`） | 与重构前一致；loguru 在每次滚动时清理过期文件 | 低流量时清理只发生在滚动时，过期文件可能多保留一段时间 |
| 写入方式 | UTF-8、行缓冲、`enqueue=True`、`backtrace=True`、`diagnose=False` | 与现有 stderr sink 相同：不阻塞事件循环，堆栈不输出变量值 | 进程被强杀时可能丢失最后几行 |
| 目录不可写 | `logger.add` 抛出的异常直接传出，进程启动失败 | 平台以日志文件为唯一出口，缺日志比启动失败更难发现 | 报错信息即操作系统返回的路径与原因 |
| `app.sh` | 保留 `>>../applog/terminal.log 2>&1` | 日志接管之前的启动报错（如 `config.yaml` 缺失、Nacos 不可达）与 Python 自身的警告仍需要落盘 | 只更新注释说明两个文件的分工 |

### 4.3 配置与部署影响

- `config.yaml` 的 `server` 段新增 `log_dir`。非法值（非字符串、空白、含花括号）在启动时抛 `ValueError: server.log_dir must be a non-empty directory path without braces`。花括号被拒绝是因为 loguru 会把文件路径中的 `{...}` 当作时间占位符展开。
- 部署到日志观测平台时，按平台要求把 `log_dir` 改为平台采集的目录（例如 `/applog/logs`）。
- `.gitignore` 新增 `applog/`，本地运行产生的默认日志目录不会进入仓库。
- 服务目录需对运行账号可写；使用默认值时日志目录位于服务目录内。

## 5. 备选方案与取舍

| 备选 | 结论 | 原因 |
|---|---|---|
| 日志目录放在 Nacos | 放弃 | 启动最先需要它，且每台主机不同；Nacos 不可达时服务连日志都没有 |
| 新增顶层 `logging` 配置段 | 放弃 | 与 `server.log_level` 是同一类值，拆成两段会让引导配置从三段变成四段 |
| 始终同时写 stderr 与文件 | 放弃 | `terminal.log` 会重复保存一份完整运行日志 |
| 不改代码，由 `app.sh` 把输出重定向到 `applog/logs/*.log` | 放弃 | 路径写死在脚本里无法通过 `config.yaml` 配置，没有滚动与清理，运行日志与进程原始输出无法分开 |
| 只按大小滚动（沿用重构前的 10 MB） | 放弃 | 低流量时一个文件横跨多天，不便于按天排查；改为「跨天或超过 100 MB」 |
| 文件名也做成配置项 | 放弃 | 平台只约定目录与 `.log` 后缀，单进程只有一个运行日志文件，暂无第二个取值的需求 |
| 测试用 `tempfile.TemporaryDirectory` 存放日志 | 放弃 | Python 3.13 在 Windows 上为它设置仅当前用户可访问的私有权限，受限沙箱中的进程随后无法回读；测试改为普通 `mkdir` 创建临时目录，测试结束后删除 |

## 6. 风险、兼容性与回退

- 行为变化：经 `app.sh` 启动后 `terminal.log` 不再包含运行日志，排查问题应查看 `server.log_dir` 下的日志文件。日志接管之前的启动报错仍只出现在 `terminal.log`。
- 磁盘占用：最多保留约 30 天的运行日志。`server.log_level` 设为 `DEBUG` 时每条请求都会记录请求体，日志量明显增大，排查后应改回 `INFO`。
- 滚动实现：loguru 先关闭文件再改名，随后重新打开新文件；本服务是单进程，不存在多个进程争用同一文件的情况。
- 兼容：`setup_logging` 的返回值由单个 handler id 变为 `(控制台 handler id, 文件 handler id)`，未安装的 sink 为 `None`；仓库内只有测试使用该返回值。
- 回退：`git revert` 本次改动即可；删除 `server.log_dir` 配置后回落到默认值 `./applog/logs`。

## 7. 验证要求

| 编号 | 要求 |
|---|---|
| V1 | `python -m compileall -q main.py pack.py src tests` 无输出 |
| V2 | `python -m unittest discover -s tests -v` 全部通过；`tests/test_config.py` 覆盖 `server.log_dir` 的默认值、相对路径解析、绝对路径与非法值；`tests/test_logging.py` 覆盖文件 sink 的位置与格式、目录自动创建、控制台 sink 的去留、滚动与保留、返回值 |
| V3 | 启动链路：日志文件中 uvicorn 与业务日志都是 `时间 +08:00 \| 级别 \| 来源:函数:行号 - 消息` 格式，无 ANSI 颜色码，无敏感信息 |
| V4 | README 的配置表、日志小节与 AGENTS.md 同步 |

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-08 | 实现并回溯成文 | 基线 99a084e，随本次改动提交 |
| 2026-12-09 | 操作日志的目录从 `server.log_dir` 中拆出，由 `server.operation_log_dir` 单独配置，未配置时两者相同；运行日志的目录配置不变。见 [operation-log.md](operation-log.md) | 基线 fb714f5，随本次改动提交 |
