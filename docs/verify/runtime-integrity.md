# 运行时与绑定一致性验证

2026-12-13，基线 eec6277。隔离 Linux 工作区，Python 3.12、FastMCP 4.2.6、FastAPI 0.141.1、
SQLAlchemy 2.0.59、HTTPX 0.28.1、HTTPX2 2.18.1。临时 PostgreSQL 16.2 仅监听本机 TCP。
企业 Nacos 不可达，使用测试配置替代远程响应，未改仓库配置。未执行真实环境 main.py 启动及负载验证。

## 功能模块覆盖

| 模块 | 用例或命令 | 结果 |
|---|---|---|
| 语法 | python -m compileall -q main.py pack.py src tests | 通过 |
| 配置 | test_config、test_textwise_tls | 通过，证书策略未改 |
| 日志 | test_logging、test_operation_log | 通过 |
| 管理 API | test_management_contract、test_tool_names | 通过，21 项导入和再导入共两次 SELECT |
| 数据库 | test_runtime_integrity、test_database_roundtrip | 通过，50 项 ID 校验一次查询 |
| 市场 MCP | test_fastmcp_live、test_runtime_integrity、test_publication | 通过，覆盖同键取消、失败重试及热命中 |
| 白泽 MCP | test_fastmcp_live、test_runtime_integrity | 通过，空订阅不取连接，无关非法 JSON 不影响列表 |
| OpenAPI 和 Dify | test_core、test_managed_headers_fastmcp4 | 通过，企业上游未联调 |
| 打包 | test_pack | 通过 |
| 文档 | 核对契约增量、README、设计和 SQL | 通过 |

执行 python -m unittest discover -s tests -v，输出 Ran 118 tests，OK (skipped=2)。
默认未开启数据库开关，跳过的两项在独立进程内启用 testing.database_roundtrip 后全部补验通过。
另以基线 ORM 在空库建表，依次执行只读检查、五条并发建索引语句、复查。输出 All five indexes valid。
本次只在空表验证 SQL，生产数据量、已有约束、锁等待及历史重复需在变更前另行核对。

## 集成用例结果

以 Uvicorn 启动 create_app，临时数据库使用独立进程，运行
python tests/integration/market_acceptance.py --base-url <本机服务上下文根>。DOCS 200。

| 用例 | 输出摘要 | 结果 |
|---|---|---|
| test_market_lifecycle | test_market_lifecycle ... ok | 通过 |
| test_invalid_requests | test_invalid_requests ... ok | 通过 |
| test_baize_registration | test_baize_registration ... ok | 通过 |
| test_database_roundtrip.test_publish_bind_discover_revoke | test_publish_bind_discover_revoke ... ok | 通过 |
| test_database_roundtrip.test_named_unique_constraints | test_named_unique_constraints ... ok | 通过 |

## 排查记录

最初测试环境的 SOCKS 代理缺少 socksio，隔离环境补装后重跑。Textwise 测试原先模拟旧入口，
改为模拟 textwise_client。引擎懒加载后两个路由测试在请求阶段触发真实配置，改为注入测试引擎或依赖。
外层 Starlette 没有 dependency_overrides，改在数据库入口隔离。临时数据库不支持 Unix socket，
改用本地 TCP。新增排序测试最初误写 /api_mkt/tools 返回 404，修正为 /api_mkt/tool 后返回 422。
最终本地回归与集成全部通过。上线有条件通过，仍需企业 Nacos、AM、Dify 联调，存量库审查和 200 并发压测。
