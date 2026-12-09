# 需求设计：操作日志 operation.log

| 项 | 内容 |
|---|---|
| 状态 | 已实现 |
| 日期 | 2026-12-09（Asia/Shanghai） |
| 基线提交 | cf571bd（工作区同时存在未提交的用户目录改动，本次改动不涉及它们） |
| 关联验证记录 | [../verify/operation-log.md](../verify/operation-log.md) |
| 变更范围 | `src/utils/common_logger.py`、`src/utils/operation_log.py`（新增）、`src/mcp_management/host.py`、`tests/test_operation_log.py`（新增）、`tests/test_logging.py`、`README.md`、`AGENTS.md` |

## 1. 背景与需求

需求：新增操作日志，输出到日志目录下的 `operation.log`（原话为「log_path/operation.log」，即 [log-file-storage.md](log-file-storage.md) 中由 `server.log_dir` 配置的目录）。

基线 cf571bd 的现状：运行日志、访问日志与业务日志全部写在一个文件 `baize-mcp-manage.log` 中，谁修改了哪个工具或服务只能从业务日志和 uvicorn 访问日志两处对照，且查询请求与写操作混在一起，无法单独采集。

## 2. 目标与非目标

目标：

- G1 管理接口中修改数据的请求（POST、PUT、PATCH、DELETE）每条请求在 `operation.log` 中留下且只留下一行记录，成功与失败都记录。
- G2 记录包含操作人、操作、请求路径、响应状态码与耗时；失败时附带错误信息。
- G3 新增管理接口时不需要额外的登记，写操作自动被记录。
- G4 文件位置、滚动与保留策略和运行日志一致，不新增配置项。

非目标：不记录查询请求（GET）；不记录 MCP 端点（`/market/mcp/*`、`/baize/mcp`）的调用；不把操作日志写入数据库；不改变现有运行日志的内容。

## 3. 现状分析

| 路径 | 基线行为 |
|---|---|
| `src/mcp_management/host.py` | `install_management(app)` 挂载三组管理路由并注册全局异常处理器 |
| `src/mcp_management/routers/` | 写操作共 8 条路由：导入、更新、删除工具；创建、更新、删除服务；注册、移除白泽工具。路由处理函数名分别为 `import_tools_from_spec`、`update_tool`、`delete_tool`、`create_server`、`update_server`、`delete_server`、`add_tool`、`remove_tool` |
| `src/utils/common_logger.py` | `setup_logging` 安装控制台 sink 与运行日志文件 sink，返回两者的 handler id |
| `src/utils/request_diagnostics.py` | 纯 ASGI 中间件，观察请求与响应并生成失败记录，是本服务中间件的既有写法 |

## 4. 方案设计

### 4.1 总体

1. `common_logger.py` 新增文件 sink，写入 `<server.operation_log_dir>/operation.log`（未配置 `server.operation_log_dir` 时为 `<server.log_dir>`），只接收带 `operation` 标记的 loguru 记录，行格式为 `时间 | 字段`；新增 `log_operation(**fields)`，把字段渲染成 `key=value` 后以 INFO 级别写出。
2. 新增纯 ASGI 中间件 `OperationLog`，由 `install_management` 加到宿主应用上。请求处理结束后，它从 ASGI scope 中取出匹配到的路由，把写请求整理成一条记录交给 `log_operation`。

### 4.2 关键决策

