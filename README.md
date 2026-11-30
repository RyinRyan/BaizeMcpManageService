# BaizeMcpManageService · FastMCP 4 单服务重构版

以 CodeHub 的 br_xingyun_Rel 为源码对照。项目包含启动入口、管理路由、业务服务、数据库模型和查询、市场与白泽运行时。解压目录可独立安装；部署只启动一个 Python 进程。管理接口和 MCP 共用端口与已提交的数据库数据。

## 启动

使用 Python 3.11+（Dockerfile 使用 3.12）及能安装 fastmcp==4.2.6 的包源。在项目根目录执行：

    python3 -m venv .venv
    . .venv/bin/activate
    python -m pip install -r requirements.txt
    cp test.env.example test.env

把 test.env 中的占位值改为测试环境连接信息，在当前 shell 加载后启动：

    set -a
    . ./test.env
    set +a
    ./app.sh

默认监听 127.0.0.1:8000，容器中使用 HOST=0.0.0.0。打开 /docs 可看管理 API。Docker 环境可执行 docker build -t baize-service:4 .，再使用 docker run --env-file test.env -e HOST=0.0.0.0 -p 8000:8000 baize-service:4。test.env 只在运行时传入。

## 配置与数据库

| 配置 | 内容 |
|---|---|
| DATABASE_URL | SQLAlchemy 数据库连接串；本包附 PostgreSQL psycopg 驱动。 |
| BAIZE_DIFY_URL | Dify API 根地址，包含现网要求的 /v1 等前缀。 |
| BAIZE_SUBSCRIPTIONS_URL | 用户订阅查询地址，沿用 userId、type 参数和 data 列表响应。 |
| BAIZE_APPKEY_URL | 应用凭据查询地址，沿用 difyAppId、userId、type 参数和 data 字段。 |
| HOST、PORT | 服务监听地址和端口。 |

生产部署可设置 BAIZE_CONFIG_SOURCE=nacos，提供 NACOS_SERVER_ADDRESSES、NACOS_NAMESPACE、NACOS_DATA_ID，分组默认 DEFAULT_GROUP；有鉴权时提供 NACOS_USERNAME 和 NACOS_PASSWORD。也可用原环境变量 env 推导 MCPMagenementService-{env}.yaml（保留原拼写）。进程首次取配置时读取一次 YAML，数据库映射 database.host/port/user/password/database，白泽映射 mcp.baizeagent.url/subscribed/apiKey。配置更新后重启服务生效。Nacos 模式配置缺失会报错，本地联调可显式选择 BAIZE_CONFIG_SOURCE=env 使用上表变量。应用调用凭据仍按用户和应用实时查询。入口应沿用能验证并覆盖身份头的网关。企业 CA 安装到宿主或容器信任链。程序正常启动不自动建表。复用 t_mcp_tool、t_mcp_server、t_mcp_tool_reference、t_mcp_market_usage、t_mcp_baize_tool、t_mcp_baize_usage 六张表。全新空测试库可在配置 DATABASE_URL 后执行 python -m src.database.init_test_db 显式建表。

## 入口与行为

| 入口 | 功能 |
|---|---|
| /api_mkt/tool、/api_mkt/tool/{tool_id} | 导入 OpenAPI、列举、查询、更新和删除工具。更新保留原工具 ID 和服务绑定。 |
| /api_mkt/servers、/api_mkt/servers/{server_id} | 创建、查询、列举、修改和删除市场服务及工具绑定。 |
| /bz_router/tool、/bz_router/tool/{app_id} | 注册和删除白泽应用工具。 |
| /mcp_mkt | 原分支的预留路由，源码未定义实际 HTTP 操作。 |
| /market/mcp/<endpoint> | 按数据库服务绑定发现及调用工具。例：数据库 endpoint 为 /orders，MCP 地址为 /market/mcp/orders。 |
| /baize/mcp | 按订阅暴露白泽工具，执行时重新校验订阅、取凭据并处理 Dify 流。 |

管理写入在事务内完成。市场运行时按请求读入口绑定，编译结果按名称、上游地址和路由内容缓存。撤销绑定后，新请求的直接调用仍需重新通过绑定检查。此实现采用读库方案，未引入发布版本表或消息总线。跨副本可见性取决于数据库的一致性；灰度前需估算 list/call 流量下的读库开销。

新导入的市场工具把单 operation 的规范存入原 route JSON 列，标记 format=openapi-v1；运行时兼读受支持的旧 route 片段。缺少响应定义、存在悬空引用或无法恢复请求体时显式失败。旧 2.x 程序无法保证读取新格式；首次演练使用测试库副本，回退时同时考虑新写入的工具记录。白泽新注册按 chatflow/workflow 生成请求契约；历史 tool_openapi 用库内原规范恢复。原客户端的特殊字段、分页过滤及异常语义应使用企业样本对照验证。

## 源码入口

- main.py、app.sh、src/mcp_runtime/app.py：进程入口、两套 MCP 应用、REST 挂载及生命周期。
- src/mcp_management：管理 API、请求/响应模型、事务内写入。
- src/database：与原表对应的 SQLAlchemy 模型及 mapper。
- src/mcp_runtime/importer.py、model.py：OpenAPI 编译与旧记录还原。
- src/mcp_runtime/repository.py、catalog.py、access.py：读取有效绑定、缓存编译结果、调用前校验。
- src/mcp_runtime/baize_schema.py、identity.py、dify.py：白泽工具定义、订阅与凭据、SSE 终态处理。

## 验证

    python -m unittest discover -s tests -v

无需企业配置即可运行核心和静态契约测试。具备 FastMCP 4.2.6 与 httpx2 时，test_fastmcp_live 会使用真实 MCP 客户端和模拟 HTTP 上游。对一次性 PostgreSQL 测试库，将 DATABASE_URL 和 BAIZE_TEST_DATABASE_URL 指向同一测试库，再运行同一命令。test_database_roundtrip 会显式建表，启动统一服务与本地模拟上游，依次执行 REST 发布、绑定、MCP 发现和调用、撤销绑定、直接调用被拒，并检查上游收到的请求次数。

交付环境检查结果：17 项通过；真实 FastMCP 和 PostgreSQL 两项集成测试因依赖和数据库不可用而跳过。已检查压缩包本地导入路径和 Python 语法。企业包源安装、ASGI 宿主启动、实际数据兼容性、真实 Nacos 连接和 Dify 端到端尚待联调。
