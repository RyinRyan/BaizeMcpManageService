# AGENTS.md

本文件面向在本仓库工作的开发者与 AI 编码代理，规定三件事：怎么写代码（开发规范）、怎么证明改对了（验证规范）、设计与验证文档放在哪里（文档归档）。运行与配置细节以 [README.md](README.md) 为准，本文件不重复。

## 项目概览

- 单进程 FastMCP 4 服务：管理 REST API 与两套 MCP 应用共用同一端口、同一 PostgreSQL 数据库（六张表）。
- 入口 `main.py`：读取 `config.yaml` 的引导配置并拉取 Nacos 配置 → `setup_logging` → `uvicorn.run(create_app(), log_config=None)`。
- 部署形态：在主机上以 `./app.sh` 或 `python main.py` 直接运行，不使用 Docker；运行日志写入 `server.log_dir`（默认 `./applog/logs/baize-mcp-manage.log`），只在交互式终端中同时输出到 stderr。
- Python 3.11+（fastmcp 4.2.6、fastapi、uvicorn 等均要求 Python >=3.11）。依赖以 `requirements.txt` 为准，全部可从公共 PyPI 取得 wheel；使用企业源时需确认其已同步这些版本。

## 目录结构

| 路径 | 内容 |
|---|---|
| `main.py`、`app.sh` | 进程入口与启动 |
| `pack.py` | 打包脚本：把 git 跟踪的文件归档为 `dist/<仓库名>-<时间戳>.zip`，文件直接位于压缩包根目录，只用标准库与 git，行尾按仓库存储内容写入 |
| `config.yaml` | 非敏感配置；`server`、`testing`、`nacos` 三段始终取自此文件 |
| `src/config/settings.py` | 配置加载与校验，`settings()` 进程内缓存一次 |
| `src/mcp_management/` | 管理 API：`routers/` → `services/`（`@transactional`）→ `schemas/`（请求/响应模型、全局异常处理） |
| `src/database/` | `table/` SQLAlchemy 模型、`mapper/` 查询与写入、`conn.py` 引擎与会话、`init_test_db.py` 显式建表 |
| `src/mcp_runtime/` | 市场 MCP（`/market/mcp/<endpoint>`）与白泽 MCP（`/baize/mcp`）：绑定读取、编译缓存、调用前校验、Dify 流处理；`providers.py` 请求作用域 Provider 基类，`upstream.py` 工具上游客户端 |
| `src/tool_definition/` | 管理和运行时共享的 OpenAPI 编译、工具定义转换及历史格式兼容 |
| `src/jobs/` | 工号迁移调度、分布式锁和上游查询，数据库分页与更新见 account_mapper.py |
| `src/utils/` | `common_logger.py`（loguru）、`decorators.py`（事务）、`constants.py`（`TZ_UTC_8`）、`time_util.py` |
| `tests/` | unittest 用例；`tests/integration/` 为针对运行中服务的验收脚本 |
| `docs/design/` | 需求与设计文档 |
| `docs/verify/` | 验证记录 |
| `AGENTS.md` | 本文件 |

## 常用命令

在项目根目录执行，建议先 `python3 -m venv .venv` 并激活：

    python -m pip install -r requirements.txt        # 安装依赖
    ./app.sh                                         # 或 python main.py，监听 config.yaml 的 server.host:port
    python -m unittest discover -s tests -v          # 单元与契约测试
    python -m src.database.init_test_db              # 仅对空测试库显式建六张表
    python tests/integration/market_acceptance.py --base-url http://127.0.0.1:8000/baize-mcp-manage   # 集成验收，服务运行中执行
    python pack.py [--rev TAG]                       # 把 git 跟踪的文件打包到 dist/

## 开发规范

新增任何中间件前必须先征得用户明确同意。

### 配置

1. 程序只读 `config.yaml`，不读环境变量。配置在进程首次读取时加载一次，修改后重启生效；不要引入热加载或第三个配置源。
2. config.yaml 与 Nacos 按数据类别固定拆分，各管一类，互不重叠，来源不随任何开关改变：
   - 本地 `config.yaml` 随部署包发布，只承载进程引导配置：`server`、`testing`、`nacos` 三段。
   - 其余段落描述部署环境的值，只来自 Nacos：`database`、`mcp`、`textwise`、`account_migration`。远程配置为空或非法直接报错，不回退本地值；Nacos 不可达时服务无法启动。
   - 同一项配置只能在一个来源中声明。Nacos 管理的段落不得出现在 `config.yaml` 中，即使作为占位值；也不得提供「本地优先」「Nacos 兜底」或按字段分别取值的开关。
