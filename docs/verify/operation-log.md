# 验证记录：操作日志 operation.log

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-09（Asia/Shanghai） |
| 关联设计 | [../design/operation-log.md](../design/operation-log.md) |
| 变更范围 | 基线 cf571bd；`src/utils/common_logger.py`、`src/utils/operation_log.py`（新增）、`src/mcp_management/host.py`、`tests/test_operation_log.py`（新增）、`tests/test_logging.py`、`README.md`、`AGENTS.md`。工作区同时含有未提交的用户目录改动，本次未改动它们 |
| 结论 | 有条件通过：本机 105 项 `OK (skipped=1)`，带真实日志文件与 uvicorn 的链路检查通过；真实服务冒烟、集成验收与平台采集待企业环境补验 |

## 1. 验证范围

| 编号 | 要证明的点 |
|---|---|
| V1 | 改动涉及的每个 Python 文件语法正确（`compileall` 的等价检查） |
| V2 | 单元测试全部通过：写请求各记一条、业务失败带错误信息、未处理异常记为 500、参数校验失败也记录、查询请求与未匹配路由不记录、路径保留服务上下文根、`install_management` 接入了中间件；`operation.log` 只接收操作记录且格式正确 |
| V3 | README 的日志小节与 AGENTS.md 同步 |

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3 |
| 关键依赖版本 | fastapi 0.165.0、starlette 1.10.0、fastmcp 4.2.6、uvicorn 0.55.0、loguru 0.8.0、httpx 0.29.0、SQLAlchemy 2.0.58 |
| 数据库 / Nacos | 不可用。管理路由依赖数据库，单元测试用不连库的替身应用；真实服务未启动 |
| 执行限制 | 命令在沙箱外的完全访问模式下执行。本机策略拒绝写入 `*.pyc`，`compileall` 改用内存编译的等价检查；沙箱外 Python 的临时目录解析为当前目录，测试产生的临时目录在用例结束后已删除 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 语法 | 对 `main.py`、`pack.py`、`src/**/*.py`、`tests/**/*.py` 逐个执行 `compile(source, filename, "exec")` | 无异常 |
| V2-a | 完整单元测试 | `python -m unittest discover -s tests -v` | `OK`，仅环境用例跳过 |
| V2-b | 操作日志用例 | `python -m unittest tests.test_operation_log tests.test_logging -v` | 29 项通过 |
| V2-c | 链路检查 | 临时脚本：`import fastmcp` → `setup_logging("INFO", log_dir=<临时目录>, enqueue=True)`（stderr 重定向到内存流）→ 用 uvicorn 启动带 `OperationLog` 中间件的应用 → 依次发出带 `x-user-id` 的 `POST /api_mkt/tool`、不带请求头的 `DELETE /api_mkt/tool/7f3c`、抛未处理异常的 `PUT /api_mkt/servers/1`、`GET /api_mkt/tool` → 读取 `operation.log` 与运行日志 | `operation.log` 恰好 3 行，GET 不记录；运行日志中同样出现这 3 条记录 |
| V3 | 文档 | 人工核对 README「日志」小节与「源码入口」、AGENTS.md 日志规范第 8 条 | 与实现一致 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | 76 个文件内存编译无异常 |
| V2-a | 通过 | `Ran 105 tests in 8.008s`，`OK (skipped=1)`。跳过项为 `test_database_roundtrip`（未开启开关且无一次性数据库） |
| V2-b | 通过 | 29 项通过：`tests/test_operation_log.py` 7 项，`tests/test_logging.py` 22 项（含新增的 `test_operation_log_receives_only_operation_records`） |
| V2-c | 通过 | 见第 8 节：成功、业务失败、未处理异常各 1 行，查询请求没有记录 |
| V3 | 通过 | README 新增操作日志段落与源码入口一行，AGENTS.md 新增日志规范第 8 条 |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 日志 | `tests/test_logging.py`（22 项）；第 3 节 V2-c 链路检查 | 通过 | — |
| 管理 API | `tests/test_operation_log.py`（7 项，覆盖中间件与 `install_management` 的接入）；`tests/test_management_contract.py`（5 项）；`tests/test_tool_names.py`（7 项） | 通过 | 真实管理接口写入数据库后的操作日志需连接测试库，待企业环境冒烟时确认 |
| 配置 | `tests/test_config.py`（21 项）；本次未新增配置项 | 通过 | — |
| 数据库 | `tests/test_database_roundtrip.py` | 跳过 | 需一次性 PostgreSQL，待企业环境补验 |
| 市场 MCP | `tests/test_core.py`（10 项）、`tests/test_fastmcp_live.py`（6 项）、`tests/test_managed_headers_fastmcp4.py`（5 项） | 通过 | — |
| 白泽 MCP | `tests/test_publication.py`（5 项）、`tests/test_tool_names.py`、`tests/test_fastmcp_live.py` 的白泽用例 | 通过 | — |
| OpenAPI 编译与 Dify 流 | `tests/test_core.py`、`tests/test_publication.py` | 通过 | — |
| 打包 | `tests/test_pack.py`（5 项） | 通过 | — |
| 文档 | README、AGENTS.md、`docs/design/operation-log.md` 人工核对 | 通过 | — |

