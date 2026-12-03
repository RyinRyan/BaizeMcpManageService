# 需求设计：单进程 FastMCP 4 服务（BaizeMcpManageService 重构）

| 项 | 内容 |
|---|---|
| 状态 | 已实现 |
| 日期 | 2026-12-01（Asia/Shanghai） |
| 基线提交 | bc7de94（实现见 4488a2e、43fee73、369c3af、bc7de94） |
| 关联验证记录 | [../verify/README.md](../verify/README.md) 的常驻验证手段 |
| 说明 | 本文在实现完成后回溯整理，依据 README、源码与 [contract-comparison.md](contract-comparison.md)，用于固定既有设计决策，供后续改动对照 |

## 1. 背景与需求

以 CodeHub 的 `br_xingyun_Rel` 分支（提交 `d0a6d35`）为源码对照，把白泽 MCP 管理服务重构为独立的 FastMCP 4 服务。解压目录可独立安装，部署只启动一个 Python 进程。

| 编号 | 需求 | 验收口径 |
|---|---|---|
| R1 | 管理 REST API 与 MCP 运行时同进程、同端口，共用已提交的数据库数据 | `python main.py` 启动一个进程，`/docs`、`/market/mcp/<endpoint>`、`/baize/mcp` 同时可达 |
| R2 | 对外契约不变 | REST 路径、方法、状态码、请求/响应模型与六张表 DDL 与旧分支一致，见契约比对 |
| R3 | 配置分离 | `config.yaml` 只放非敏感配置；数据库账号、白泽地址、apiKey 查询地址由 Nacos 下发；不读环境变量 |
| R4 | 绑定与凭据实时生效 | 撤销绑定后新请求立即拒绝；应用凭据按用户与应用实时查询，不缓存 |
| R5 | 单进程可部署 | 在部署主机上以 `python main.py` 单进程运行，不使用 Docker；日志只写 stderr |
| R6 | 可验证 | 无需企业配置即可运行核心与静态契约测试；可选的数据库全链路测试与验收脚本 |

## 2. 目标与非目标

目标：

- 一个进程承载管理 API、市场 MCP 与白泽 MCP，降低部署与联调成本。
- 读库方案：按请求读取有效绑定，不引入发布版本表或消息总线。
- 保留旧分支的管理接口与表结构，存量数据直接复用；兼容旧的 `route` 与 `tool_openapi` 记录。

非目标：

- 不自动建表，不读取环境变量，不做配置热加载。
- 不维护 MCP 会话状态（stateless HTTP）。
- 不在运行时缓存 endpoint 成员关系或用户身份。

## 3. 总体架构

### 3.1 启动序列

`main.py`：`settings()` 读取 `config.yaml` 的 server、testing、nacos 段，并拉取 Nacos 中的 `database`、`mcp`、`textwise`、`account_migration` 段（两类来源固定拆分，Nacos 不可达则启动失败）→ `setup_logging(log_level)` → `uvicorn.run(create_app(), host, port, log_config=None)`。配置只在首次读取时加载一次，修改后重启生效。

### 3.2 应用组成（`src/mcp_runtime/app.py:create_app`）

| 组件 | 实现 | 职责 |
|---|---|---|
| root | `FastAPI(lifespan=...)` | 聚合两个 MCP 应用的 lifespan；`install_management` 挂载 `/api_mkt`、`/bz_router`、`/mcp_mkt` 三组路由，注册全局异常处理与分页 |
| market | `FastMCP("Management", providers=[MarketProvider(Catalog(compile_tool))])`，`http_app(path="/mcp", stateless_http=True)` | 按数据库绑定对外暴露市场工具，挂在 `/market`；`MarketProvider` 继承请求作用域的 `RequestScopedProvider`（见 [mcp-loopback-proxy.md](mcp-loopback-proxy.md)） |
| baize | `FastMCP("baizeagentMCP", providers=[BaizeProvider()])`，`stateless_http=True` | 按用户订阅对外暴露白泽工具，挂在 `/baize`；`BaizeProvider` 同样继承 `RequestScopedProvider` |
| gateway | ASGI 可调用 | 解析 `/market/mcp/<endpoint>`，查库确认 endpoint 存在（容忍末尾 `/`），把 endpoint 写入 `scope.state` 后转发；不存在返回 404 |

### 3.3 请求流

市场 MCP：

1. `list_tools`：gateway 查 `t_mcp_server` 得到 server → `MarketProvider._list_tools` 经 `repository.market_rows` 读 `t_mcp_tool` 绑定 → `Catalog.resolve` 按 (name, base_url, route) 的 SHA-256 复用编译结果 → `compile_tool` 用 `FastMCP.from_openapi` 编译并校验发布名一致；上游客户端由 `upstream.upstream_client` 创建，回环地址不走环境代理。
2. `call_tool`：`Usage.on_call_tool` 先用 `access.require_binding` 校验当前绑定（撤销即拒绝，抛 `ToolError`）→ 记录 `t_mcp_market_usage` → 转发到上游（30s 超时，TLS 默认校验证书）。

白泽 MCP：

1. `list_tools`：取 `x-user-id`、`x-app-id` → `identity.subscribed` 查订阅列表 → `BaizeProvider._list_tools` 读 `t_mcp_baize_tool`，按 `app_id` 过滤，解析 `tool_openapi`（新旧格式兼容），只保留 `/chat-messages`、`/workflows/run` 两个路径 → 剔除保留字段、解析 `$ref`、`check_refs` → 生成 `DifyTool`。
2. `call_tool`：`DifyTool.run` 重新校验订阅 → 校验保留参数名与 `jsonschema` 入参 → `identity.app_key` 实时取凭据 → 以流式方式 POST 到 Dify → `dify.consume` 解析 SSE 终态 → 记录 `t_mcp_baize_usage`。

