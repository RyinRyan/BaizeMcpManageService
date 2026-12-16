# BaizeMcpManageService · FastMCP 4 单服务重构版

以 CodeHub 的 br_xingyun_Rel 为源码对照。项目包含启动入口、管理路由、业务服务、数据库模型和查询、市场与白泽运行时。解压目录可独立安装；部署只启动一个 Python 进程。管理接口和 MCP 共用端口与已提交的数据库数据。

## 开发与提交

在激活的开发虚拟环境中，每个新克隆执行一次以下命令。已有自定义钩子时先保留并串联。

    python -m pip install -r requirements-dev.txt
    git config --local core.hooksPath .githooks

普通提交和自动生成的合并提交都会对暂存区快照执行完整检查，失败时不生成提交。
仅检查工作区架构规则可运行 `sh build_scripts/architecture.sh`。
手工验证实际暂存内容运行 `sh .githooks/pre-commit`。
Git 不会把本地钩子配置同步到其他克隆；本地钩子无法阻止显式跳过检查或直接经远端 API 写入。
详细规则见[提交前架构检查](docs/design/architecture-gate.md)。

## 启动

使用 Python 3.11 或 3.12（fastmcp 4.2.6 及其依赖要求 Python >=3.11）以及已同步 requirements.txt 中各版本的包源。在项目根目录执行：

    python3 -m venv .venv
    . .venv/bin/activate
    python -m pip install -r requirements.txt

生产机不能联网时，在联网机器上执行 python -m pip download -r requirements.txt -d wheels --only-binary=:all: 下载全部 wheel（下载机与生产机的平台或 Python 版本不同时加 --platform manylinux2014_x86_64 --python-version 3.11 --implementation cp），把 wheels 目录拷到生产机后执行 python -m pip install --no-index --find-links=wheels -r requirements.txt。

config.yaml 只保留监听地址、日志级别、日志目录和 Nacos 引导参数；数据库账号、白泽服务地址等敏感配置在 Nacos 中维护。确认 config.yaml 的 server 与 nacos 段后启动：

    ./app.sh

默认监听 127.0.0.1:8000；需要供其他机器访问时把 server.host 改为 0.0.0.0。打开 `/baize-mcp-manage/docs`（默认配置） 可看管理 API。服务直接运行在主机上，不使用 Docker。配置只在进程首次读取时加载一次，修改后重启服务生效。

打包发布执行 python pack.py，生成 dist/<仓库名>-<时间戳>.zip（时间戳为北京时间 YYYYMMDDHHMMSS；同一秒重复打包会覆盖同名文件，Git 版本与修订信息在打包报告中显示）。压缩包只含 git 跟踪的文件及其当前内容，文件直接位于压缩包根目录、不再包一层目录；未跟踪与被忽略的文件（.venv、__pycache__、.env、dist、applog）不会进入；文本文件按仓库存储的行尾写入，在 Windows 上打包也能直接解压到 Linux 运行。--rev <提交或标签> 归档指定版本，-o 指定输出路径，--prefix app/ 按需在包内加一层目录。设计见 [docs/design/pack-script.md](docs/design/pack-script.md)。

## 配置与数据库

启动按文件名执行基线及增量 SQL。20261216_001_server_endpoint.sql 仅在缺列时添加可空 normalized_endpoint，须由有权限的角色执行。保留旧库已有约束。创建及修改端点时原样同步该列，重复端点或重复绑定返回 400。数据库异常日志包含驱动类型、SQLSTATE 及可用的表、列、约束信息。升级前按服务 search_path 执行[六表只读检查](docs/database/schema-drift.sql)，参见[兼容说明](docs/design/server-schema.md)。

配置按来源固定拆分，互不重叠：config.yaml 只保存进程引导配置（server、testing、nacos 三段），不读取环境变量；数据库、白泽服务、Textwise 地址、工号切换等部署环境的值只来自 Nacos，不写入仓库，也不在 config.yaml 中重复声明。同一项配置只有一个来源，不按开关切换，也没有本地回退。

