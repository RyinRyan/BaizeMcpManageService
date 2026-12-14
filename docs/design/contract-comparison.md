# 与 br_xingyun_Rel 的接口 / 数据库契约比对

2026-12-07 起，下文路由均相对于 `server.context_path`。完整 URL 增加服务前缀，默认 `/baize-mcp-manage`。方法、请求和响应保持原契约。见[服务上下文根](context-path.md)。

- 旧服务：`BaizeMcpManageService`，分支 `br_xingyun_Rel`，提交 `d0a6d35896a6eadfb23f131a62d357aa4ed5e617`
- 新实现：当前工作区（Python / FastAPI / FastMCP 4.2.6 重构版）
- 比对方式：检出旧分支到临时 worktree，逐文件比对 routers、schemas、services、table/mapper；用 SQLAlchemy metadata 对比六张表；用 FastMCP 2.11 的 `HTTPRoute` 字段格式构造旧 `route` JSON，验证当前运行时读取结果。

## 结论摘要

| 范围 | 结论 |
|---|---|
| REST 路径、方法、状态码、请求/响应模型 | **未变化** |
| 六张业务表 DDL（表名、列、类型、可空、主键/唯一约束、索引） | **未变化** |
| `t_mcp_tool.route` 数据格式 | **已变化**：旧为 FastMCP 2.x `HTTPRoute` dump，新为 `openapi-v1` 文档；当前运行时兼容旧格式（本次修复了旧响应 schema 丢失） |
| `t_mcp_baize_tool.tool_openapi` 数据格式 | **已变化**：旧为模板化完整 OpenAPI，新为精简内联 schema；当前运行时兼容两种 |
| MCP 传输与运行时行为 | **有变化**：stateless HTTP、每请求读库、调用前绑定校验、严格错误处理 |
| 依赖版本 | **有变化**：FastMCP 2.11.0 → 4.2.6，psycopg2 → psycopg3 等 |

总体判断：**HTTP 管理接口和数据库表结构没有破坏性变化；主要风险集中在数据库中的 JSON 数据格式、MCP 传输行为和错误码差异。**

## 一、REST 接口

### 1.1 路由清单

新实现的路由清单与旧分支一致：

| 方法 | 路径 | 状态码 | 响应模型 |
|---|---|---|---|
| POST | `/api_mkt/tool` | 201 | `BaseResponse[list[ToolResponse]]` |
| DELETE | `/api_mkt/tool/{tool_id}` | 200 | `BaseResponse` |
| PUT | `/api_mkt/tool/{tool_id}` | 201 | `BaseResponse[ToolResponse]` |
| GET | `/api_mkt/tool/{tool_id}` | 200 | `BaseResponse[ToolResponse]` |
| GET | `/api_mkt/tool` | 200 | `BaseResponse[Page[ToolResponse]]` |
| POST | `/api_mkt/servers` | 201 | `BaseResponse[ServerResponse]` |
| DELETE | `/api_mkt/servers/{server_id}` | 200 | `BaseResponse` |
| GET | `/api_mkt/servers/{server_id}` | 200 | `BaseResponse[ServerDetailsResponse]` |
| GET | `/api_mkt/servers` | 200 | `BaseResponse[Page[ServerResponse]]` |
| PUT | `/api_mkt/servers/{server_id}` | 201 | `BaseResponse[ServerResponse]` |
| POST | `/bz_router/tool` | 200 | `BaseResponse[list[str]]` |
| DELETE | `/bz_router/tool/{app_id}` | 200 | `BaseResponse` |
| - | `/mcp_mkt` | - | 旧分支预留下无实际路由，新旧一致 |

MCP 挂载点也一致：

- `/market/mcp/<endpoint>`
- `/baize/mcp`

请求头契约一致：管理接口要求 `x-user-id`；MCP 身份依赖 `x-user-id`、`x-app-id`。`DELETE /bz_router/tool/{app_id}` 新旧都不要求 `x-user-id`。

### 1.2 请求 / 响应模型

`schemas/` 下所有模型（`ToolResponse`、`ServerResponse`、`ServerDetailsResponse`、`Page`、`BaseResponse`、`BaizeAgentAddToolRequest` 等）新旧一致，差异仅为文件末尾换行和分页库导入路径。

因此字段名、类型、必填性没有变化。需要注意以下**字段值/错误码**变化：

