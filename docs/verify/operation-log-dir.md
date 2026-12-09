# 验证记录：操作日志目录单独配置

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-09（Asia/Shanghai） |
| 关联设计 | [../design/operation-log.md](../design/operation-log.md) 与 [../design/log-file-storage.md](../design/log-file-storage.md) 的变更记录（本次是对既有设计的补充，没有单独的设计文档） |
| 变更范围 | 基线 fb714f5；`src/config/settings.py`、`src/utils/common_logger.py`、`main.py`、`config.yaml`、`tests/test_config.py`、`tests/test_logging.py`、`README.md`、`AGENTS.md`、`docs/design/operation-log.md`、`docs/design/log-file-storage.md`、`docs/design/ads-audit.md` |
| 结论 | 有条件通过：本机 110 项中 108 项通过、1 项跳过、1 项失败；失败项是 `main` 上已有的 `test_author_directory_reaches_management_routes_after_startup`，与本次改动无关。真实服务冒烟与平台采集待企业环境补验 |

## 1. 验证范围

| 编号 | 要证明的点 |
|---|---|
| V1 | 改动涉及的每个 Python 文件语法正确，行宽不超过 120 个字符 |
| V2 | 单元测试通过：`server.operation_log_dir` 未配置时与 `server.log_dir` 相同，配置后取各自的值，非法值被拒绝；`setup_logging` 把 `operation.log` 写到单独的目录 |
| V3 | README 配置表、AGENTS.md 与设计文档的变更记录同步 |

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3 |
| 关键依赖版本 | fastapi 0.165.0、starlette 1.10.0、fastmcp 4.2.6、uvicorn 0.55.0、loguru 0.8.0 |
| 数据库 / Nacos | 不可用，未启动真实服务 |
| 执行限制 | 改动在基于 `origin/main`（fb714f5）的临时工作目录中完成并验证，命令在沙箱外的完全访问模式下执行。本机策略拒绝写入 `*.pyc`，`compileall` 改用内存编译的等价检查 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 语法与行宽 | 对 `main.py`、`pack.py`、`src/**/*.py`、`tests/**/*.py` 逐个执行 `compile(source, filename, "exec")`；检查改动的 5 个 Python 文件中是否有超过 120 个字符的行 | 无异常，无超长行 |
| V2-a | 完整单元测试 | `python -m unittest discover -s tests -v` | 除基线已有的失败项外全部通过 |
| V2-b | 配置与日志用例 | `python -m unittest tests.test_config tests.test_logging tests.test_operation_log -v` | 53 项通过 |
| V3 | 文档 | 人工核对 README 配置表与「日志」小节、AGENTS.md 日志规范第 7 条与 ADS 操作日志第 4 条、三份设计文档 | 与实现一致 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | 74 个文件内存编译无异常；改动的 Python 文件没有超过 120 个字符的行 |
| V2-a | 通过（基线失败项除外） | `Ran 110 tests in 16.188s`，`FAILED (failures=1, skipped=1)`。失败项为 `test_author_directory_reaches_management_routes_after_startup`，在不含本次改动的 `origin/main` 上同样失败（见 [ads-audit.md](ads-audit.md) 的记录）；跳过项为 `test_database_roundtrip` |
| V2-b | 通过 | 53 项通过：`tests/test_config.py` 22 项（含新增的 `test_operation_log_dir`），`tests/test_logging.py` 24 项（含新增的 `test_operation_log_can_use_its_own_directory`），`tests/test_operation_log.py` 7 项 |
| V3 | 通过 | README 新增 `server.operation_log_dir` 配置行并更新日志小节与源码入口；AGENTS.md 两处目录说明同步；设计文档变更记录各加一行 |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | `tests/test_config.py`（22 项，含 `test_operation_log_dir`）；`config.yaml` 新增 `server.operation_log_dir` 的说明 | 通过 | — |
| 日志 | `tests/test_logging.py`（24 项）；`tests/test_operation_log.py`（7 项） | 通过 | 真实服务按两个不同目录启动的冒烟需连接 Nacos 与数据库，待企业环境执行 |
| 管理 API | `tests/test_management_contract.py`（6 项）、`tests/test_tool_names.py`（7 项） | 5 + 7 项通过，1 项为基线已有失败 | 基线失败项依赖尚未提交的用户目录改动，不属于本次改动 |
| 数据库 | `tests/test_database_roundtrip.py` | 跳过 | 需一次性 PostgreSQL，待企业环境补验 |
| 市场 MCP | `tests/test_core.py`（10 项）、`tests/test_fastmcp_live.py`（6 项）、`tests/test_managed_headers_fastmcp4.py`（5 项）、`tests/test_textwise_tls.py`（1 项） | 通过 | — |
| 白泽 MCP | `tests/test_publication.py`（5 项）、`tests/test_tool_names.py`、`tests/test_fastmcp_live.py` 的白泽用例 | 通过 | — |
| OpenAPI 编译与 Dify 流 | `tests/test_core.py`、`tests/test_publication.py` | 通过 | — |
| 打包 | `tests/test_pack.py`（5 项） | 通过 | — |
| 文档 | README、AGENTS.md、三份设计文档人工核对 | 通过 | — |

## 6. 集成用例结果

本次改动只调整日志文件的目录配置，不涉及管理 API 与 MCP 的调用路径；本机没有数据库与 Nacos，集成验收脚本未执行。

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 无可用数据库与服务，待企业环境执行 `python tests/integration/market_acceptance.py` |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip（`test_publish_bind_discover_revoke`） | 跳过 | `test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | 新增的 `test_operation_log_dir` 断言失败：`'C:\\var\\log\\service' != '\\var\\log\\service'` | 用例把 `/var/log/service` 当作绝对路径，而 Windows 上不带盘符的路径不是绝对路径，配置加载按相对路径处理 | 用例改用临时目录下解析出的绝对路径，与既有的 `test_log_dir` 一致 | 53 项通过 |
| 2 | 完整单元测试有 1 项失败：`test_author_directory_reaches_management_routes_after_startup` | `main` 上已有的失败：该用例依赖尚未提交的用户目录改动，与本次改动无关 | 未改动 | 保持失败，待用户目录改动提交后恢复 |
| 3 | `python -m compileall` 报 `PermissionError` | 本机策略拒绝写入 `*.pyc`，与代码无关 | 改用内存编译的等价检查（第 3 节 V1） | 74 个文件编译无异常 |

## 8. 证据

V2-a 的汇总：

    Ran 110 tests in 16.188s

    FAILED (failures=1, skipped=1)

各模块用例数：test_account_migration 8、test_code_style 3、test_config 22、test_core 10、test_database_roundtrip 1（跳过）、test_fastmcp_live 6、test_logging 24、test_managed_headers_fastmcp4 5、test_management_contract 6、test_operation_log 7、test_pack 5、test_publication 5、test_textwise_tls 1、test_tool_names 7。

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| 真实服务按两个目录启动 | 本机无法连接 Nacos 与数据库 | 在部署环境分别配置 `server.log_dir` 与 `server.operation_log_dir`，确认两个文件各自出现在配置的目录中 |
| 日志观测平台采集 | 平台解析规则与采集目录由部署环境配置 | 把 `operation.log` 的采集目录告知平台方并确认能采集 |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-09 | 首次记录 | 基线 fb714f5，随本次改动提交 |
