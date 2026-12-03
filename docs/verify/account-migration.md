# 工号切换验证

2026-12-03，基线 d039b14，Python 3.12。执行 python -m unittest discover -s tests -v，77 项，76 项通过，1 项跳过。初次运行缺少依赖；安装项目依赖及测试代理依赖 socksio 后重跑通过。APScheduler 3.11.3。

| 模块 | 检查 |
|---|---|
| 配置、调度 | test_config、test_account_migration 验证缺少 URL 时跳过注册、远程 URL、上海时区、默认整点、单进程并发上限与调度器启停。 |
| 数据库迁移 | SQLite 五表各写入一行，模拟换号接口，验证首次更新五行、重跑零行；模拟连接验证未获锁时跳过扫描、迁移失败释放锁、解锁异常丢弃会话 |
| 日志、市场与白泽 MCP、OpenAPI、Dify、打包 | 全量 unittest，含 test_fastmcp_live |
| 管理 API、文档 | 未运行独立服务验收；文档按配置和实现核对 |

| 集成用例 | 结果 |
|---|---|
| test_market_lifecycle | 未运行，缺少企业联调环境 |
| test_invalid_requests | 未运行，同上 |
| test_baize_registration | 未运行，同上 |
| test_database_roundtrip | 跳过，未配置一次性 PostgreSQL |

临时 PostgreSQL 已初始化，但本环境禁止数据库创建 Unix socket（PermissionError），未完成真实双会话抢锁及断连恢复验证。

有条件通过。待在目标部署中验证每日触发、企业换号接口及 PostgreSQL 真实数据迁移。
