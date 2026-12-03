# 验证记录：配置来源固定拆分

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-03（Asia/Shanghai） |
| 关联设计 | [../design/config-sources.md](../design/config-sources.md) |
| 变更范围 | 基线 6f668ab 之后的未提交改动：`src/config/settings.py`、`config.yaml`、`tests/test_config.py`、`tests/test_fastmcp_live.py`、`AGENTS.md`、README、`docs/design/config-sources.md`、`docs/design/account-migration.md`、`docs/design/database-pool.md`、`docs/design/service-architecture.md`、两份索引 |
| 结论 | 有条件通过：本机 82 项，81 项通过、1 项跳过；连接真实 Nacos 的启动待部署环境补验 |

## 1. 验证范围

1. `config.yaml` 只提供 `server`、`testing`、`nacos` 三段；`database`、`mcp`、`textwise`、`account_migration` 只来自 Nacos。
2. `nacos.enabled` 已删除。本地文件中出现 Nacos 管理的段落时被忽略，不参与取值。
3. Nacos 文档缺少必需段落时启动报错，不回退本地文件；缺少 `nacos` 段时报错。
4. `textwise` 不再有本地优先，`account_migration.url` 与 `cron` 同取自 Nacos。
5. 仓库中的 `config.yaml` 不含 Nacos 管理的段落与 `enabled` 键。

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3（`.venv`） |
| 关键依赖版本 | APScheduler 3.11.3、PyYAML 6.0.4、fastmcp 4.2.6、httpx2 2.17.0 |
| 数据库 / Nacos | 不可用：Nacos 请求在测试中以 Mock 替代，无一次性 PostgreSQL |
| 执行限制 | 无沙箱。`python.exe` 写入 `__pycache__` 被 Windows 拒绝（原因未明），`compileall` 改用内存编译 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 语法 | `python -m compileall -q main.py pack.py src tests`；无法写缓存时等价为 `compile()` 逐文件内存编译 | 无输出，或 0 个语法错误 |
| V2 | 单元测试 | `python -m unittest discover -s tests -v` | `OK` |
| V3 | 来源拆分 | `test_config.ConfigTests.test_sources_are_split_by_section`、`test_nacos_is_always_consulted`、`test_bad_remote_document_does_not_fall_back`、`test_repository_config_keeps_secrets_in_nacos` | 通过 |
| V4 | 真实应用启动 | `test_fastmcp_live.LiveHttpTests.test_mcp_apps_initialize_while_a_proxy_intercepts_loopback`（以 Mock 的 Nacos 文档启动 `create_app()`） | 通过 |
| V5 | 文档 | README 两张配置表、三份设计文档、AGENTS.md 与实现逐项核对；`git grep` 不再出现 `nacos.enabled`、`关闭 Nacos`、`本地非空` | 一致 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | `compileall` 因 `__pycache__` 写入被拒而失败（环境问题）；内存编译 69 个文件，0 个语法错误 |
| V2 | 通过 | `Ran 82 tests in 7.047s`，`OK (skipped=1)` |
| V3 | 通过 | 本地段落被忽略；缺少 `nacos` 段或 `nacos` 段不是映射时抛 `ValueError`；Nacos 未下发 `database` 时报 `Missing configuration section database`，本地同名段不能替代；仓库 `config.yaml` 不含 `database`、`mcp`、`textwise`、`account_migration`、`enabled` |
| V4 | 通过 | 首次运行失败，修正测试的配置模拟后通过，见第 7 节 |
| V5 | 通过 | 仓库中已无对开关、本地模式或本地优先的引用 |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | V1；`test_config` 19 项 | 通过 | 连接真实 Nacos 读取文档未执行：地址不可达。部署后启动服务核对 |
| 日志 | `test_logging` 14 项 | 通过 | — |
| 管理 API | `test_management_contract` 3 项 | 通过 | 服务冒烟未执行：无法连接数据库与 Nacos。部署后访问 `/docs` |
| 数据库 | `test_database_roundtrip` | 跳过 | 未配置一次性 PostgreSQL。开启 `testing.database_roundtrip: true` 后补验 |
| 市场 MCP | `test_core` 9 项、`test_fastmcp_live` 6 项（实际执行，含真实应用启动） | 通过 | 真实上游联调未执行：无企业环境 |
| 白泽 MCP | `test_core`、`test_fastmcp_live` | 通过 | 真实 Dify 联调未执行：无企业环境 |
| OpenAPI 编译与 Dify 流 | `test_core`、`test_publication` 5 项 | 通过 | — |
| 打包 | `test_pack` 5 项 | 通过 | — |
| 文档 | V5 | 通过 | — |

## 6. 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 本次改动不涉及集成路径，且无企业联调环境 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip | 跳过 | `test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | `test_mcp_apps_initialize_while_a_proxy_intercepts_loopback` 报 `Application startup failed` | 该用例用本地模式的 `LOCAL_SETTINGS`（含 `database`、`mcp` 段）绕过 Nacos；固定拆分后本地模式不存在，`settings()` 转而访问真实 Nacos 并失败 | 把用例的配置拆成引导配置与 Nacos 文档两部分，并 Mock `fetch_config`；`load_settings` 的 `fetch` 改为调用时解析，使 Mock 生效 | 全量 `OK (skipped=1)` |

## 8. 证据

```
compiled 69 files in memory, syntax errors: 0
unittest exit code: 0
Ran 82 tests in 7.047s
OK (skipped=1)
```

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| 连接真实 Nacos 启动服务 | Nacos 地址不可达 | 部署后启动服务，确认 `/docs` 返回 200，stderr 出现 `Account migration scheduler started`，且 `cron`、`next_run` 与 Nacos 文档一致 |
| Nacos 文档补齐 `account_migration.cron` 与 `textwise.url` | 两项此前可由本地文件提供，现在只认 Nacos | 上线前在 Nacos 文档中补上；缺少 `textwise.url` 时作者展示名回退为原始工号，缺少 `cron` 时按默认 02:00 执行 |
| `compileall` 无法写入 `__pycache__` | `python.exe` 的写入被本机拒绝，原因未明 | 排查本机限制后重跑 `python -m compileall -q main.py pack.py src tests` |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-03 | 配置来源固定拆分 | 待提交 |
