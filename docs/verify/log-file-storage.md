# 验证记录：运行日志落文件

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-08（Asia/Shanghai） |
| 关联设计 | [../design/log-file-storage.md](../design/log-file-storage.md) |
| 变更范围 | 基线 99a084e（已从 origin/main 快进）；`src/utils/common_logger.py`、`src/config/settings.py`、`main.py`、`config.yaml`、`app.sh`、`.gitignore`、`tests/test_logging.py`、`tests/test_config.py`、`README.md`、`AGENTS.md`。工作区同时含有未提交的用户目录改动，本次只顺带修正了其中 `tests/test_tool_names.py` 的一处测试数据（见第 7 节） |
| 结论 | 有条件通过：本机 97 项 `OK (skipped=1)`，启动链路检查通过；真实服务冒烟、集成验收与日志平台采集待企业环境补验 |

## 1. 验证范围

| 编号 | 要证明的点 |
|---|---|
| V1 | 改动涉及的每个 Python 文件语法正确（`compileall` 的等价检查） |
| V2 | 单元测试全部通过：`server.log_dir` 的默认值、相对路径解析、绝对路径与非法值；文件 sink 的位置与格式、目录自动创建、控制台 sink 的去留、滚动与保留、不可写目录使启动失败、返回值 |
| V3 | 启动链路（导入 fastmcp → `setup_logging(log_dir=...)` → uvicorn `log_config=None`）下运行日志文件格式统一、无颜色码、无敏感信息，被重定向的 stderr 不再重复输出 |
| V4 | README 的配置表与日志小节、AGENTS.md、设计文档与实现一致 |

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3（仓库要求 3.11+） |
| 关键依赖版本 | fastmcp 4.2.6、uvicorn 0.55.0、fastapi 0.165.0、loguru 0.8.0、pydantic 2.14.4、SQLAlchemy 2.0.58、httpx 0.29.0、httpx2 2.17.0、APScheduler 3.11.3、psycopg 3.3.9、PyYAML 6.0.4、fastapi-pagination 0.16.3；`pip check` 无冲突 |
| 数据库 / Nacos | 不可用。`config.yaml` 中为占位地址，未连接，因此无法启动真实服务 |
| 执行限制 | 开发与调试在 DSH 的 workspace-write 沙箱中完成：沙箱禁止命名管道（loguru `enqueue=True` 的队列用例无法执行）、禁止向 `src`、`tests` 写入，Python 3.13 为 `TemporaryDirectory` 设置的私有权限也使沙箱内进程无法清理临时目录，完整的单元测试在沙箱内无法跑完。会话切换为完全访问后，第 3 节的命令全部在沙箱外重新执行，结果以沙箱外为准 |
| 本机策略 | `compileall` 写入 `*.pyc` 时报 `PermissionError`（沙箱外同样被拒绝），改用内存编译的等价检查；沙箱外 Python 的 `tempfile.gettempdir()` 解析为当前目录（仓库根目录），测试产生的临时目录位于仓库根目录并在用例结束后删除 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 语法 | 对 `main.py`、`pack.py`、`src/**/*.py`、`tests/**/*.py` 逐个执行 `compile(source, filename, "exec")`（不写字节码） | 无异常 |
| V2-a | 完整单元测试 | `python -m unittest discover -s tests -v` | `OK`，仅环境用例跳过 |
| V2-b | 日志用例 | `python -m unittest tests.test_logging -v` | 21 项通过 |
| V2-c | 配置用例 | `python -m unittest tests.test_config -v` | 21 项通过，含新增的 `test_log_dir` |
| V3 | 启动链路 | 临时脚本：`import fastmcp` → 记录 `fastmcp` logger 状态 → 把 `sys.stderr` 换成内存流（模拟被重定向）→ `setup_logging("INFO", log_dir=<临时目录>, enqueue=True)` → 用 `uvicorn.Server(uvicorn.Config(app, log_config=None))` 启动一个最小 FastAPI 应用 → 依次访问 `/docs`、`/alive`（其中通过 loguru、标准 logging 与 `fastmcp` logger 各写一条记录）、`/boom`（抛未处理异常）→ 关闭 → 读取日志文件 | 日志目录只生成 `baize-mcp-manage.log`；带时间戳的行都是统一格式；无 ANSI 颜色码；stderr 上没有日志行；不含 password、apiKey、Authorization |
| V4 | 文档 | 人工核对 README 配置表与「日志」小节、AGENTS.md 日志规范与验证规范、设计文档 | 与实现一致 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | 74 个文件内存编译无异常 |
| V2-a | 通过 | `Ran 97 tests in 9.173s`，`OK (skipped=1)`。跳过项为 `test_database_roundtrip`（未开启开关且无一次性数据库） |
| V2-b | 通过 | 21 项通过：`LoggingTests` 18 项（含新增 7 项与调整 1 项）、`RequestDiagnosticsTests` 3 项；`test_default_sink_queues_writes` 在沙箱外实际执行并通过 |
| V2-c | 通过 | 21 项通过，`test_log_dir` 覆盖默认值、相对路径、绝对路径、`null` 取默认值与 7 种非法值 |
| V3 | 通过 | 三个请求的状态码为 200、200、500；`fastmcp` logger 由 `propagate=False`、2 个 handler 变为 `propagate=True`、无 handler；控制台 sink 未安装（返回 `(None, 1)`）；目录中只有 `baize-mcp-manage.log`，87 行中 18 行为日志首行（其余为未处理异常的堆栈及源码上下文），全部符合 `时间 +08:00 \| 级别 \| 来源:函数:行号 - 消息` |
| V4 | 通过 | README 新增 `server.log_dir` 配置行并改写「日志」小节；AGENTS.md 更新部署形态、日志规范第 7 条与验证规范；新增设计文档 |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | `tests/test_config.py`（21 项，含 `test_log_dir`）；`config.yaml` 新增 `server.log_dir` | 通过 | — |
| 日志 | `tests/test_logging.py`（21 项）；第 3 节 V3 启动链路检查 | 通过 | 真实服务 `python main.py` 的冒烟需连接 Nacos 与数据库，待企业环境执行并确认日志文件格式 |
| 管理 API | `tests/test_management_contract.py`（5 项）、`tests/test_tool_names.py`（7 项） | 通过 | `tests/integration/market_acceptance.py` 需运行中的服务与测试库，待企业环境补验 |
| 数据库 | `tests/test_config.py` 的连接池用例；`tests/test_database_roundtrip.py` | 通过；roundtrip 跳过 | roundtrip 需一次性 PostgreSQL 与 `testing.database_roundtrip: true`，待企业环境补验 |
| 市场 MCP | `tests/test_core.py`（10 项）、`tests/test_fastmcp_live.py`（6 项）、`tests/test_managed_headers_fastmcp4.py`（5 项） | 通过 | — |
| 白泽 MCP | `tests/test_publication.py`（5 项）、`tests/test_tool_names.py`、`tests/test_fastmcp_live.py` 的白泽用例 | 通过 | 真实 Dify 联调未执行，与本次改动无关 |
| OpenAPI 编译与 Dify 流 | `tests/test_core.py`、`tests/test_publication.py` | 通过 | — |
| 打包 | `tests/test_pack.py`（5 项） | 通过 | `.gitignore` 新增 `applog/`，日志目录不会进入压缩包 |
| 工号切换 | `tests/test_account_migration.py`（8 项） | 通过 | 属工作区既有的用户目录改动，一并回归 |
| 文档 | README、AGENTS.md、`docs/design/log-file-storage.md` 人工核对 | 通过 | — |

