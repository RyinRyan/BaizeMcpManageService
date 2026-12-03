# 出站 HTTPS 验证

基线 d32b28a。Linux、Python 3.12、FastMCP 4.2.6。未连接企业内网、Nacos 或 PostgreSQL。compileall 通过。全量 unittest 首轮 4 项报错，当前环境的 SOCKS 代理需要可选 socksio 包。在测试虚拟环境补装后重跑，输出 Ran 84 tests 和 OK (skipped=1)。

|模块|验证|
|---|---|
|配置、日志、管理 API、打包|unittest discover 全量执行|
|市场、白泽、OpenAPI、Dify|test_core、test_fastmcp_live、test_managed_headers_fastmcp4 全部通过|
|数据库|roundtrip 跳过，需一次性 PostgreSQL|
|文档|核对 README 出站配置说明|

|集成用例|结果|
|---|---|
|test_market_lifecycle|未执行，需要已部署服务与数据库|
|test_invalid_requests|未执行，需要已部署服务|
|test_baize_registration|未执行，需要已部署服务与数据库|
|test_database_roundtrip|skipped，未启用测试库|

有条件通过。企业 Windows 环境需补验 Textwise 查询、工号切换和内网工具调用，以及依赖代理的外部工具。

统一客户端入口改动基于 5ffd570。重新执行 compileall 与全量 unittest，84 项中 83 项通过，1 项数据库测试跳过。