3. 配置项面向数据类别而非业务场景：按「值是什么」命名和分组（如服务地址、数据库、调度时间），不按「哪个功能使用它」拆分。同一个值被多处使用时只声明一次，各处引用同一个键；新增配置项前先确认是否已有同值的键，有则复用，不再新增副本。
4. 新增配置项：先按第 2 条判定它属于哪一类，再在 `settings.py` 给出默认值与类型校验（非法值抛 `ValueError`，信息带完整字段名，如 `server.port must be an integer between 1 and 65535`），在 `tests/test_config.py` 补用例，并在 README 对应的配置表中登记：引导配置登记在「config.yaml 配置」表，其余登记在「Nacos 配置」表及示例中。
5. 账号、密码、apiKey、真实地址一律不得写入仓库，它们只属于 Nacos 中的段落；`.env*` 已被 `.gitignore` 忽略。

### 日志

1. 统一使用 `from src.utils.common_logger import logger`（loguru）。不要 `import logging`，不要 `print`。
2. 占位符用 `{}`：`logger.info('Spec {} parse success.', title)`，不支持 `%s`。消息里含字面花括号时不要传位置参数，先用 f-string 拼好。
3. 捕获异常的分支用 `logger.exception(...)` 自动附带堆栈；日志内容不得包含凭据或 Authorization 头。
4. 时间固定 UTC+8，格式由 `LOG_FORMAT` 统一。不要在格式里加 `{exception}`（loguru 自动追加，重复会打印两遍）；`diagnose=False` 是有意为之，避免堆栈打印变量值泄露密钥，不要改回。
5. uvicorn、FastMCP 等自带的 handler 由 `setup_logging` 接管；`main.py` 中 `uvicorn.run(..., log_config=None)` 必须保留，`setup_logging` 必须在导入 `src.mcp_runtime.app` 之后调用。
6. 运行日志消息用英文，与现有记录一致；面向用户的响应文案可沿用中文。
7. 运行日志文件只由 `setup_logging` 的文件 sink 写入：运行日志的目录取自 `server.log_dir`，操作日志的目录取自 `server.operation_log_dir`（未配置时与前者相同，相对路径以服务目录为基准），文件名、滚动与保留策略是 `common_logger.py` 的模块常量。业务代码不要另开文件 sink，也不要直接写日志文件。

### ADS 操作日志

1. **范围与时机**。匹配到 `/api_mkt/`、`/bz_router/`、`/mcp_mkt/` 管理路由的 GET、POST、PUT、PATCH、DELETE 请求，在请求结束时各记一条。覆盖列表、详情、写入、参数校验失败和业务异常。健康检查、未知路由及 MCP 协议调用不在管理审计范围内。
2. **Service 补充业务信息**。新增或修改管理操作时，调用 `set_operation_context(object_type, object_id, operation_type, operation_context)`。进入 Service 时先填操作类型和已知对象 ID，取得实际对象后再补充名称及 ID。例如创建服务后传入 `"MCP服务", mcp_server.id, "创建", f"创建MCP服务：{mcp_server.name}"`。同一请求多次补充只更新上下文。列表查询使用集合标识，批量导入记录总数及前 20 个工具的 ID 和名称。
3. **中间件判定结果**。`OperationLog` 汇总操作人、来源 IP、起止时间、HTTP 状态及耗时。以请求最终结果为准，事务提交失败记为失败。若校验在进入 Service 前失败，使用 HTTP 方法和路由模板标识应用 API。业务层无需自行调用 `log_operation` 或创建文件 sink。
4. **文件与字段**。`log_operation` 将审计记录写入 `server.operation_log_dir/operation.log`（未配置时为 `server.log_dir`），每条格式为 `时间 [线程名] WARN JSON`。保留 ADS 必填字段 `log_ID`、`operator_ip`、`operator`、`operation_time`、`object_type`、`object_id`、`operation_type`、`operation_commands`、`operation_result`、`log_print_time`，并记录结束时间及业务详情。失败原因使用固定分类。请求正文、查询参数值、原始异常、凭据和认证头禁止写入审计日志。

### 管理 API（`src/mcp_management`）