| config.yaml 配置 | 内容 |
|---|---|
| server.context_path | 服务上下文根，默认 `/baize-mcp-manage`。支持多级路径，如 `/platform/baize`。首尾斜杠可省略，每段使用字母、数字或 `-._~`，不允许空段、单独的 `.` 或 `..`。 |
| server.host、server.port | 服务监听地址和端口，默认 127.0.0.1:8000；需要供其他机器访问时 host 改为 0.0.0.0。 |
| server.log_level | 日志级别，默认 INFO；可选 TRACE、DEBUG、INFO、SUCCESS、WARNING、ERROR、CRITICAL，大小写均可，同时作用于 loguru 与标准 logging。 |
| server.log_dir | 运行日志文件目录，默认 `./applog/logs`，日志文件名固定为 `baize-mcp-manage.log`。相对路径以服务目录（main.py 所在目录）为基准，与启动时所在的目录无关；对接日志观测平台时填写平台要求的目录，如 `/applog/logs`。不能为空，不能含花括号。 |
| server.operation_log_dir | 操作日志文件 `operation.log` 的目录，可选；不配置时与 `server.log_dir` 相同。相对路径的基准与 `server.log_dir` 一致，目录不存在时自动创建。不能为空，不能含花括号。 |
| testing.database_roundtrip | 默认 false；为 true 时 `tests/test_database_roundtrip.py` 会在 Nacos 指向的数据库中建表并写入测试数据，只对一次性测试库开启。 |
| nacos.server_addresses | Nacos 地址，如 nacos.example.invalid:8848。服务启动时必须能访问，否则无法启动。 |
| nacos.namespace | Nacos 命名空间 ID。 |
| nacos.group | 配置分组，默认 DEFAULT_GROUP。 |
| nacos.data_id、nacos.environment | data_id 优先；未配置时按 MCPMagenementService-{environment}.yaml 生成（保留原拼写）。 |

Nacos 中的配置文档包含以下配置项，这些段落只能配置在 Nacos 中：

| Nacos 配置 | 内容 |
|---|---|
| database.url | SQLAlchemy 数据库连接串，优先使用；本包附 PostgreSQL psycopg 驱动。 |
| database.host/port/user/password/database | 未配置 database.url 时用于拼装数据库连接。password 写明文，不要预先做 URL 编码，代码会自动转义 @ 等特殊字符。 |
| database.pool_size、database.max_overflow、database.pool_timeout | 连接池参数，可选，默认 20 / 20 / 5：常驻 20 个连接，峰值可再新建 20 个，等待空闲连接最多 5 秒，超时按 500 返回。按「(pool_size + max_overflow) × 实例数」小于数据库 max_connections 核对余量；这三个参数不要写进 database.url，否则启动报错。设计见 [连接池设计](docs/design/database-pool.md)。 |
| mcp.baizeagent.url | Dify API 根地址，包含现网要求的 /v1 等前缀。 |
| mcp.baizeagent.subscribed | 用户订阅查询地址，沿用 userId、type 参数和 data 列表响应。 |
| mcp.baizeagent.apiKey | 应用凭据查询地址，沿用 difyAppId、userId、type 参数和 data 字段。 |
| mcp.tool_secrets | 托管 Header 的凭据、允许的作者与目标地址，结构见「工具托管 Header」。 |
| textwise.url | Textwise 服务根地址，用于返回作者展示名，见「市场作者展示」。留空则返回原始工号。 |
| account_migration.url | 工号切换的换号接口完整地址，见「工号切换」。留空则不注册任务。 |
| account_migration.cron | 工号切换的触发时间，可选，默认 `0 2 * * *`（每天 02:00，北京时间），与 url 同属 account_migration 段。 |

Nacos 中的配置文档示例（值由部署环境填写）：

    textwise:
      url: "https://textwise.example.invalid"  # 替换为同环境服务根地址
    account_migration:
      url: <换号接口完整地址>
      cron: "0 2 * * *"  # 可选，标准 5 段 cron 表达式，北京时间
    database:
      host: <数据库地址>
      port: 5432
      user: <数据库用户>
      password: <明文密码>
      database: <数据库名>
      # 连接池参数可选，以下为默认值；按数据库 max_connections 余量调整。
      pool_size: 20
      max_overflow: 20
      pool_timeout: 5
    mcp:
      baizeagent:
        url: <Dify API 根地址>
        subscribed: <订阅查询地址>
        apiKey: <凭据查询地址>

