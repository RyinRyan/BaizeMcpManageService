# HTTP 请求日志与失败记录验证

验证日期 2026-12-02（Asia/Shanghai），基线 `b13d25f`。环境为 Python 3.12.16、FastAPI 0.141.1、Starlette 1.6.0、FastMCP 4.2.6、Loguru 0.8.0。没有可用的企业 Nacos 或一次性 PostgreSQL。

| 命令 | 结果 |
|---|---|
| `python -m compileall -q main.py pack.py src tests` | 通过，无输出 |
| `python -m unittest discover -s tests -v` | 首次执行有两项现有测试出错。环境 SOCKS 代理导致 httpx2 初始化抛出 `ImportError: Using SOCKS proxy, but the 'socksio' package is not installed` |
| `env -u ALL_PROXY -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u http_proxy -u https_proxy python -m unittest discover -s tests -v` | 去除测试进程的代理变量后重跑，`Ran 57 tests`，`OK (skipped=1)` |
| `git diff --check` | 通过 |

| 功能模块 | 验证 |
|---|---|
| 配置 | `test_config` 通过 |
| 日志 | `test_logging` 通过。新增测试验证 JSON 参数、重复查询参数、凭据脱敏、请求体透传、404/409/500 独立文件、超限采集标记 |
| 管理 API | `test_management_contract` 通过。受环境限制的集成用例见下表 |
| 数据库 | 一次性 PostgreSQL 不可用，数据库往返跳过 |
| 市场 MCP | `test_fastmcp_live`、`test_publication` 通过 |
| 白泽 MCP | `test_fastmcp_live` 中双 MCP 入口初始化测试通过 |
| OpenAPI 编译与 Dify 流 | `test_core`、`test_fastmcp_live`、`test_managed_headers_fastmcp4` 通过 |
| 打包 | `test_pack` 通过 |
| 文档 | 核对 README 的日志配置、输出目录和失败判定与代码一致 |

| 集成用例 | 结果 |
|---|---|
| `test_market_lifecycle` | 未执行，缺少接入测试库的可用服务，待企业环境补验 |
| `test_invalid_requests` | 未执行，缺少接入测试库的可用服务，待企业环境补验 |
| `test_baize_registration` | 未执行，缺少接入测试库的可用服务，待企业环境补验 |
| `test_publish_bind_discover_revoke` | 跳过，输出 `requires testing.database_roundtrip: true in config.yaml and a reachable disposable database`，待一次性 PostgreSQL 补验 |

结论为有条件通过。自动化验证覆盖请求诊断和 FastMCP HTTP 链路，接入实际 Nacos 和 PostgreSQL 的主服务冒烟与集成验收待补。

## 请求头白名单补充验证

基线 `3d3f40c`。新增断言覆盖 DEBUG 日志中的 `x-user-id`、`x-app-id`、凭据头排除，以及失败 JSON 的相同白名单和请求头缺省场景。首次运行缺少 Loguru 和 httpx2，按 requirements.txt 安装依赖后重跑全套测试，结果为 `Ran 57 tests`、`OK (skipped=1)`。编译与差异检查通过，数据库往返和企业环境集成的限制见上表。
