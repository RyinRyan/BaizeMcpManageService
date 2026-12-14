# 提交前架构检查验证

2026-12-13，基线 40d7ec1。隔离 Linux 工作区，Python 3.12.16、Ruff 0.17.7、Pyright 1.1.414、FastMCP 4.2.6。
本地临时 PostgreSQL 16.2，Nacos 配置使用本地替身。没有修改企业环境或外部服务。

## 模块覆盖

| 模块 | 执行及结果 |
|---|---|
| 静态架构 | python -m unittest discover -s tests/architecture -v，9 项通过 |
| Git 钩子 | 临时仓库暂存违规代码后仅修复工作区，git commit 失败，暂存区与工作区均保留 |
| 配置、日志 | test_config、test_logging、test_operation_log 通过 |
| 管理 API | test_management_contract 通过，业务 OpenAPI 与 eec6277 逐字节一致 |
| 数据库 | 默认未启用 database_roundtrip，3 项在临时库单独执行通过 |
| 市场及白泽 MCP | test_fastmcp_live、test_runtime_integrity 通过 |
| OpenAPI 编译与 Dify | test_publication、test_core、test_managed_headers_fastmcp4 通过 |
| 打包、文档 | test_pack 通过；README 和 AGENTS.md 已核对初始化、检查命令与适用范围 |

原代码存在超长行和公开函数返回标注缺失，已换行并补充标注。暂存区检查通过。
负例同时触发反向依赖、条件过多、函数内导入、缺失返回标注、绕开客户端工厂及导入时读取配置。
修复暂存内容后通过。此检查限于已启用本地钩子的提交，不提供远端分支保护。

## 集成用例结果

独立启动临时库与 Uvicorn，运行 test_database_roundtrip 和 tests/integration/market_acceptance.py。
输出 Ran 3 tests，OK；Ran 3 tests，OK；DOCS 200。

| 用例 | 输出摘要 | 结果 |
|---|---|---|
| test_market_lifecycle | test_market_lifecycle ... ok | 通过 |
| test_invalid_requests | test_invalid_requests ... ok | 通过 |
| test_baize_registration | test_baize_registration ... ok | 通过 |
| test_named_unique_constraints | test_named_unique_constraints ... ok | 通过 |
| test_publish_bind_discover_revoke | test_publish_bind_discover_revoke ... ok | 通过 |
| test_migration_cursor_crosses_commit | test_migration_cursor_crosses_commit ... ok | 通过 |