也可以用一条 database.url 连接串代替 database 下的 host/port/user/password/database。

该 Nacos 无鉴权，不需要 nacos.username、nacos.password。server、testing 与 nacos 段只取自本地 config.yaml；database、mcp、textwise、account_migration 段只取自 Nacos。远程 YAML 为空、YAML 非法或缺少 database、mcp.baizeagent 字段时会直接报错，config.yaml 中的同名段不能替代。Nacos 不可达时服务无法启动。应用调用凭据仍按用户和应用实时查询。入口应沿用能验证并覆盖身份头的网关。企业 CA 安装到宿主机信任链。启动时不调用 ORM 自动建表。每次运行 app.sh 或 main.py，在监听端口前按文件名升序执行 [resouces/sql](resouces/sql/README.md) 直属的全部 UTF-8 SQL 文件。脚本必须幂等，随包提交，数据库账号需具备对应权限。多实例通过 PostgreSQL 事务锁串行执行，失败整批回滚并终止启动。目录无 SQL 时跳过，目录缺失时启动失败。详见[设计](docs/design/startup-sql.md)和[验证记录](docs/verify/startup-sql.md)。复用 t_mcp_tool、t_mcp_server、t_mcp_tool_reference、t_mcp_market_usage、t_mcp_baize_tool、t_mcp_baize_usage 六张表。全新部署先创建 PostgreSQL 数据库并选定目标 schema，再启动服务自动执行 [000_init_db.sql](resouces/sql/000_init_db.sql)，也可直接用 psql -X -v ON_ERROR_STOP=1 -1 -f resouces/sql/000_init_db.sql 在目标空库初始化。基线创建六张表、主键、唯一约束及普通索引。已有同名表不会自动修正列和约束，升级需核查存量结构并执行对应增量 SQL。普通索引首次创建可能阻塞写入。

## 日志

进程内所有日志统一由 loguru 写入运行日志文件，包括 uvicorn 的启动与访问日志，以及 FastMCP、SQLAlchemy、httpx 等经标准 logging 模块写出的记录；FastMCP 与 uvicorn 自带的 handler 会被移除，避免出现不带时间戳的格式。运行日志文件是 `server.log_dir`（默认 `./applog/logs`）下的 `baize-mcp-manage.log`，对接日志观测平台时把 `server.log_dir` 改为平台要求的目录（如 `/applog/logs`）。日志目录不存在时自动创建，目录不可写时服务启动失败。记录跨天（北京时间）或单文件超过 100 MB 时滚动，旧文件改名为 `baize-mcp-manage.<创建时间>.log`，仍匹配平台的 `*.log`；每次滚动时删除 30 天前的旧文件。

管理 API 增删改查完成后写一条 ADS 审计到 `server.operation_log_dir` 下的 `operation.log`（未配置该目录时为 `server.log_dir`），含失败请求。Docker 部署目录配置为 `/applog/{subapp}/logs`。详见 [ADS 操作日志](docs/design/ads-audit.md)。

直接运行 `python main.py` 时，终端、IDE 控制台和 stderr 管道均可接收日志；stderr 重定向到普通文件时（例如经 `./app.sh` 启动）只写日志文件，`../applog/terminal.log` 只保留日志接管之前的进程原始输出，例如 config.yaml 缺失或 Nacos 不可达时的启动报错。每行形如 `2026-12-01 10:49:30.609 +08:00 | INFO     | src.mcp_management.services.tool_service:import_tools_from_spec:43 - Spec demo parse success.`，依次为时间、级别、来源 logger:函数:行号、消息，异常堆栈紧跟在消息之后且不输出变量值。时间戳固定为 UTC+8（Asia/Shanghai），不随主机时区变化。日志文件为 UTF-8 纯文本，终端下自动着色；写入经由后台队列，不阻塞事件循环。配置入口为 src/utils/common_logger.py 的 setup_logging，业务代码通过 from src.utils.common_logger import logger 取得 logger，占位符使用 {}（不支持 %s），logger.exception 自动附带堆栈。设计见 [运行日志落文件](docs/design/log-file-storage.md) 与 [日志切换到 loguru](docs/design/logging-loguru.md)。