1. 分层：路由只做参数绑定与 `BaseResponse` 包装；业务写在 `services/` 的方法里并用 `@transactional` 装饰；SQL 只写在 `database/mapper/`；表结构只在 `database/table/`。
2. 响应统一 `BaseResponse[T]`；状态码用 `schemas/base_response.py` 的 `HttpStatusCode`；业务错误抛 `HTTPException`，框架级错误交给 `host.py` 注册的全局处理器，不要在路由里 try/except 吞掉。
3. 身份来自网关透传的请求头：管理接口要求 `x-user-id`，MCP 依赖 `x-user-id`、`x-app-id`；新增接口沿用 `Header(...)` 必填。
4. 分页用 `fastapi_pagination`：路由声明 `response_model=BaseResponse[Page[T]]` 并加 `dependencies=[Depends(pagination_ctx(Page[T]))]`。
5. 请求头、路径、方法、状态码、响应模型属于对外契约（见 [docs/design/contract-comparison.md](docs/design/contract-comparison.md)）。改动前先对照契约，改完同步设计文档与 `tests/test_management_contract.py`。

### 数据库

1. 复用六张表：t_mcp_tool、t_mcp_server、t_mcp_tool_reference、t_mcp_market_usage、t_mcp_baize_tool、t_mcp_baize_usage。启动先执行 `resouces/sql/000_init_db.sql`，再执行日期命名的增量 SQL。新部署必须可单独执行基线创建完整结构。模型变更同步维护该基线，并为存量库另增幂等脚本，验证新库重放全部增量也能成功。仅对空测试库使用 `python -m src.database.init_test_db`。
   **每次数据库变更（含表、字段、索引、约束及数据迁移）必须在同一变更中新增并提交对应的 `resouces/sql/YYYYMMDD_NNN_description.sql` 文件**。使用 UTF-8，按文件名递增，不覆盖历史增量脚本。每次启动全量重放，须验证存量库升级和连续执行两次结果一致。禁止显式事务控制和非事务语句，无法事务内执行的操作须单独评审并提供对应的启动校验 SQL。
2. 模型变更必须同步 `init_test_db.py` 所用 metadata、`tests/test_database_roundtrip.py` 与设计文档；生产库 DDL 需单独评审。
3. 驱动为 psycopg3（`postgresql+psycopg`）；连接串密码写明文，代码自动转义，不要预先 URL 编码。
4. `t_mcp_tool.route` 与 `t_mcp_baize_tool.tool_openapi` 是 JSON 列：新写入的 route 用 `format: openapi-v1` 的单 operation 文档，旧格式由 `src/tool_definition/model.py` 的 `spec_for` 兼读；不要引入第三种格式。

### 工号切换

所有涉及工号的新增功能都必须对接现有工号切换定时任务（`src/jobs/account_migration.py`）。复用已有工号字段时，确认该字段已纳入迁移范围；新增存储工号的表或字段时，在同一变更中将其纳入任务，并覆盖资源归属、业务关联及历史记录中实际使用的工号。仅查询或展示工号的功能应使用迁移后的工号。

回归测试须覆盖新增功能的换号场景，验证旧工号迁移后可通过新工号查询或使用原有数据；新增持久化字段还须验证任务重复执行时已迁移记录不再更新。

### MCP 运行时（`src/mcp_runtime`）

1. 传输为 stateless Streamable HTTP，每次 list/call 读库获取绑定。`Catalog` 只缓存编译结果（键为 name、base_url、route 内容的 SHA-256），不得缓存 endpoint 成员关系或身份信息。
2. 调用前必须经过 `access.require_binding` 校验当前绑定；撤销绑定后新请求立即拒绝。
3. `RESERVED = {"user", "authorization", "response_mode"}` 是保留参数名，工具入参与之冲突时剔除或拒绝。
4. 上游 TLS 默认校验证书（企业 CA 装进宿主机信任链）；市场工具超时 30s，白泽 60s；SSE 解析失败、未闭合帧、Dify 错误事件一律显式失败，不要吞掉。
5. 应用凭据按用户与应用实时查询（`identity.py`），不得缓存或落库。
6. 依赖请求头或请求路径的 Provider 必须继承 `providers.RequestScopedProvider`：FastMCP 在启动期调用 `get_tasks()` 枚举组件，直接继承 `Provider` 会在没有请求上下文时列出工具并以无堆栈的告警失败。Provider 的失败由基类用 `logger.exception` 记录后再交给 FastMCP 降级，不要另外吞掉。
7. 工具上游客户端只能通过 `upstream.upstream_client(base_url, timeout)` 创建：回环地址不走环境代理，其他地址行为不变。访问本机服务的测试客户端（REST、MCP）一律 `trust_env=False`，FastMCP `Client(url)` 默认读取系统与环境代理，要用 `StreamableHttpTransport(url, httpx_client_factory=...)` 传入。

### 代码风格与依赖

