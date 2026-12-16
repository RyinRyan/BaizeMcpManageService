# 端点兼容验证 · 2026-12-16

Python 3.12，FastMCP 4.2.6，SQLAlchemy 2.0.59，psycopg 3.3.10，临时 PostgreSQL 16.2。受限环境不支持 Unix socket，改用回环 TCP。测试注入本地配置替代 Nacos，未连接现场库。首次 Ruff 报测试行过长，格式化后通过。

| 模块 | 命令及结果 |
|---|---|
| 配置、日志、管理 API、市场与白泽 MCP、OpenAPI 与 Dify、打包 | sh .githooks/pre-commit，架构 9 项通过，Ruff、Pyright、pip check、编译通过。Ran 142 tests，OK (skipped=3)，下表单跑补齐。 |
| 数据库 | 临时创建三套 schema，模拟原基线缺列、空库和旧库非空列及约束别名。各重放 run_startup_sql 两次，ServerService 创建、重复返回 400、回滚后修改均通过。省略字段复现 driver=NotNullViolation sqlstate=23502 column=normalized_endpoint。schema-drift.sql 在前两套返回 0 项，模拟旧库返回 7 项。 |
| 文档 | 核对基线、增量及六表查询，git diff --check。 |

| 集成用例 | 实际输出及结果 |
|---|---|
| tests/test_database_roundtrip.py | unittest 加载临时配置并开启 database_roundtrip，游标、唯一约束、发布绑定发现撤销三项 Ran 3 tests，OK |
| tests/integration/market_acceptance.py test_market_lifecycle | test_market_lifecycle ... ok |
| test_invalid_requests | test_invalid_requests ... ok |
| test_baize_registration | test_baize_registration ... ok，Ran 3 tests，OK |

有条件通过。上线前以真实 Nacos 和预发库核对脚本权限、六表差异、启动日志及创建和更新接口，确认日志采集端可检索请求 ID。现场原异常仅有 IntegrityError，不能据此排除其他同时存在的约束冲突。