## 6. 集成用例结果

本次改动只在管理接口的处理链路上增加一条日志记录，不改变接口的请求与响应；本机没有数据库与 Nacos，集成验收脚本未执行。

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 无可用数据库与服务，待企业环境执行 `python tests/integration/market_acceptance.py` |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip（`test_publish_bind_discover_revoke`） | 跳过 | `test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | `tests/test_logging.py` 中 6 个用到日志目录的用例报 `TypeError: ... got multiple values for keyword argument 'format'` | 新增操作日志 sink 时，`format` 既在公共选项字典里，又作为单独的参数传了一次 | 把操作日志 sink 的格式与过滤条件并入同一个选项字典 | 28 项通过 |
| 2 | `test_run_log_rotates_on_a_new_day_and_keeps_the_log_extension` 报 `too many values to unpack`；`test_operation_log_receives_only_operation_records` 断言失败 | 日志目录里现在同时存在 `operation.log`，用例仍假设只有运行日志文件；用例预期含中文的值会被加引号，而实现只给含空白的值加引号 | 用例改为忽略 `operation.log`，并用含空格的值验证加引号规则 | 28 项通过 |
| 3 | 把应用挂到上下文根 `/baize-mcp-manage` 下检查时，记录到的路径是 `/baize-mcp-manage/baize-mcp-manage/api_mkt/tool`，上下文根重复了一次 | 中间件用 `root_path + path` 拼接路径；当前 Starlette 版本挂载后 `scope["path"]` 本身就是含挂载前缀的完整路径，`root_path` 是同一个前缀 | 记录 `scope["path"]`，不再拼接；新增用例 `test_path_keeps_the_service_context_path` | 路径为 `/baize-mcp-manage/api_mkt/tool`，105 项通过 |
| 4 | `python -m compileall -q main.py pack.py src tests` 报 `PermissionError` | 本机策略拒绝写入 `*.pyc`，与代码无关 | 改用内存编译的等价检查（第 3 节 V1） | 76 个文件编译无异常 |

## 8. 证据

V2-c 的链路检查中 `operation.log` 的全部内容：

    2026-12-09 09:40:18.405 +08:00 | operator=u001 action=import_tools_from_spec method=POST path=/api_mkt/tool status=201 duration_ms=0.98
    2026-12-09 09:40:18.407 +08:00 | operator=- action=delete_tool method=DELETE path=/api_mkt/tool/7f3c status=404 duration_ms=0.89 error=MCP工具不存在
    2026-12-09 09:40:18.408 +08:00 | operator=u002 action=update_server method=PUT path=/api_mkt/servers/1 status=500 duration_ms=0.22 error=RuntimeError

同一轮检查中运行日志 `baize-mcp-manage.log` 里对应的行（节选）：

    2026-12-09 09:40:18.405 +08:00 | INFO     | src.utils.common_logger:log_operation:96 - operator=u001 action=import_tools_from_spec method=POST path=/api_mkt/tool status=201 duration_ms=0.98
    2026-12-09 09:40:18.420 +08:00 | INFO     | uvicorn.access:send:473 - 127.0.0.1:63972 - "GET /api_mkt/tool HTTP/1.1" 200

V2-a 的汇总：

    Ran 105 tests in 8.008s

    OK (skipped=1)

把带中间件的应用挂到 `/baize-mcp-manage` 下再发一次写请求（第 7 节第 3 轮修复后的复查）：

    status 201
    logged path: /baize-mcp-manage/api_mkt/tool

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| 真实管理接口的操作日志 | 本机无法连接数据库 | 在部署环境执行一次导入、更新、删除，确认 `operation.log` 中失败时 `error` 是接口返回的提示语 |
| 日志观测平台采集 `operation.log` | 平台解析规则由部署环境配置 | 把 `operation.log` 的行格式（时间加 `key=value` 字段）告知平台方并确认能解析 |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-09 | 首次记录 | 基线 cf571bd，随本次改动提交 |
