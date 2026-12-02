# 验证记录：数据库连接池容量与超时可配置

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-02（Asia/Shanghai） |
| 关联设计 | docs/design/database-pool.md |
| 变更范围 | 基于 d1f531d；src/config/settings.py、src/database/conn.py、tests/test_config.py、tests/test_managed_headers_fastmcp4.py、README.md、docs/design/database-pool.md、docs/design/README.md |
| 结论 | 有条件通过：本机 62 项测试 `OK`；`compileall` 因本机拦截 `python.exe` 写 `.pyc` 改用等价的内存编译验证；压测复测与集成验收待部署环境补验 |

## 1. 验证范围

1. 根因判断有据：连接池使用 SQLAlchemy 默认值 5 / 10 / 30 秒，anyio 同步接口线程上限为 40，FastAPI 的依赖收尾不被工作线程上限饿死，overflow 连接归还即关闭。
2. `database.pool_size`、`database.max_overflow`、`database.pool_timeout` 缺省取 20 / 20 / 5，显式配置生效，`null` 视为缺省，`database.url` 与字段两种配置方式都适用，Nacos 下发的值同样生效。
3. 非法值抛带完整字段名的 `ValueError`；`database.url` 中出现同名连接池参数时启动即报错。
4. `create_engine` 实际收到配置的连接池参数。
5. 既有用例不受影响：全量 `unittest` 通过。

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows（DESKTOP-DHFPCBN），项目 `.venv`，Python 3.13.3 |
| 关键依赖版本 | fastapi 0.165.0、starlette 1.10.0、sqlalchemy 2.0.58、anyio 4.16.0、uvicorn 0.55.0、psycopg 3.3.9、fastapi-pagination 0.16.3；fastmcp 与 httpx2 已安装（test_fastmcp_live 实际执行） |
| 数据库 / Nacos | 不可用：config.yaml 指向占位地址 `nacos.example.invalid`，测试全部使用模拟配置 |
| 执行限制 | 非受限沙箱（danger-full-access，无需审批）。但本机 `python.exe` 无法在工作区 `__pycache__` 目录创建文件：同一用户下 pwsh 可以写入，目录权限对 Authenticated Users 已含 Modify，判定为安全软件按可执行文件拦截写入，与代码无关；未修改任何文件权限 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 根因事实核对 | 在项目虚拟环境中读取已安装包版本、anyio 默认线程上限、`create_engine` 默认连接池参数、FastAPI `contextmanager_in_threadpool` 源码 | 与设计文档 3.1、3.2 一致 |
| V2 | overflow 连接归还即关闭 | `QueuePool(pool_size=2, max_overflow=2)` 上每轮 4 个并发取出再归还，统计 `connect` 事件次数 | 每轮新建 2 个连接 |
| V3 | 语法 | `python -m compileall -q main.py pack.py src tests` | 无输出 |
| V3' | 语法（等价替代） | 对同一组文件逐个 `compile(source, filename, 'exec')`，不写字节码 | 全部通过 |
| V4 | 单元测试 | `.venv\Scripts\python.exe -m unittest discover -s tests -v` | `OK` |
| V5 | 新增用例 | test_config 中 5 个新用例 | 全部 ok |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | `anyio default thread limiter = 40`；`engine pool: QueuePool size= 5 max_overflow= 10 timeout= 30.0`；FastAPI 的 `__exit__` 使用独立的 `CapacityLimiter(1)` |
| V2 | 通过 | 三轮后累计新建连接数为 4 / 6 / 8，空闲后 `checkedin: 2 overflow: 0` |
| V3 | 未按原命令通过 | 9 个需要重新写入 `.pyc` 的文件报 `PermissionError`，两次重跑结果相同；原因见第 2 节「执行限制」 |
| V3' | 通过 | `compiled 65 files: OK` |
| V4 | 通过 | `Ran 62 tests in 6.229s` / `OK (skipped=1)` |
| V5 | 通过 | test_pool_defaults_and_overrides、test_pool_values_are_validated、test_pool_options_in_url_are_rejected、test_nacos_delivers_pool_options、test_engine_uses_configured_pool 均 ok |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | test_config 全部用例，含 5 个新增用例；test_fastmcp_live 经 `load_config` 注入配置后启动两套 MCP 应用 | 通过 | 无 |
| 日志 | test_logging、test_logging.RequestDiagnosticsTests | 通过 | 无 |
| 管理 API | test_management_contract（路由清单未变） | 通过 | 接口行为未改动；真实数据库下的验收见第 6 节 |
| 数据库 | test_engine_uses_configured_pool 验证引擎装配；V2 验证 overflow 行为 | 通过 | test_database_roundtrip 需一次性测试库，本机无数据库，已跳过 |
| 市场 MCP | test_core、test_publication、test_fastmcp_live | 通过 | 这些用例不触达连接池等待逻辑；压测复测见第 9 节 |
| 白泽 MCP | test_fastmcp_live、test_publication.test_baize_schema | 通过 | 同上 |
| OpenAPI 编译与 Dify 流 | test_publication、test_fastmcp_live | 通过 | 本次未改动 |
| 打包 | test_pack | 通过 | 本次未改动 |
| 文档 | README 配置表与示例、设计文档、本记录 | 已更新 | 无 |

