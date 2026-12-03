# MCP 市场作者缓存验证

2026-12-03，基线 122be9d。compileall 通过。unittest discover -s tests -v 共 79 项，78 项通过，一项跳过。覆盖配置、日志、管理契约、市场与白泽 MCP、OpenAPI、Dify 流及打包。新增测试覆盖去重、失败重试、空工号、命中、24 小时过期与容量淘汰。

本地启动服务，以临时 SQLite 和模拟 Textwise 执行 market_acceptance.py。工具、服务创建、列表、详情、更新共用同一作者时，模拟人员服务总计收到一次查询。

| 用例 | 结果 |
|---|---|
| test_market_lifecycle | ok |
| test_invalid_requests | ok |
| test_baize_registration | ok |
| test_publish_bind_discover_revoke | skipped，缺少一次性 PostgreSQL |

企业 Textwise 地址、鉴权及实际响应仍需在目标环境联调。