1. Python 3.11+ 语法，4 空格缩进，标识符与 docstring 用英文。文件头沿用同目录既有约定：`src/mcp_management` 下保留版权头，其他目录不加。
2. 公开函数带类型标注，模块级常量大写。每个 Python 文件都以一行模块 docstring 开头说明本文件的职责（`src/mcp_management` 下放在版权头之后），`__init__.py` 说明所属包，测试文件也不例外。
3. 时间统一用 `src/utils/constants.py` 的 `TZ_UTC_8` 与 `time_util.date_format`，不要各处手写时区。
4. 新依赖必须写入 `requirements.txt`（与现有风格一致的上限/下限），能从企业包源安装；带 C 扩展的依赖必须在部署主机平台有预编译 wheel，否则在验证记录中说明编译前提。不要引入 Docker、容器编排等部署方式。
5. 不要引入新的配置源、日志框架、Web 框架或 ORM。
6. import 只写在模块顶部，禁止在函数内部 import。生产代码（`main.py`、`pack.py`、`src/`）确实无法上提的例外登记在 `tests/architecture/test_code_style.py` 的 `FUNCTION_LEVEL_IMPORTS` 并写明原因，该名单只减不增。
7. 以上两条由 `tests/architecture/test_code_style.py` 静态检查：生产代码不得出现函数内 import，`main.py`、`pack.py`、`src/`、`tests/` 下每个 `.py` 文件必须有模块 docstring。

### CodeCheck 提交前自检（MR !12）

以下规则同时适用于业务代码和测试代码。提交前逐行检查本次新增和修改的 Python 代码。

- **G.CTL.03** 单个 `if`、`elif` 或 `while` 条件最多包含 3 个布尔子表达式。按判断项计数，换行不会减少判断项。超过上限时，拆分前置校验或合并同类判断。例如，校验日志目录时，先确认路径是字符串，再用 `any(char in value for char in "{}")` 统一检查左右花括号，保留短路求值顺序。
- **G.FMT.02** 每行最多 120 个字符，包含缩进、注释、模块文档字符串和正则表达式。优先精简过长的模块说明。断言过长时先将参数分行，正则仍过长时在括号内用相邻原始字符串分段，避免引入额外空格或改变匹配语义。

### 提交前强制架构检查

1. 每个新克隆安装 requirements-dev.txt，设置仓库本地 Git hooksPath 为 .githooks。已有自定义钩子时先保留并串联，避免覆盖。
2. 所有提交（含仅文档变更）必须对暂存区执行 .githooks/pre-commit。它调用 build_scripts/verify.sh，先执行 build_scripts/architecture.sh，再执行依赖检查、编译和全量回归。不得用 --no-verify 或跳过检查的提交方式。
3. 架构规则位于 tests/architecture/。新增规范须附可执行用例。检查失败时修复源代码、重新暂存再提交，禁止删除断言、放宽规则或增加白名单绕过。
4. 手工检查工作区用 sh build_scripts/architecture.sh。检查暂存区用 sh .githooks/pre-commit。工作区检查不能替代暂存区检查。

### Git

1. **小步提交，每次代码变更不超过 500 行。** 每个 commit 只完成一个可独立验证的主题。大任务先拆分，每完成一步就验证并提交。
2. 提交前运行 `git diff --cached --numstat`，将所有代码文件（含测试和脚本）的新增行与删除行相加。修改一行按删除一行、新增一行计，共 2 行。文档不计入代码行数。
3. 超过 500 行时按功能拆分，可用 `git add -p` 分块暂存。每次调整暂存区后重新统计，每个提交都必须通过上述暂存区检查。
4. 提交标题用英文祈使句、单行概括（如 `Add live HTTP and MCP lifecycle acceptance tests`）。
5. 不提交密钥、`.env*`、`__pycache__/`、虚拟环境、日志（见 `.gitignore`）。
6. 变更配置项、入口或对外行为时，必须在同一提交里更新 README 对应段落。

## 验证规范

### 每次改动必做

1. 语法：`python -m compileall -q main.py pack.py src tests` 无输出。
2. 单元测试：`python -m unittest discover -s tests -v` 全部通过。新增或修改的逻辑必须带测试：配置项对应 `tests/test_config.py`，日志对应 `tests/test_logging.py` 和 `tests/test_operation_log.py`，运行时对应 `tests/test_core.py`、`tests/test_publication.py`，路由清单对应 `tests/test_management_contract.py`，打包对应 `tests/test_pack.py`，import 位置与模块 docstring 对应 `tests/architecture/test_code_style.py`。
3. 冒烟：能连到数据库与 Nacos 时执行 `python main.py`，访问 `{server.context_path}/docs` 返回 200，`server.log_dir` 下的运行日志文件中 uvicorn 与业务日志都是 `时间 +08:00 | 级别 | 来源:函数:行号 - 消息` 格式。
4. 文档：README 的配置表、入口与行为表与实际一致；非平凡改动在 `docs/` 归档设计与验证记录（见下文）。

