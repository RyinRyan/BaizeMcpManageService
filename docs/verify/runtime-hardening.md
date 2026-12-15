# BaizeMCP 内聚重构验证

## 2026-12-15 移除采集（d277377）

受限 Windows 工作区，本机授权执行，Python 3.13、FastMCP 4.2.6。通过 sys.modules 屏蔽
opentelemetry.sdk、opentelemetry.semconv、prometheus_client 后导入 main 并执行 unittest discover -s tests -v。
结果为 Ran 139 tests，OK (skipped=3)。pip check、ruff check、ruff format --check 和
python -m compileall -q main.py pack.py src tests 通过。初次检查发现超长行、导入空行，已修复。
默认缓存目录拒绝写入，打包测试临时 git init 退出 128。改用独立可写临时及缓存目录，
隔离环境注入的 Git 配置后重跑成功。未卸载本机包。

|模块|验证结果|
|---|---|
|配置、日志|test_config、test_logging、test_operation_log 通过|
|管理 API|test_management_contract、test_hardening 通过，健康探针正常，指标请求 404，无追踪头|
|数据库|test_startup_sql 通过，实际往返见下表|
|市场 MCP、白泽 MCP|test_fastmcp_live、test_publication 通过|
|OpenAPI 编译与 Dify 流|test_core 通过|
|打包|test_pack 五项通过|
|文档|核对 README、设计和依赖清单|

|集成用例|结果及证据|
|---|---|
|test_market_lifecycle|未执行，无独立验收服务|
|test_invalid_requests|未执行，同上|
|test_baize_registration|未执行，同上|
|test_migration_cursor_crosses_commit|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|
|test_named_unique_constraints|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|
|test_publish_bind_discover_revoke|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|

有条件通过。未连接企业源、Nacos 或真实数据库。具备一次性 PostgreSQL 与测试配置后启用往返测试，
启动 main.py 验证 /docs、日志并执行 tests/integration/market_acceptance.py。

## 历史验证（含已移除的监控）

2026-12-13（北京时间），第二阶段基线 ab8d0ed，原始基线 eec6277。
隔离 Linux x86_64 环境，Python 3.12.16、FastMCP 4.2.6、FastAPI 0.141.1、SQLAlchemy 2.0.59、
HTTPX 0.28.1、HTTPX2 2.18.1、PostgreSQL 16.2。只运行本服务，Nacos 配置响应、AM 和 Dify 使用本地替身。
未访问或变更其他服务、生产配置、生产数据库。企业包源、真实 SSO、企业网络与正式环境 main.py 启动未验证。

## 功能模块覆盖

| 模块 | 执行方式 | 验证结果 |
|---|---|---|
| 依赖、静态检查 | sh build_scripts/verify.sh，pip install --dry-run --no-index -r requirements.lock | pip check、compileall、Ruff、Pyright 全通过，锁文件基于当前已安装环境 |
| 配置及证书 | test_config、test_textwise_tls、比较 outbound.py 语法树 | 原配置源不变，TLS 与原始基线一致 |
| 日志及审计 | test_logging、test_operation_log、test_health_trace_and_metrics | 通过，覆盖请求 ID、脱敏、错误诊断和独立审计 |
| 管理 API | test_management_contract、test_tool_names、比较业务 OpenAPI | 完整排序 JSON 相同，SHA-256 为 457cd0e5453f7407ea913bb548375193f8d9ff63303f00b41c4ef4ba00fbfb53 |
| 数据库与定时任务 | test_account_migration、test_database_roundtrip | 会话锁、回滚及 1002 个工号跨事务读取通过 |
| 市场 MCP | test_fastmcp_live、test_runtime_integrity、test_hardening | 实际编译和调用、撤销、热缓存、过载及隔离通过 |
| 白泽 MCP | test_fastmcp_live、test_hardening | 空订阅、实时凭据、两用户并发、取消订阅拒绝通过 |
| OpenAPI 与 Dify | test_publication、test_core、test_managed_headers_fastmcp4 | 递归引用、受管头、流异常及终态通过 |
| 统计与探针 | test_hardening | 按批写入、排空、故障计数、就绪降级、存活与追踪通过 |
| 打包及文档 | test_pack、test_code_style、test_dependency_direction；逐项核对 README 和契约 | 通过 |

