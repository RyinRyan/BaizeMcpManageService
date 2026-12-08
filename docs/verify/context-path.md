# 服务上下文根验证

2026-12-07，基线 06d48ef。Windows 受限工作区，Python 3.13.3、FastAPI 0.165.0、Starlette 1.10.0、FastMCP 4.2.6、httpx2 2.17.0。测试使用回环 HTTP 服务、本次新建的一次性 PostgreSQL 集群以及模拟 Nacos 响应。仓库配置中的 Nacos 地址是示例值。

## 功能模块覆盖

| 模块 | 命令或用例 | 结果 |
|---|---|---|
| 配置 | test_config | 默认值、自定义多级路径、首尾斜杠、非法值和本地配置来源通过 |
| 日志 | test_logging、test_fastmcp_live | 通过；HTTP 诊断保留完整外部路径 |
| 管理 API | test_management_contract、market_acceptance | 有前缀请求命中路由，旧路径返回 404，尾斜杠跳转保留前缀 |
| 数据库 | test_database_roundtrip | 一次性 PostgreSQL 上发布、绑定、换号、调用及撤销通过 |
| 市场 MCP | test_fastmcp_live、test_market_lifecycle | 两级上下文根下完成发现和调用，实际数据库绑定未附加上下文根 |
| 白泽 MCP | test_fastmcp_live、test_baize_registration | 匿名和已订阅用户的目录、注册及删除通过 |
| OpenAPI 编译与 Dify 流 | test_core、test_publication、test_fastmcp_live | 通过；Swagger UI、ReDoc 指向带前缀的 OpenAPI，schema 的 servers 含正确前缀 |
| 打包 | test_pack | 通过 |
| 文档及风格 | test_code_style、git diff --check、对照 README 和接口契约 | 通过 |

## 集成用例结果

使用数据库往返测试及 tests/integration/market_acceptance.py 的原始用例。驱动在独立 Python 进程中用一次性数据库替代 Nacos 的数据库配置，启动真实 Uvicorn 服务，将验收 BASE 设为回环服务地址加 /baize-mcp-manage。该基址的 /docs 返回 200。下列摘录省略用例开始和结束之间的业务日志。

| 用例 | 结果 | unittest 输出 |
|---|---|---|
| test_market_lifecycle | 通过 | test_market_lifecycle (market_acceptance.Acceptance.test_market_lifecycle) ... ok |
| test_invalid_requests | 通过 | test_invalid_requests (market_acceptance.Acceptance.test_invalid_requests) ... ok |
| test_baize_registration | 通过 | test_baize_registration (market_acceptance.Acceptance.test_baize_registration) ... ok |
| test_publish_bind_discover_revoke | 通过 | test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... ok |

## 执行与结论

- 初次使用虚拟环境启动器时，编译无法写入 __pycache__，测试也未完成。使用同版本系统 Python，并通过 PYTHONPATH 加载项目虚拟环境依赖，python -m compileall -q main.py pack.py src tests 无输出。打包测试运行时隔离宿主继承的 Git 配置。
- 全量运行采用 unittest discover -s tests -v。新增管理契约用例初次运行在写入工作区错误日志时长时间等待，线程栈停在 tempfile._mkstemp_inner。将该用例的错误日志定向到独立临时目录后重新运行全部用例。为避免本机解释器在测试结果输出后等待退出，最终驱动在 unittest 返回后按其结果退出。
- 全量结果为 Ran 89 tests，OK (skipped=1)。默认关闭写数据库的用例，已在一次性集群单独补跑，输出 Ran 1 test，OK。三个集成验收用例输出 Ran 3 tests，OK。测试集群已停止。
- 本机验证通过。部署验收有条件通过，尚未连接企业 Nacos 和网关。部署后应分别从网关请求实际上下文根下的 /docs、管理接口和两套 MCP，确认网关保留前缀且探针使用新地址。

## 2026-12-08 补充：作者目录在宿主下丢失

基线 99a084e，即 00b8aba 引入宿主后的合并结果。现象：管理接口的 author 只剩工号，没有姓名；断点处 app.state.author_directory 为 None，启动日志仍然打印 Textwise author lookup enabled。

根因：宿主把内部 FastAPI 应用的生命周期当作自己的生命周期，Starlette 调用时传入的是最外层的宿主应用，作者目录因此写在宿主的 state 上；管理路由里的 request.app 是内部的 FastAPI 应用，两者的 state 互不相通。原有作者用例直接构造 AuthorDirectory，不经过启动流程，未能发现。

修复：src/mcp_runtime/app.py 的生命周期把作者目录写到内部 FastAPI 应用上；新增 test_author_directory_reaches_management_routes_after_startup，按 Uvicorn 的方式启动最外层应用，再从管理路由调用 display_response。

环境：Windows，Python 3.13.3、FastAPI 0.165.0、Starlette 1.10.0、FastMCP 4.2.6、httpx 0.29.0、uvicorn 0.55.0。在基线提交的独立副本上修改并验证；没有数据库和 Nacos，Textwise 用模拟响应。

| 编号 | 验证项 | 命令 / 步骤 | 结果 |
|---|---|---|---|
| 1 | 语法 | python -m compileall -q main.py pack.py src tests | 通过，无输出 |
| 2 | 修复前复现 | 新增用例在未修改的 app.py 上运行 | 失败：AssertionError: {'author': 'a001'} != {'author': '张三 001'} |
| 3 | 修复后回归 | 同一用例 | 通过 |
| 4 | 全量单元测试 | python -m unittest discover -s tests -v | 通过：Ran 90 tests in 12.064s，OK (skipped=1) |

### 功能模块覆盖（本次重跑）

| 模块 | 命令或用例 | 结果 |
|---|---|---|
| 配置 | test_config | 通过 |
| 日志 | test_logging | 通过 |
| 管理 API | test_management_contract，含新增用例 | 通过 |
| 数据库 | test_database_roundtrip | 跳过：默认关闭写库且本次没有一次性数据库；上线前在一次性 PostgreSQL 上开启 testing.database_roundtrip 补跑 |
| 市场 MCP | test_fastmcp_live、test_managed_headers_fastmcp4、test_core、test_publication | 通过，test_fastmcp_live 实际执行 |
| 白泽 MCP | test_fastmcp_live、test_tool_names | 通过 |
| OpenAPI 编译与 Dify 流 | test_core、test_publication | 通过 |
| 工号迁移 | test_account_migration | 通过 |
| 打包 | test_pack | 通过 |
| 文档及风格 | test_code_style、git diff --check、同步更新设计文档 | 通过 |

### 集成用例结果（本次重跑）

| 用例 | 结果 | 说明 |
|---|---|---|
| test_market_lifecycle | 未执行 | 需要连接数据库与 Nacos 的运行中服务，本次环境没有；部署后按 tests/integration/README.md 补跑 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip 的 test_publish_bind_discover_revoke | 跳过 | 输出 skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database' |

### 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 处理 | 重跑结果 |
|---|---|---|---|---|
| 1 | 新增用例在修复前失败，author 为 a001 | 作者目录写在宿主的 state 上 | 改为写到内部 FastAPI 应用 | 通过 |
| 2 | 受限沙箱内全量运行时 test_default_sink_queues_writes 报 PermissionError（WinError 5） | 沙箱禁止命名管道，loguru 的 enqueue 队列无法创建，与本次改动无关 | 在沙箱外用同一命令重跑全部用例 | Ran 90 tests，OK (skipped=1) |

结论：本机验证有条件通过。启动冒烟、集成验收和企业 Textwise 的连通性待部署环境补验。
