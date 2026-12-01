# 托管 Header 验证记录

日期：2026-12-01；基线：c53ebb5。环境：Windows，Python 3.13，隔离环境 FastMCP 4.2.6、httpx2 2.17.0。未连接真实 PostgreSQL、Nacos 和企业上游。

执行 `python -m compileall -q main.py pack.py src tests` 通过。对远端已跟踪的测试及本功能测试运行 `.venv-fastmcp4\Scripts\python -m pytest --noconftest -q <已跟踪测试文件> tests/test_managed_headers_fastmcp4.py`：53 passed、1 skipped、20 subtests passed。已移除测试进程继承的 Git 命令行配置，避免临时仓库初始化失败。使用 `--noconftest` 排除误关联目录遗留的未跟踪 FastMCP 3 测试配置，未纳入该实现的测试。

首次 `unittest discover` 失败：误关联目录遗留测试依赖不同项目和 pytest；以 Git 跟踪文件明确测试范围后重跑通过。此前打包测试的 `GIT_CONFIG_VALUE_0` 错误来自继承的 Git 命令行配置，清理测试进程的相应环境变量后通过。FastMCP 集成测试通过真实 MCP HTTP 服务与客户端、模拟上游验证发现、注入和拒绝覆盖；`test_database_roundtrip` 因未配置一次性 PostgreSQL 跳过。

| 模块 | 结果与证据 / 补验 |
|---|---|
| 配置 | test_config：模拟 Nacos 解析、无效授权列表拒绝，通过 |
| 日志 | test_logging 通过；真实 Nacos 联调时检查凭据不出现在日志 |
| 管理 API | test_management_contract 通过；未运行现场服务验收 |
| 数据库 | 数据库往返跳过；需要一次性 PostgreSQL 补验 |
| 市场 MCP | test_fastmcp_live 含真实 HTTP 入口的托管 Header 测试，通过 |
| 白泽 MCP | test_fastmcp_live 现有订阅发现测试通过 |
| OpenAPI 编译与 Dify 流 | test_managed_headers_fastmcp4、test_core 通过 |
| 打包 | test_pack 通过 |
| 文档 | README 与设计文档已更新 |

| 集成用例 | 结果 |
|---|---|
| test_market_lifecycle | 未执行：没有运行中的服务和测试数据库 |
| test_invalid_requests | 未执行：没有运行中的服务和测试数据库 |
| test_baize_registration | 未执行：没有运行中的服务和测试数据库 |
| test_publish_bind_discover_revoke | 跳过：需要一次性 PostgreSQL 和显式开启测试 |
| test_managed_header_through_market_endpoint | 通过：真实 MCP HTTP，数据库和上游使用测试替身 |

结论：有条件通过；部署前须补验真实 Nacos、PostgreSQL、TLS 信任链和目标接口。Nacos 凭据按需求暂为明文，限制访问并后续整改。