| 场景 | 旧行为 | 新行为 | 影响 |
|---|---|---|---|
| `GET /api_mkt/servers` 的 `tools_count` | 列表项通常为 `null`（旧 mapper 未统计） | 返回实际绑定工具数 | 低风险，字段类型不变 |
| `created_at` / `updated_at` | 秒级精度（先按 `%Y-%m-%d %H:%M:%S` 格式化） | 微秒级精度 | 响应字符串可能从 `...:00` 变为 `...:00.123456`，ISO 解析兼容 |
| 非法 `sort_by` / `sort_order` | 静默忽略，仍返回 200 | mapper 抛 422，但 service 的兜底 `except Exception` 又转成 **500** | **需关注**：旧契约是宽松的，新实现返回 500，建议让 HTTPException 透传或恢复宽松排序 |
| `PUT /api_mkt/tool/{tool_id}` | 路由存在，但旧 ToolService 没有 `update_tools_from_spec`，实际返回 500 | 已实现：403/422/409/201 | 属于修复，不是回归 |
| `POST /bz_router/tool` 非法 path/schema | 500 | 422 | 错误码变化 |
| `POST /bz_router/tool` 重复注册 | 500 或数据库错误 | 409，`[duplicate name] MCP工具名称“{name}”已存在，请更换名称后重试` | 错误码变化 |
| `POST /api_mkt/tool` 新增工具与已有工具同名 | 201，写入同名记录 | 400，`MCP工具名称“{name}”已存在，请更换名称后重试` | 新增校验，见 [duplicate-tool-name.md](duplicate-tool-name.md) |
| `PUT /api_mkt/tool/{tool_id}` 改名为已有名称 | 201，写入同名记录 | 409，`MCP工具名称“{name}”已存在，请更换名称后重试` | 新增校验 |
| `DELETE /bz_router/tool/{app_id}` | 只删除该 app_id 的第一条记录 | 删除该 app_id 的所有记录 | 多行历史数据时行为不同 |
| 新导入工具的 `description` / `input_schema` / `output_schema` | FastMCP 2.11 生成 | FastMCP 4.2.6 生成 | 字段结构不变，但内容可能不同（描述、`$defs`、必填项等） |

## 二、数据库

### 2.1 表结构

用 SQLAlchemy metadata 对比旧、新模型，六张表完全一致：

- `t_mcp_tool`：14 列，唯一约束 `(base_url, path, method)`
- `t_mcp_server`：9 列，`endpoint` 唯一
- `t_mcp_tool_reference`：3 列
- `t_mcp_market_usage`：6 列
- `t_mcp_baize_tool`：9 列
- `t_mcp_baize_usage`：5 列

列名、类型、可空性、主键、唯一约束、索引均无变化。旧分支里的 `src/database/table/tool_info.py` 是同一张 `t_mcp_baize_tool` 的另一份未使用模型（主键定义不同），并未参与服务建表；新实现删除该文件和对应 mapper，不影响数据库。

### 2.2 连接与事务

| 项 | 旧 | 新 |
|---|---|---|
| 驱动 | `postgresql+psycopg2` | `postgresql+psycopg`（psycopg3） |
| 连接池 | `pool_size=10, max_overflow=20, pool_timeout=60` | SQLAlchemy 默认 |
| Session | `autocommit=False, autoflush=False` | 默认 `autoflush=True`，`expire_on_commit=False` |

表结构不受影响，但连接串 scheme 和 Session 行为在迁移时需要注意。

### 2.3 数据库中的 JSON 数据格式

这是本次比对最需要关注的兼容点。

#### `t_mcp_tool.route`

- 旧：`HTTPRoute.model_dump(by_alias=True)`，例如：

      {
        "path": "/orders/{id}",
        "method": "GET",
        "parameters": [{"name": "id", "location": "path", "schema": {"type": "string"}}],
        "request_body": {"content_schema": {"application/json": {...}}},
        "responses": {"200": {"description": "OK", "content_schema": {"application/json": {...}}}},
        "schema_definitions": {...},
        "openapi_version": "3.0.3"
      }

- 新导入：`{"format": "openapi-v1", "path": ..., "method": ..., "document": <单 operation OpenAPI 文档>}`

当前运行时 `src/mcp_runtime/model.py:spec_for` 会把旧格式转换为 OpenAPI 文档。本次比对发现并修复了一个兼容缺口：旧 `responses[*].content_schema` 不会被转换为 OpenAPI 的 `content`，导致旧工具编译后 `output_schema` 丢失。修复后新增了 `test_legacy_route` 覆盖该场景。

**回退风险**：旧运行时用 `HTTPRoute(**tool.route)` 读取 route；新格式的 `format`/`document` 字段会被 FastMCP 2.11 的 `extra="forbid"` 拒绝，旧服务会跳过这些新导入的工具。若需要回退到旧分支，必须重新导入或用旧格式重写这些行。

#### `t_mcp_baize_tool.tool_openapi`

- 旧：由 `resources/templates/openapi_template.json` 生成的完整 OpenAPI，包含 `ChatflowRequest`/`WorkflowRequest` 组件、`Authorization` header、`$ref` 请求体。
- 新：`src/mcp_runtime/baize_schema.py:make_spec` 生成的精简 OpenAPI，请求体 schema 内联，无 `Authorization` header，新增 `files`，chat 场景新增 `conversation_id`、`auto_generate_name`。

当前 `BaizeProvider` 能读取两种格式，`src/mcp_runtime/baize_schema.py` 的新 schema 也保留旧的核心字段（`inputs`、`query` 及自定义变量）。已验证旧格式记录能被新运行时解析，工具名、`inputs`、`query` 保持兼容。差异：