### 按改动类型追加

| 改动 | 追加验证 |
|---|---|
| 管理 API 路由、模型、错误码 | `tests/test_management_contract.py` 通过；对照 [docs/design/contract-comparison.md](docs/design/contract-comparison.md) 逐项核对；运行 `tests/integration/market_acceptance.py` |
| 数据库模型、mapper | `tests/test_database_roundtrip.py` 实际执行（一次性 PostgreSQL + `testing.database_roundtrip: true`，用完关闭） |
| MCP 运行时、OpenAPI 编译、Dify 流 | `tests/test_core.py`、`tests/test_publication.py`；具备 fastmcp 4.2.6 与 httpx2 的环境必须让 `tests/test_fastmcp_live.py` 执行而非跳过 |
| 日志 | 运行 `tests/test_logging.py` 和 `tests/test_operation_log.py`。涉及审计时验证业务对象、成功与失败各记一条、并发请求隔离、事务提交失败，以及 `operation.log` 的单行格式与敏感信息排除 |
| requirements | 新增依赖能从企业包源安装；在部署主机上 `python -c "import <包>"` 成功，`pip check` 无冲突 |
| config.yaml 结构 | `tests/test_config.py`；README 配置表 |

### 通过标准

- 用例不通过时必须迭代修复：先对照服务日志中同一请求的异常定位根因，修改后重新执行全部验证项，直到 `unittest` 输出 `OK`；不得带着未修复的失败用例交付或提交代码。修复确实受环境限制（外部服务不可达、没有数据库等）时，记录失败现象、已做的排查、阻塞原因与补验计划，结论只能写「不通过」或「有条件通过」，并在交付说明中明确告知用户。
- `unittest` 输出 `OK`。允许跳过的只有依赖环境的用例（`test_fastmcp_live`、`test_database_roundtrip`），且必须在验证记录中写明跳过原因与补验计划。
- 不得通过修改断言、缩小用例范围让测试通过；行为确需变化时同步更新契约文档与测试。
- 日志中不得出现密码、apiKey、Authorization 头。
- 冒烟或集成验证出现 500 时，先对照服务日志中同一请求的异常，再判断是环境问题还是代码问题。

### 验证记录

非平凡改动完成后在 `docs/verify/<topic>.md` 记录：环境（Python 与关键包版本、数据库/Nacos 是否可用、是否在受限沙箱中）、执行的命令、逐项结果（通过/失败/跳过及原因）、证据（日志或输出摘录）、遗留项与结论。模板见 [docs/verify/README.md](docs/verify/README.md)。

每份验证记录都必须包含以下两张表，缺一不可：

1. 功能模块覆盖表：逐个列出本次实际执行了验证的功能模块，至少对照本文件「目录结构」中的模块（配置、日志、管理 API、数据库、市场 MCP、白泽 MCP、OpenAPI 编译与 Dify 流、打包、文档），每个模块写明对应的命令或用例；没有执行的模块同样要列出，写明原因与补验计划。
2. 集成用例结果表：`tests/integration/market_acceptance.py` 的三个用例（`test_market_lifecycle`、`test_invalid_requests`、`test_baize_registration`）以及执行过的 `tests/test_database_roundtrip.py`，逐个用例写明通过 / 失败 / 跳过 / 未执行，并附脚本输出中对应的行；不得只写「集成测试通过」。本次改动不涉及集成路径时，在表中写明未执行及原因。

验证过程中出现过失败时，还要记录失败现象、定位到的根因、修复内容和重跑结果，不能只保留最终通过的状态。

## 文档归档

| 目录 | 放什么 | 何时写 |
|---|---|---|
| `docs/design/` | 需求与设计：背景、目标与非目标、方案与关键决策、备选取舍、接口/数据/配置影响、风险与回退 | 动手实现前；接口契约、数据格式、运行时行为、基础设施（配置、日志、部署）变化必须写 |
| `docs/verify/` | 验证记录：范围、环境、命令、逐项结果、证据、遗留、结论 | 验证完成后、交付前 |

- 命名 `<topic>.md`，kebab-case；同一主题的设计与验证记录使用相同 `<topic>`（如 `logging-loguru`）。两目录各自的 `README.md` 是索引和模板。
- 文档中的日期使用 Asia/Shanghai 时间；记录基线提交哈希或变更文件列表以便追溯。
- README 只保留运行必需的信息，设计细节与验证证据放到 `docs/`，README 用链接指向。