将 `config.yaml` 中的 `server.log_level` 设为 `DEBUG` 并重启后，日志会输出 HTTP 请求方法、原始路径、查询参数及已读取的 JSON 或表单参数；DEBUG 级别下日志量明显增大，排查后应改回 INFO。HTTP 4xx、5xx 或未处理异常会在服务工作目录的 `logs/request-errors/` 中生成独立的 JSON 文件，文件名与日志中的 `request_id` 对应。DEBUG 日志和错误文件都记录请求中存在的 `x-user-id`、`x-app-id`，请求头采集仅限这两个字段。错误文件的生成独立于日志级别。详见 [HTTP 请求日志与失败记录](docs/design/request-diagnostics.md)。

## 入口与行为

所有入口（含 `/docs`、`/redoc`、`/openapi.json`）均相对于 `server.context_path`。网关须保留上下文根转发，客户端和探针也须使用完整路径。无前缀的旧地址返回 404。更改配置后重启服务。详见[上下文根设计](docs/design/context-path.md)。

| 相对于上下文根的入口 | 功能 |
|---|---|
| /api_mkt/tool、/api_mkt/tool/{tool_id} | 导入 OpenAPI、列举、查询、更新和删除工具。更新保留原工具 ID 和服务绑定。工具名称全局唯一：新增或改名为已存在的名称时返回「MCP工具名称“{name}”已存在，请更换名称后重试」（导入 400、更新 409）；同一作者按相同地址重新导入视为更新原工具。 |
| /api_mkt/servers、/api_mkt/servers/{server_id} | 创建、查询、列举、修改和删除市场服务及工具绑定。 |
| /bz_router/tool、/bz_router/tool/{app_id} | 注册和删除白泽应用工具。重复 operationId 返回 409「[duplicate name] MCP工具名称“{name}”已存在，请更换名称后重试」。 |
| /mcp_mkt | 原分支的预留路由，源码未定义实际 HTTP 操作。 |
| /market/mcp/<endpoint> | 按数据库服务绑定发现及调用工具。例：数据库 endpoint 为 /orders，默认完整地址为 `/baize-mcp-manage/market/mcp/orders`。 |
| /baize/mcp | 按订阅暴露白泽工具，执行时重新校验订阅、取凭据并处理 Dify 流。 |

业务统一从 src/utils/outbound.py 获取客户端。所有业务 HTTP 客户端访问回环地址、rnd.huawei.com 及其子域时直连，并使用宿主机信任的 CA 校验证书。请将企业根 CA 安装到运行服务的账号可用的信任库。其余目标沿用客户端默认代理与证书设置。

管理写入在事务内完成。市场运行时按请求读入口绑定，编译结果按名称、上游地址和路由内容缓存。撤销绑定后，新请求的直接调用仍需重新通过绑定检查。此实现采用读库方案，未引入发布版本表或消息总线。跨副本可见性取决于数据库的一致性；灰度前需估算 list/call 流量下的读库开销。

新导入的市场工具把单 operation 的规范存入原 route JSON 列，标记 format=openapi-v1；运行时兼读受支持的旧 route 片段。缺少响应定义、存在悬空引用或无法恢复请求体时显式失败。旧 2.x 程序无法保证读取新格式；首次演练使用测试库副本，回退时同时考虑新写入的工具记录。白泽新注册按 chatflow/workflow 生成请求契约；历史 tool_openapi 用库内原规范恢复。原客户端的特殊字段、分页过滤及异常语义应使用企业样本对照验证。

## 源码入口

