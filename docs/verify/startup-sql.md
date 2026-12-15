# 启动 SQL 验证

2026-12-15，defbdfc，Windows 受限沙箱，Python 3.13.3、FastMCP 4.2.6、psycopg 3.3.9。
未连接 Nacos 和真实 PostgreSQL。结论为有条件通过。

首次回归缺少监控依赖，出现 32 个错误和 2 个失败，uv 下载超时。环境恢复后虚拟环境启动器加载 SSL 失败，
改用系统 Python 配合 PYTHONPATH 加载 .venv/Lib/site-packages。缓存写入被拒，设置 PYTHONPYCACHEPREFIX
为 .venv/sqlcache 后 python -m compileall -q main.py pack.py src tests 无输出。
sh build_scripts/architecture.sh 通过 9 项，Ruff 通过，Pyright 0 errors。
诊断堆栈显示健康检查在 logs/request-errors 创建临时文件时停滞，停止两次受阻进程，
改在 .venv/sqlrun 下运行，加入仓库根到 PYTHONPATH，TEMP 和 TMP 指向该工作目录。
打包测试 5 项 git init 返回 128，测试进程隔离继承的 Git 配置（GIT_CONFIG_COUNT=0）后，
python -m unittest discover -s <仓库根>/tests -v 输出 Ran 136 tests in 14.317s，OK (skipped=3)。

|功能模块|用例及结果|
|---|---|
|配置|test_config 通过|
|日志|test_logging、test_operation_log 通过|
|管理 API|test_management_contract 通过|
|数据库|test_startup_sql 两项通过，模拟事务验证顺序、重放、异常退出与阻止启动，实库见下表|
|市场 MCP|test_fastmcp_live 通过|
|白泽 MCP|test_publication 通过|
|OpenAPI 编译与 Dify 流|test_core、test_hardening 通过|
|打包|test_pack 五项重跑通过|
|文档|核对 README、AGENTS、目录说明和设计，git diff --check 通过|

|集成用例|结果和证据|
|---|---|
|test_market_lifecycle|未执行，无独立服务，接口未改|
|test_invalid_requests|未执行，同上|
|test_baize_registration|未执行，同上|
|test_migration_cursor_crosses_commit|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|
|test_named_unique_constraints|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|
|test_publish_bind_discover_revoke|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|

补验需接入一次性测试库及 Nacos，开启 database_roundtrip 后重跑并关闭，验证并发启动、连续重放及失败回滚，
启动 main.py 检查 /docs 和日志，再跑 tests/integration/market_acceptance.py。

## 六表基线复验（2026-12-15，b13c3af）

沿用上述环境、命令及两张覆盖表。新增 test_init_db，逐条比对 PostgreSQL 方言编译结果与
resouces/sql/000_init_db.sql。编译、架构、Ruff 和 Pyright 通过。全量 Ran 139 tests in 13.839s，
OK (skipped=3)，仍为表中三个数据库用例。未连接外部数据库和 Nacos。
首次下载验收工具受沙箱限制，获准后仅安装到 .venv/ddlcheck。执行 node .venv/ddlcheck/verify.cjs
（本地临时验收程序），PGlite 空库直接运行脚本后查询 information_schema.columns 和 pg_indexes，
确认 6 表、46 列、6 主键、5 唯一约束和 2 普通索引。写入一条白泽使用记录，持事务咨询锁重放，
索引定义和记录保持不变。新事务创建探针表并重放，注入除零错误后回滚，探针表不存在。
输出 replay and rollback OK。独立 PostgreSQL 服务和多实例并发仍待上述补验，有条件通过。
