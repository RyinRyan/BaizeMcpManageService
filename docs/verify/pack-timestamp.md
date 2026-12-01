# 验证记录：打包文件时间戳命名

日期：2026-12-01（Asia/Shanghai）；基线：b43368a。变更：pack.py、tests/test_pack.py、README.md、AGENTS.md、docs/design/pack-script.md。

环境：Windows，Python 3.13.3，项目 .venv（FastMCP 和 httpx2 已安装）；受限沙箱及沙箱外重跑。未连接一次性 PostgreSQL 或 Nacos。

- `python -m compileall -q main.py pack.py src tests`：通过，无输出。
- 清除进程继承的 `GIT_CONFIG*` 后，在沙箱外执行 `.venv\Scripts\python.exe -m unittest discover -s tests -v`：`Ran 54 tests in 9.737s`、`OK (skipped=1)`；5 项打包测试通过。
- 首次全局 Python 运行失败：缺少 httpx2，临时 Git 仓库初始化失败；沙箱内 .venv 重跑因 Windows 用户目录注册表不可用及 Git 子进程启动失败而失败。使用项目 .venv 并在沙箱外清除进程 Git 配置后重跑通过，未修改断言来掩盖错误。
- 服务启动和 `/docs` 冒烟未执行：未连接数据库和 Nacos；需在具备服务依赖环境补验。

## 功能模块覆盖

| 模块 | 命令或用例 | 结果和补验 |
|---|---|---|
| 配置 | test_config | 通过 |
| 日志 | test_logging | 通过；启动日志待服务环境补验 |
| 管理 API | test_management_contract | 通过；服务集成待补验 |
| 数据库 | test_database_roundtrip | 跳过；需要一次性 PostgreSQL |
| 市场 MCP | test_fastmcp_live、test_publication | 通过；真实数据库验收待补验 |
| 白泽 MCP | test_core、test_publication | 通过；真实服务验收待补验 |
| OpenAPI 编译与 Dify 流 | test_core、test_fastmcp_live | 通过；真实 Dify 待补验 |
| 打包 | test_pack 五项 | 通过，覆盖默认命名与指定版本 |
| 文档 | 人工检查 README 和设计 | 已更新 |

## 集成用例结果

| 用例 | 状态 | 输出或原因与补验 |
|---|---|---|
| test_market_lifecycle | 未执行 | 无运行中的数据库服务；在测试环境运行 market_acceptance.py |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_publish_bind_discover_revoke | 跳过 | `requires testing.database_roundtrip: true in config.yaml and a reachable disposable database`；准备一次性测试库补验 |

结论：有条件通过；服务冒烟和数据库集成待具备环境后补验。