## 6. 集成用例结果

本次改动不涉及管理 API 与 MCP 的调用路径，且本机没有数据库与 Nacos，集成验收脚本未执行。

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 无可用数据库与服务，待企业环境执行 `python tests/integration/market_acceptance.py` |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip（`test_publish_bind_discover_revoke`） | 跳过 | `test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | 沙箱内执行完整单元测试：`test_default_sink_queues_writes` 报 `PermissionError`，`RequestDiagnosticsTests` 在清理临时目录时报 `PermissionError`，随后进程挂起或异常退出 | 沙箱禁止命名管道；Python 3.13 在 Windows 上为 `TemporaryDirectory` 设置仅当前用户可访问的私有权限，沙箱内的受限进程无法回读与删除 | 属执行环境限制，不改代码；改在沙箱外的完全访问模式下执行第 3 节的全部命令 | 沙箱外 `OK (skipped=1)` |
| 2 | 沙箱外第一次执行：5 个新增的文件 sink 用例通过，但测试结束后临时目录 `baize-test-logging-*` 残留；第二次执行时这 5 个用例在清理阶段报 `PermissionError` | 清理函数先于恢复默认日志配置执行，loguru 仍打开着日志文件，Windows 不能删除被占用的文件；第一次执行因忽略删除错误而未暴露 | `tests/test_logging.py` 的 `remove_directory` 先调用 `logger.remove()` 关闭 sink，再删除目录，并短暂重试以避开扫描程序对新文件的占用；清理失败不再被忽略 | 5 项通过，仓库根目录与临时目录均无残留 |
| 3 | `test_tool_names.test_http_response_carries_duplicate_name_message` 报 `KeyError: 'pool_size'` | 工作区未提交的用户目录改动把 `settings()` 整体替换为 `LOCAL_SETTINGS`，其中 `database` 缺少连接池字段；导入 `src.database.conn` 时 `pool_options()` 读取这些字段。该问题在本次改动之前已经存在，与日志无关 | 在 `tests/test_tool_names.py` 的 `LOCAL_SETTINGS["database"]` 中补上 `pool_size`、`max_overflow`、`pool_timeout` 的默认值 | `tests.test_tool_names` 7 项通过 |
| 4 | `python -m compileall -q main.py pack.py src tests` 对每个文件报 `PermissionError: ... *.pyc.<临时名>` | 本机策略拒绝创建 `*.pyc`，与代码无关（沙箱外同样被拒绝） | 改用内存编译的等价检查（第 3 节 V1） | 74 个文件编译无异常 |
| 5 | 沙箱外第一次执行时 `test_pack.test_archive_keeps_repository_line_endings` 在 `TemporaryDirectory` 清理阶段报 `PermissionError: [WinError 32]` | 刚写入的目录被本机其他进程短暂占用；该用例不在本次改动范围内 | 未改代码，清理残留目录后重跑 | 两次重跑均通过，无残留目录 |

## 8. 证据

V2-a 的汇总（`python -m unittest discover -s tests -v`）：

    Ran 97 tests in 9.173s

    OK (skipped=1)

各模块用例数：test_account_migration 8、test_code_style 3、test_config 21、test_core 10、test_database_roundtrip 1（跳过）、test_fastmcp_live 6、test_logging 21、test_managed_headers_fastmcp4 5、test_management_contract 5、test_pack 5、test_publication 5、test_tool_names 7。

V3 启动链路的输出（节选）：

    statuses [200, 200, 500]
    fastmcp logger (propagate, handlers) before (False, 2) after (True, 0)
    handler ids terminal/file None 1
    files ['baize-mcp-manage.log']
    lines 87 with header 18 tracebacks 1
    ansi escapes in run log 0
    loguru lines on stderr 0 (other stderr chars, e.g. Python warnings: 0 )
    sensitive markers []

V3 写入 `baize-mcp-manage.log` 的日志行（节选）：

    2026-12-08 14:11:13.211 +08:00 | INFO     | uvicorn.error:_serve:103 - Started server process [97168]
    2026-12-08 14:11:13.213 +08:00 | INFO     | uvicorn.error:_log_started_message:234 - Uvicorn running on http://127.0.0.1:18799 (Press CTRL+C to quit)
    2026-12-08 14:11:13.428 +08:00 | INFO     | uvicorn.access:send:473 - 127.0.0.1:53738 - "GET /docs HTTP/1.1" 200
    2026-12-08 14:11:13.431 +08:00 | INFO     | __main__:alive:33 - Business record from the startup check
    2026-12-08 14:11:13.431 +08:00 | INFO     | sqlalchemy.engine:alive:34 - Standard logging record from the startup check
    2026-12-08 14:11:13.431 +08:00 | INFO     | fastmcp:alive:35 - Record from the fastmcp logger
    2026-12-08 14:11:13.434 +08:00 | ERROR    | uvicorn.error:run_asgi:412 - Exception in ASGI application
    2026-12-08 14:11:13.634 +08:00 | INFO     | uvicorn.error:_serve:113 - Finished server process [97168]

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| 真实服务冒烟：`python main.py` 启动后访问 `{server.context_path}/docs` | 本机无法连接 Nacos 与数据库 | 在部署环境启动服务，确认 `server.log_dir` 下生成 `baize-mcp-manage.log`，uvicorn 与业务日志格式统一 |
| 日志观测平台采集 | 平台要求的目录由部署环境决定 | 部署时把 `server.log_dir` 设为平台采集的目录（如 `/applog/logs`），确认平台能采集到当前文件与滚动后的 `*.log` 文件 |
| 集成验收脚本与 `test_database_roundtrip` | 需要测试库与运行中的服务 | 按 AGENTS.md「按改动类型追加」在企业环境执行 |
| `compileall` | 本机策略拒绝写入 `*.pyc` | 在没有该策略的机器上执行 `python -m compileall -q main.py pack.py src tests` 确认无输出 |
| 交互式终端下的双路输出 | 启动链路检查只覆盖了 stderr 被重定向的情形 | 在终端中直接执行 `python main.py`，确认终端与日志文件同时有输出 |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-08 | 首次记录 | 基线 99a084e，随本次改动提交 |