- main.py、app.sh、src/config/settings.py、src/mcp_runtime/app.py：进程入口、config.yaml 引导配置与 Nacos 配置加载、两套 MCP 应用、REST 挂载及生命周期。
- pack.py：把 git 跟踪的文件归档为 dist/<仓库名>-<时间戳>.zip，仅用标准库与 git。
- src/utils/common_logger.py：loguru 统一日志出口，拦截标准 logging，为每行加 UTC+8 时间戳，并写入 `server.log_dir` 下按天滚动的运行日志文件和 `server.operation_log_dir` 下的操作日志文件。
- src/utils/operation_log.py：操作日志中间件，管理接口的请求处理完后写一条记录到 `operation.log`。
- AGENTS.md、docs/design、docs/verify：开发规范、验证规范，以及需求设计文档与验证文档的归档；改动前先读 AGENTS.md。
- src/mcp_management：管理 API、请求/响应模型、事务内写入。
- src/database：与原表对应的 SQLAlchemy 模型及 mapper。
- src/tool_definition/importer.py、model.py：OpenAPI 编译与旧记录还原。
- src/mcp_runtime/repository.py、catalog.py、access.py：读取有效绑定、缓存编译结果、调用前校验。
- src/mcp_runtime/providers.py、upstream.py：请求作用域 Provider 基类（启动期不枚举、失败记录完整堆栈），工具上游客户端（回环地址不走代理）。
- src/tool_definition/baize_schema.py、src/mcp_runtime/identity.py、dify.py：白泽工具定义、订阅与凭据、SSE 终态处理。

## 验证

    python -m unittest discover -s tests -v

无需企业配置即可运行核心和静态契约测试；配置缺失或占位值只会在实际连接时失败。具备 FastMCP 4.2.6 与 httpx2 时，test_fastmcp_live 会使用真实 MCP 客户端和模拟 HTTP 上游，并在一个拦截回环请求的假代理下启动两套 MCP 应用，验证 initialize、list_tools、call_tool 不受代理影响。test_database_roundtrip 默认跳过；把 config.yaml 的 database 指向一次性 PostgreSQL 测试库，并把 testing.database_roundtrip 设为 true 后，该测试会显式建表，启动统一服务与本地模拟上游，依次执行 REST 发布、绑定、MCP 发现和调用、撤销绑定、直接调用被拒，并检查上游收到的请求次数。不要在正式库上开启该开关。

交付环境检查结果：本机执行 python -m unittest discover -s tests -v 为 27 项通过、1 项跳过（test_database_roundtrip 需显式开启），Nacos 配置加载已用模拟响应验证。已检查压缩包本地导入路径和 Python 语法。企业包源安装、ASGI 宿主启动、实际 Nacos 连接、实际数据兼容性和 Dify 端到端尚待联调。

2026-12-01 代理处理改动（docs/design/mcp-loopback-proxy.md）后，在 fastmcp 4.2.6 + httpx2 环境为 43 项通过、1 项跳过；连接真实数据库的三个集成用例需在配置了系统代理的企业机器上补验，见 [docs/verify/mcp-loopback-proxy.md](docs/verify/mcp-loopback-proxy.md)。验收脚本访问本机服务的 REST 与 MCP 客户端均忽略代理设置。

2026-12-02 同名工具校验改动（[docs/design/duplicate-tool-name.md](docs/design/duplicate-tool-name.md)）后为 69 项通过、1 项跳过（test_database_roundtrip 需显式开启），同名场景由 tests/test_tool_names.py 使用内存数据库覆盖；集成验收脚本中的同名断言待连接测试库补验，见 [docs/verify/duplicate-tool-name.md](docs/verify/duplicate-tool-name.md)。

## 工具托管 Header

OpenAPI 的 Header 参数可通过 `x-baize-managed-value: "${secret:hw.key}"` 引用平台配置。只能引用整个 Header 值；该参数不会暴露给 MCP 调用方，调用方传入同名字段会被拒绝。例如：

```yaml
parameters:
  - name: x-hw-key
    in: header
    required: true
    schema: {type: string}
    x-baize-managed-value: "${secret:hw.key}"
```

在 Nacos 配置的 `mcp` 段配置：