执行 python -m unittest discover -s tests -v，输出 Ran 129 tests，OK (skipped=3)。
默认跳过 3 个需要独立库的用例，在临时 PostgreSQL 中打开 testing.database_roundtrip 并单独执行后均通过。
新版本未增加其他服务的必填参数、接口或配置。无身份的注销请求维持原边界，不能据此证明调用者拥有相应资源。

## 集成用例结果

启动 Uvicorn、临时 PostgreSQL 和本机上游，执行 tests/test_database_roundtrip.py 及
python tests/integration/market_acceptance.py --base-url <本机服务上下文根>，两组均为 Ran 3 tests，OK，DOCS 200。

| 用例 | 输出摘要 | 结果 |
|---|---|---|
| test_market_lifecycle | test_market_lifecycle ... ok | 通过 |
| test_invalid_requests | test_invalid_requests ... ok | 通过 |
| test_baize_registration | test_baize_registration ... ok | 通过，含无用户头注销和 AM 重名标记 |
| test_migration_cursor_crosses_commit | test_migration_cursor_crosses_commit ... ok | 通过 |
| test_named_unique_constraints | test_named_unique_constraints ... ok | 通过 |
| test_publish_bind_discover_revoke | test_publish_bind_discover_revoke ... ok | 通过 |

## 容量结果

执行 `PYTHONPATH=.:tests python tests/performance/local_capacity.py --pg-bin <PostgreSQL二进制目录> --rounds 4`。
测试脚本仅创建本机临时库，在隔离测试机用普通账号执行。单 Uvicorn 进程、默认连接池，负载生成器和数据库同机。
1001 个市场工具，端点绑定 1 个。先用 2 个请求预热，各档按 4 轮同时发起请求，半数管理工具分页、半数市场 tools/list。
计时包含排队、HTTP 和响应校验，不包含真实 Dify 推理、企业网络或大文档。并发数指客户端同步发起量。

| 并发 | 请求 | 失败 | 成功请求/秒 | 管理 P95 ms | MCP P95 ms |
|---:|---:|---:|---:|---:|---:|
| 200 | 800 | 0 | 115.6 | 1583.8 | 1786.8 |
| 500 | 2000 | 0 | 110.7 | 4180.9 | 4329.2 |
| 1000 | 4000 | 0 | 99.4 | 9155.7 | 9034.1 |

停机后读取数据库确认 Usage records persisted: 3401（含预热），db_pool_timeout_total、db_pool_checked_out、
usage_queue_depth 和 drops 均为 0。最终累计平均连接获取耗时 36.31 ms，游标执行耗时 55.44 ms，均含本机调度影响。
吞吐随并发增长未上升，排队显著。8 连接对照试验在 200 并发下约 113 请求/秒，不能据此把瓶颈归因于连接池大小。
保持已有数据库预算，未引入第二套常驻异步连接池。管理 P95 未达到 300 ms 目标，MCP 端到端延迟也不能证明
本地处理达到 100 ms。尚需独立负载机、真实数据规模、长稳与上游联调验证。结论为功能通过、生产容量验收未通过。

## 失败与修正

- 最初 1000 并发两轮 2000 次请求中出现 2 次 Server disconnected。连接保活从 5 秒调整至 30 秒后，
  3 轮和 4 轮复测均未再现。尚无证据将断连全部归因于保活。
- 初版无用户头注销测试在同一注册上连续期望两次 200，第二次实际 404。补充重新注册，保留重复删除 404 断言，重跑通过。
- 首轮静态检查发现 ORM、可空类型及返回值标注问题，修正后 Pyright 为 0 errors, 0 warnings。
  标注调整曾改变 OpenAPI 可空参数和删除响应声明，恢复基线契约后逐字节比对通过。