- 旧记录的工具入参没有 `files`、`conversation_id`、`auto_generate_name`；新注册工具会多出这些可选字段。
- 旧记录的 `description` 是旧的 `${...}$` 描述文本，新注册为原始 description。
- 新运行时会在工具参数 schema 顶层加入 `components`（可能为空对象），这是旧记录转换的副产物，JSON Schema 校验会忽略未知关键字。

**旧数据无需迁移即可被新服务读取**（前提是同一 `app_id` / `tool_name` 没有历史重复行；若存在，新服务会因重复工具名报错）。但同一个工具在新旧注册时刻生成的 schema 不完全相同，建议灰度期间对白泽工具做一次 list_tools 对比。

## 三、MCP 运行时行为差异

| 项 | 旧 | 新 | 风险 |
|---|---|---|---|
| MCP HTTP 模式 | `stateless_http=False`（有状态，使用 session） | `stateless_http=True`（每请求无状态） | **中高**：依赖 `Mcp-Session-Id` 的旧客户端行为会变化 |
| 工具加载 | 进程启动时从 DB 加载到内存，重启生效 | 每次 list/call 读 DB，实时生效 | 中：可见性/缓存行为变化 |
| 调用前绑定校验 | 不校验，缓存的工具可能继续可调 | 校验当前 endpoint 绑定，撤销后拒绝 | 中：更严格，符合安全预期 |
| 市场工具列表顺序 | DB 查询顺序 | 按 `McpTool.name` 排序 | 低：MCP 不保证顺序 |
| 上游 TLS | `verify=False` | 默认校验证书 | **中**：自签名/企业 CA 环境可能连接失败，需安装 CA |
| 上游超时 | FastMCP 默认 | 市场 30s，白泽 60s | 低 |
| Dify 错误事件 | 转换为 error 记录，最终结果可能被过滤 | 抛 `ValueError`，调用失败 | **中**：错误语义变化 |
| SSE 解析 | 宽松的字符串分割/忽略异常 | 严格 SSE 帧、大小限制、未闭合帧报错 | 中：更严格 |
| MCP 版本 | FastMCP 2.11.0 | FastMCP 4.2.6 | 中：协议/工具 schema 可能变化 |
| 分页库 | fastapi-pagination 0.14.1 | 0.16.3 | 低：`Page` 字段一致 |

## 四、建议

1. **数据库结构**：无需 DDL 迁移；六张表可直接复用。
2. **历史数据**：先在生产库副本上运行新服务，逐个比对 `/api_mkt/tool` 和 `/baize/mcp` 的 list_tools，重点检查旧 `route` 和旧 `tool_openapi` 记录。
3. **回退方案**：新格式的市场工具 route 不能被旧分支读取；回退前需确认新导入记录已重新导入或已重写为旧格式。
4. **MCP 客户端**：确认客户端支持无状态 Streamable HTTP；如果不支持，需要把 `stateless_http` 改回 `False`。
5. **错误码**：修正 `filter_tools` / `filter_server` 对 `HTTPException` 的兜底捕获，避免非法排序返回 500；若要求严格兼容旧契约，可恢复“非法排序静默忽略”。
6. **TLS**：确认上游 Dify/市场工具使用企业 CA，并在宿主机信任链中安装。
7. **回归测试**：本次已补充旧 `route` 解析测试；建议再用真实旧库快照跑一次 `test_database_roundtrip`。

## 五、本次代码变更

- `src/mcp_runtime/model.py`：增加旧 `ResponseInfo.content_schema` → OpenAPI `content` 转换，避免旧工具 `output_schema` 丢失。
- `tests/test_core.py`：新增 `test_legacy_route`，覆盖旧 `route` 的 parameter、request_body、responses 转换。

市场工具与服务响应在原字段 author 中返回展示值，覆盖列表、详情、服务关联工具及创建更新回显。数据库中的原始 author 用于身份匹配与筛选。按完整工号去重后请求 Textwise GET /v1/library/user-info，查询参数 user_id。每个 worker 共享 4096 项 LRU 姓名缓存，TTL 从成功查询起算 24 小时，进程重启后重新填充。进程最多并发查询 8 人，所有去重工号查询完成后返回，排队时间不计入单次 HTTP 超时。人员服务故障时返回原始工号，不缓存失败。

## 2026-12-13 增量
相对 eec6277，方法、路径与成功响应不变。创建或更新重复绑定返回 400，空更新及显式 null 返回 422，
空列表仍清空绑定。非法排序返回 422，数据库异常不再归类为 OpenAPI 格式错误。
新建库新增三项唯一约束和两项查询索引，详见 [增量设计](runtime-integrity.md)。

## 运行时内聚重构
业务 OpenAPI 与 eec6277 一致。白泽注销允许原有无用户头调用。新增运维检查、指标和响应追踪头。
HTTP 客户端证书策略无变更。详见 [运行时设计](runtime-hardening.md)。
