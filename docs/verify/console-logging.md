# 控制台日志验证（2026-12-15，defbdfc）

Windows，Python 3.13，FastMCP 4.2.6，项目 .venv。因沙箱 SSL 和缓存权限限制，在沙箱外运行。未连接现场 Nacos 和 PostgreSQL。设计见 [控制台日志](../design/console-logging.md)。

运行 python -m ruff check src tests main.py pack.py、python -m ruff format --check src main.py pack.py tests/architecture、python -m pyright、python -m pip check、python -m compileall -q main.py pack.py src tests 和 python -m unittest discover -s tests -v。首次 Ruff 要求调整 TextIO 导入顺序，已修正。打包测试临时库 git init 返回 128，测试进程隔离继承的 Git 配置（GIT_CONFIG_COUNT=0）后通过初始化，曾遇到 WinError 32 临时目录占用，TEMP、TMP、TMPDIR 改用 .venv 后全部重跑。静态检查、依赖、编译通过，Ran 138 tests，OK (skipped=3)。

|功能模块|验证结果|
|---|---|
|配置|test_config 通过|
|日志|test_logging、test_operation_log 通过。模拟 IDE 双写，业务与 Uvicorn 日志各一次，实际管道与文件重定向选择正确|
|管理 API|test_management_contract 通过|
|数据库|一次性库未启用，见下表|
|市场 MCP、白泽 MCP|test_fastmcp_live 通过|
|OpenAPI 编译与 Dify 流|test_core、test_publication 通过|
|打包|test_pack 重跑通过|
|文档|README 与设计核对，git diff --check 通过|

|集成用例|结果及证据|
|---|---|
|test_market_lifecycle|未执行，无输出，日志输出目标变更未涉及业务路径|
|test_invalid_requests|未执行，同上|
|test_baize_registration|未执行，同上|
|test_migration_cursor_crosses_commit|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|
|test_named_unique_constraints|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|
|test_publish_bind_discover_revoke|skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'|

有条件通过。具备测试配置后用一次性库开启 database_roundtrip 补跑并关闭，在现场控制台启动验证 /docs 和日志，再运行 market_acceptance.py。