| 决策 | 选择 | 理由 | 代价与缓解 |
|---|---|---|---|
| 记录范围 | 方法为 POST、PUT、PATCH、DELETE 且匹配到路由的请求 | 「操作日志」记录的是改变数据的动作；查询请求量大且不改变数据，由运行日志中的访问日志覆盖 | MCP 工具调用不记录；需要时可在同一中间件中按路径补充 |
| 实现位置 | 纯 ASGI 中间件，挂在 `install_management` 中 | 一处接入覆盖全部管理路由，业务代码与路由保持不变；与 `RequestDiagnostics` 的写法一致 | 中间件位于 Starlette 最外层错误处理之内，未处理异常的响应体看不到，只记录异常类型 |
| 操作名称 | 路由处理函数的名称（如 `import_tools_from_spec`） | FastAPI 匹配路由后把路由对象放进 `scope["route"]`，名称随代码自动维护，不需要另建映射表 | 重命名处理函数会改变操作名称，采集规则按路径或状态码解析时不受影响 |
| 操作人 | 请求头 `x-user-id`，缺失时记为 `-` | 身份来自网关透传的请求头；白泽移除接口不强制该请求头，缺失也要留痕 | 无法识别未带请求头的调用者 |
| 失败原因 | 响应状态码大于等于 400 时读取 JSON 响应体中的 `message`，最多读取 16 KB | 管理接口的错误响应统一为 `BaseResponse`，`message` 就是给人看的原因 | 响应体不是 JSON 时只记录状态码 |
| 行格式 | `时间 \| operator=… action=… method=… path=… status=… duration_ms=… [error=…]`，含空白的值用 JSON 引号包裹 | 每行字段固定、便于按键值解析；时间列与运行日志一致 | 与运行日志的列不同，采集侧需要单独的解析规则 |
| 与运行日志的关系 | 操作记录同时以普通 INFO 行出现在运行日志和控制台 | 运行日志保持完整，排查时不必对照两个文件 | 每个写请求在运行日志中多一行 |
| 文件策略 | 与运行日志相同：跨天或超过 100 MB 滚动，保留 30 天 | 两类日志的量级与保留要求一致 | 无 |

### 4.3 记录示例

    2026-12-09 09:31:09.123 +08:00 | operator=u001 action=import_tools_from_spec method=POST path=/baize-mcp-manage/api_mkt/tool status=201 duration_ms=38.2
    2026-12-09 09:31:10.004 +08:00 | operator=- action=delete_tool method=DELETE path=/baize-mcp-manage/api_mkt/tool/7f3c… status=404 duration_ms=3.1 error=MCP工具不存在

`path` 是包含服务上下文根的完整请求路径。

## 5. 备选方案与取舍

| 备选 | 结论 | 原因 |
|---|---|---|
| 在各个业务服务方法中逐条记录操作日志 | 放弃 | 要改动 3 个服务文件和 8 个方法，新增接口时容易漏记；也拿不到响应状态码 |
| 记录全部管理接口请求（含 GET） | 放弃 | 查询请求不改变数据，量大会淹没真正的操作 |
| 为操作名称维护「路径 → 中文名称」映射表 | 放弃 | 与路由清单重复，容易与代码不一致；处理函数名已能表达操作 |
| 单独配置操作日志的目录或级别 | 放弃 | 需求只要求放在日志目录下；新增配置项会增加部署负担 |
| 用 `BaseHTTPMiddleware` 实现 | 放弃 | 本服务既有中间件都是纯 ASGI 实现；纯 ASGI 中间件直接持有路由匹配后的 scope |

## 6. 风险、兼容性与回退

- 兼容：`setup_logging` 的返回值由 `(控制台, 运行日志)` 变为 `(控制台, 运行日志, 操作日志)`，仓库内只有测试使用该返回值。
- 风险：操作人取自请求头，直连服务时可以伪造；服务按设计只经网关访问。
- 风险：未处理异常由 Starlette 最外层的错误处理转成 500 响应，中间件只能记录异常类型，记录不到「Internal server error」这类固定文案。
- 回退：`git revert` 本次改动；日志目录不再生成 `operation.log`，其余行为不变。

## 7. 验证要求

| 编号 | 要求 |
|---|---|
| V1 | `compileall` 的等价检查通过 |
| V2 | `python -m unittest discover -s tests -v` 全部通过；`tests/test_operation_log.py` 覆盖成功、业务失败、未处理异常、查询请求、未匹配路由和 `install_management` 的接入；`tests/test_logging.py` 覆盖 `operation.log` 的位置、格式与过滤 |
| V3 | README 的日志小节与 AGENTS.md 同步 |

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-09 | 实现并回溯成文 | 基线 cf571bd，随本次改动提交 |
| 2026-12-09 | 操作日志的目录改为由 `server.operation_log_dir` 单独配置，未配置时仍与运行日志目录 `server.log_dir` 相同；`setup_logging` 相应增加 `operation_log_dir` 参数 | 基线 fb714f5，随本次改动提交 |