### 3.4 模块职责

见 [AGENTS.md](../../AGENTS.md)「目录结构」。

## 4. 关键设计决策

| 决策 | 选择 | 理由 | 代价与缓解 |
|---|---|---|---|
| 部署形态 | 单进程，管理 API 与 MCP 共用端口 | 一个进程即可联调与部署，避免跨服务鉴权 | 进程内任一组件故障影响全局；靠全局异常处理与日志定位 |
| MCP 传输 | `stateless_http=True` | 每请求无状态，多副本无需会话亲和 | 依赖 `Mcp-Session-Id` 的旧客户端行为变化；灰度前确认客户端支持无状态 Streamable HTTP |
| 绑定读取 | 每次 list/call 读库 | 撤销绑定立即生效，无需重启或缓存失效 | 读库开销随 list/call 流量增长；灰度前估算 |
| 编译缓存 | `Catalog` LRU 256，只缓存编译结果 | 编译昂贵；绑定与身份必须实时 | 缓存键含路由内容，路由更新自动失效 |
| 调用前校验 | `require_binding` 必须命中唯一绑定 | 防止缓存工具在解绑后仍可调用 | 同名多绑定视为歧义，直接拒绝 |
| route 格式 | 新写入 `format: openapi-v1` 单 operation 文档，`spec_for` 兼读旧 `HTTPRoute` dump | 新格式自包含、可校验；旧数据零迁移 | 旧服务读不了新格式，回退需重导或重写 |
| 白泽 schema | `baize_schema.make_spec` 精简内联 schema，`BaizeProvider` 兼读旧模板 OpenAPI | 请求体内联便于 MCP 校验 | 新旧注册时刻生成的 schema 不完全相同，灰度期做一次 list_tools 对比 |
| 配置 | `config.yaml` + Nacos，远程配置非法直接报错 | 敏感信息不进仓库；避免半配置状态 | Nacos 不可达时启动失败，属预期 |
| 数据库驱动 | psycopg3（`postgresql+psycopg`） | 与 SQLAlchemy 2.0 配套 | 连接串 scheme 变化，密码不预先编码 |
| 日志 | loguru 统一出口，见 [logging-loguru.md](logging-loguru.md) | 全进程一种格式、带时间戳 | 新增一个依赖 |
| 代理 | 回环地址的上游与访问本机服务的测试客户端不经过环境代理；远程上游、Dify、身份服务不变，见 [mcp-loopback-proxy.md](mcp-loopback-proxy.md) | 代理到不了调用方自己的回环地址，经代理只会得到网关错误 | 回环上游不再读取 `SSL_CERT_FILE` 等环境覆盖 |

## 5. 接口与数据影响

- REST 路由清单、请求头契约、字段值与错误码变化：[contract-comparison.md](contract-comparison.md) 第一节。
- 六张表结构、连接与事务、JSON 列格式：同文第二节。
- MCP 运行时行为差异：同文第三节。

## 6. 风险、兼容性与回退

| 风险 | 等级 | 处理 |
|---|---|---|
| 旧客户端依赖会话 ID | 中高 | 确认客户端支持无状态 Streamable HTTP；不支持则把 `stateless_http` 改回 `False` |
| 上游自签名或企业 CA 导致连接失败 | 中 | 企业 CA 安装到宿主机信任链，不在代码里关闭校验 |
| 新格式 route 无法回退到旧分支 | 中 | 回退前把新导入记录重导或重写为旧格式；首次演练用测试库副本 |
| 同一 `app_id`/`tool_name` 历史重复行导致白泽工具报错 | 中 | 灰度前清理重复行 |
| 非法 `sort_by`/`sort_order` 返回 500 | 低 | 契约比对建议让 `HTTPException` 透传或恢复宽松排序，待决策 |
| 开发机或宿主配置了系统/环境代理 | 中 | 回环地址已绕过；Dify 与身份服务为非回环地址，联调出现同类错误时为服务进程设置 `NO_PROXY`，见 [mcp-loopback-proxy.md](mcp-loopback-proxy.md) |
| 读库开销 | 低 | 灰度前估算 list/call 流量下的读库成本 |

## 7. 验证要求

| 需求 | 验证手段 |
|---|---|
| R1、R5 | `python main.py` 冒烟 |
| R2 | `tests/test_management_contract.py`；对照契约比对逐项核对；`tests/integration/market_acceptance.py` |
| R3 | `tests/test_config.py`（本地值、Nacos 映射、远程配置非法不回退） |
| R4 | `tests/test_publication.py`（缓存工具在解绑后不可调、直接调用需当前绑定）；`test_database_roundtrip` |
| R6 | `python -m unittest discover -s tests -v` |

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-01 | 回溯整理成文，固定既有设计决策 | 待提交（基线 bc7de94） |
| 2026-12-01 | Provider 改为请求作用域基类、回环上游不走代理，详见 mcp-loopback-proxy | e97634a（基线 81b12de） |
| 2026-12-01 | 部署形态改为仅在主机上直接运行：移除 Dockerfile 与 .dockerignore，R5 与验证要求同步 | 待提交 |