```yaml
mcp:
  baizeagent: {url: "已有地址", subscribed: "已有地址", apiKey: "已有地址"}
  tool_secrets:
    hw.key:
      value: "实际凭据"
      allowed_authors: ["alice"]
      allowed_targets: ["https://api.example.com/users"]
```

`allowed_authors` 使用工具作者的用户 ID 精确匹配；完整条目 `"*"` 允许所有非空作者。`allowed_targets` 精确匹配 server URL 与 OpenAPI 操作路径拼接，路径变量保留 `{name}`；完整条目 `"*"` 允许所有目标。两者均不支持部分通配模式。只允许 HTTPS，调用时校验服务端证书。配置在启动时加载，修改后重启生效。Nacos 目前保存明文，须限制访问权限，真实凭据不得提交 Git。缺失配置或授权失败时不发送上游请求。设计见 [托管 Header 设计](docs/design/managed-headers.md)。

### 工号切换

所有副本沿用相同启动命令及配置。account_migration 段取自 Nacos：url 为完整换号接口地址，留空则跳过注册；cron 为标准 5 段 cron 表达式（分 时 日 月 周），按北京时间解释，默认 `0 2 * * *`（每天 02:00），与 url 放在同一段。表达式在启动时校验，非法值报 `account_migration.cron must be a 5-field cron expression`。修改后重启生效。所有副本需连接同一 PostgreSQL 主库，直连或使用会话池；事务级连接代理不适用于会话锁。

启动日志会打印定时任务信息。未配置地址时记录 WARNING `Account migration scheduler disabled: account_migration.url is empty`；注册成功后记录 INFO `Account migration scheduler started: job=account_migration cron='0 2 * * *' timezone=Asia/Shanghai next_run=<下次执行时间>`，next_run 为北京时间。日志不包含换号接口地址。

持锁实例负责本轮迁移；其他实例同时触发时立即跳过。任务结束后才触发的实例可能重扫。服务全部停机时错过的执行不会自动补跑。

任务更新三张资源表的 author 和两张历史调用表的 user_id。托管 Header 使用具体工号授权时须同步维护 allowed_authors。

### 市场作者展示

在 Nacos 中配置 `textwise.url` 为 Textwise 服务根地址。配置在重启后生效。工具与服务响应通过原字段 `author` 返回作者展示名。缺少配置或人员查询失败时返回原始工号。每个 worker 在内存中最多保存 4096 个工号对应的姓名，成功结果有效期为 24 小时。

市场列表等待本页全部作者完成查询。超过 8 个未命中缓存的作者会分批查询；单个请求超时仅影响对应作者。

### 工具绑定和升级检查

服务创建和更新拒绝重复工具 ID（400）。更新时用 `tool_list: []` 清空绑定，空更新或显式 null 返回 422。
非法排序返回 422。市场和白泽工具的名称分别在各自表内唯一。现有数据库升级前请核对
[索引与约束评审清单](docs/design/runtime-integrity.md)，服务不会自动修改已有表。

## 本服务内的资源管理与观测

同一部署单元内完成升级。AM、Dify、Textwise、网关和 Nacos 无需修改接口、请求参数或配置。
服务本身需安装更新后的依赖。Linux x86_64 与 Python 3.12 可执行
`python -m pip install -r requirements.txt -c requirements.lock` 使用验证版本。其他平台按 requirements.txt 安装。
本地质量检查先安装 requirements-dev.txt，再运行 `sh build_scripts/verify.sh`。

新增运维端点沿用 server.context_path。GET /health/live 表示进程存活；
GET /health/ready 检查生命周期及数据库，等待最多两秒，失败返回 503。
健康检查不出现在业务 OpenAPI 中。响应附加 X-Request-ID。
Uvicorn 连接保活 30 秒。市场调用预算 30 秒，AM 单次查询 10 秒，Dify 流式调用预算 60 秒。
使用统计按尝试次数异步批写，正常关停排空，异常退出、持续过载或写入失败可能丢失。
ADS 审计仍独立写 operation.log。详见[运行时设计](docs/design/runtime-hardening.md)与[验证记录](docs/verify/runtime-hardening.md)。