## 6. 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 需要运行中的服务与可达的数据库、Nacos，本机均为占位配置；本次改动不改变请求处理路径，计划在部署主机补验 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip | 跳过 | `OK (skipped=1)`；需一次性 PostgreSQL 与 `testing.database_roundtrip: true` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | test_engine_uses_configured_pool 报 `AttributeError: 'QueuePool' object has no attribute 'max_overflow'` | SQLAlchemy 2.0.58 没有公开的 `max_overflow()` 访问器 | 断言改用 `_max_overflow` 并加注释 | ok |
| 1 | `compileall` 对 9 个文件报 `PermissionError`，无法写入 `__pycache__\*.pyc.*` | 本机安全软件拦截 `python.exe` 在工作区创建文件：同一用户下 pwsh 可写，目录权限含 Modify | 不属于代码问题，未改动文件权限；改用内存编译完成同等校验（V3'） | V3' 通过 |

## 8. 证据

V1（版本与默认值）：

    fastapi==0.165.0 starlette==1.10.0 sqlalchemy==2.0.58 anyio==4.16.0 uvicorn==0.55.0 psycopg==3.3.9
    anyio default thread limiter = 40
    engine pool: QueuePool size= 5 max_overflow= 10 timeout= 30.0

V2（overflow 归还即关闭）：

    opens after cycle1: 4 | cycle2: 6 | cycle3: 8
    pool checkedout: 0 checkedin: 2 overflow: 0

V3'（内存编译）与 V4（单元测试）：

    compiled 65 files: OK
    Ran 62 tests in 6.229s
    OK (skipped=1)

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| `python -m compileall -q main.py pack.py src tests` 原命令无输出 | 本机拦截 `python.exe` 写入 `.pyc` | 在部署主机或任一 `python.exe` 可写工作区的环境执行一次 |
| 压测复测 | 本机无数据库与 Nacos | 部署新版后以同样压力复测：不再出现 `QueuePool limit` 日志；若仍出现，按设计文档第 6 节调整 `pool_size`、`max_overflow`，并排查数据库侧耗时 |
| 集成验收三用例 | 需要运行中的服务与测试库 | 在部署主机执行 `python tests/integration/market_acceptance.py --base-url http://127.0.0.1:8000` |
| 部署前核对数据库连接数上限 | 默认上限从 15 提高到 40 | 确认 `(pool_size + max_overflow) × 实例数` 小于 PostgreSQL `max_connections` |
| `t_mcp_tool_reference` 索引、连接池超时改 503 | 涉及生产 DDL 与对外契约 | 单独评审，见设计文档第 5 节 |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-02 | 新增本记录 | 待提交 |
