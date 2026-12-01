# 验证记录：托管请求头通配符

日期：2026-12-01（Asia/Shanghai）；基线：b43368a；结论：有条件通过。

环境：Windows，Python 3.13.3，项目依赖 fastmcp 4.2.6、httpx2 2.17.0。测试使用沙箱外系统 Python 和项目虚拟环境的 site-packages；未连接一次性 PostgreSQL 和 Nacos。

`python -m compileall -q main.py pack.py src tests` 通过。托管请求头测试 `python -m unittest discover -s tests -p test_managed_headers_fastmcp4.py -v` 使用项目依赖执行，4 项通过，覆盖作者与目标的 `*`、精确授权、拒绝未授权、空作者与部分模式。完整测试使用项目依赖、设置 `GIT_CONFIG_COUNT=0` 后执行 `python -m unittest discover -s tests -v`，结果 `Ran 54 tests`、`OK (skipped=1)`；数据库往返测试因没有启用一次性数据库而跳过。完整套件中的 FastMCP live 用例实际执行。

首次使用系统 Python 执行时缺少 httpx2（FastMCP 3.2.4），托管请求头测试无法导入，且打包测试初始化失败；切换到项目的 FastMCP 4.2.6 和 httpx2 后，托管请求头测试通过，打包测试仍失败。诊断发现 Git 子进程报告 `missing config value GIT_CONFIG_VALUE_0`；重跑时将测试进程 `GIT_CONFIG_COUNT` 设为 0 后全部打包测试通过。

## 功能模块覆盖

| 模块 | 验证 | 结果及补验 |
|---|---|---|
| 配置 | 完整 unittest 的 test_config | 通过 |
| 日志 | 完整 unittest 的 test_logging | 通过；启动日志待可用数据库与 Nacos 环境检查 |
| 管理 API | test_management_contract | 通过 |
| 数据库 | test_database_roundtrip | 跳过；一次性数据库就绪后执行 |
| 市场 MCP | test_fastmcp_live、test_managed_headers_fastmcp4 | 通过；真实服务集成待补验 |
| 白泽 MCP | test_publication、test_fastmcp_live | 通过；真实服务集成待补验 |
| OpenAPI 编译与 Dify 流 | test_core、test_managed_headers_fastmcp4 | 通过；真实 Dify 待联调 |
| 打包 | test_pack | 通过；重跑时清除继承的 Git 临时配置 |
| 文档 | 人工核对 README 与设计 | 通过 |

## 集成用例结果

| 用例 | 结果 | 输出或原因 |
|---|---|---|
| test_market_lifecycle | 未执行 | 运行中服务及测试数据库不可用；环境就绪后补验 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_publish_bind_discover_revoke | 跳过 | `requires testing.database_roundtrip: true in config.yaml and a reachable disposable database`；准备一次性数据库后补验 |
