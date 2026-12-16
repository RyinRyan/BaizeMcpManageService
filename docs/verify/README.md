# 验证记录

归档每次非平凡改动的验证过程与证据：在什么环境、跑了什么命令、结果如何、还剩什么没验。验证规范见根目录 [AGENTS.md](../../AGENTS.md)「验证规范」。

## 索引

| 记录 | 主题 | 结论 | 日期 | 关联设计 |
| [server-schema.md](server-schema.md) | 服务端点与存量表 | 本地通过，现场待验 | 2026-12-16 | [设计](../design/server-schema.md) |
|---|---|---|---|---|
| [operation-log-dir.md](operation-log-dir.md) | 操作日志目录单独配置 | 有条件通过：110 项中 108 项通过、1 项跳过、1 项为基线已有失败；真实服务冒烟与平台采集待补验 | 2026-12-09 | [设计](../design/operation-log.md) 的变更记录 |
| [ads-audit.md](ads-audit.md) | ADS 审计 | 专项通过，基线存在失败 | 2026-12-09 | [设计](../design/ads-audit.md) |
| [operation-log.md](operation-log.md) | 操作日志 operation.log | 有条件通过：本机 105 项 `OK (skipped=1)`，链路检查通过；真实服务冒烟与平台采集待补验 | 2026-12-09 | [设计](../design/operation-log.md) |
| [log-file-storage.md](log-file-storage.md) | 运行日志落文件：日志目录可配置、按天或大小滚动 | 有条件通过：本机 97 项 `OK (skipped=1)`，启动链路检查通过；真实服务冒烟、集成验收与平台采集待补验 | 2026-12-08 | [设计](../design/log-file-storage.md) |
| [context-path.md](context-path.md) | 全服务路径挂载 | 见验证记录 | 2026-12-07 | [设计](../design/context-path.md) |
| [logging-loguru.md](logging-loguru.md) | 日志切换到 loguru | 通过；3 项待企业环境补验 | 2026-12-01 | [../design/logging-loguru.md](../design/logging-loguru.md) |
| [mcp-loopback-proxy.md](mcp-loopback-proxy.md) | MCP 客户端与回环上游的代理处理 | 有条件通过：本机 43 项 `OK`；真实数据库下的三个集成用例待企业环境补验 | 2026-12-01 | [../design/mcp-loopback-proxy.md](../design/mcp-loopback-proxy.md) |
| [pack-timestamp.md](pack-timestamp.md) | 打包文件时间戳命名 | 有条件通过：54 项测试，数据库与服务冒烟待补验 | 2026-12-01 | [../design/pack-script.md](../design/pack-script.md) |
| [pack-script.md](pack-script.md) | 源码打包脚本 pack.py | 通过：单元测试与真实仓库打包均通过 | 2026-12-01 | [../design/pack-script.md](../design/pack-script.md) |
| [database-pool.md](database-pool.md) | 数据库连接池容量与超时可配置 | 有条件通过：本机 62 项 `OK`；压测复测与集成验收待部署环境补验 | 2026-12-02 | [../design/database-pool.md](../design/database-pool.md) |
| [duplicate-tool-name.md](duplicate-tool-name.md) | 同名 MCP 工具的创建校验与统一错误信息 | 有条件通过：本机 69 项 `OK (skipped=1)`；真实数据库下的集成验收与冒烟待补验 | 2026-12-02 | [../design/duplicate-tool-name.md](../design/duplicate-tool-name.md) |
| [account-migration.md](account-migration.md) | 同构多实例工号迁移；触发时间改为 cron 表达式；启动日志打印定时任务信息 | 有条件通过：本机 83 项 `OK (skipped=1)`；集成验收、冒烟与启动日志的实际输出待企业环境补验 | 2026-12-03 | [../design/account-migration.md](../design/account-migration.md) |
| [config-sources.md](config-sources.md) | 配置来源固定拆分：config.yaml 只放引导配置，环境值只来自 Nacos | 有条件通过：本机 82 项 `OK (skipped=1)`；连接真实 Nacos 的启动待部署环境补验 | 2026-12-03 | [../design/config-sources.md](../design/config-sources.md) |
| [import-hygiene.md](import-hygiene.md) | 代码问题整改：禁止函数内 import，每个文件开头补模块 docstring | 有条件通过：沙箱外 86 项 `OK (skipped=1)`；`compileall` 受本机策略限制改用等价检查，冒烟与集成验收待部署环境补验 | 2026-12-03 | 无（纯代码风格整改，规则见 AGENTS.md「代码风格与依赖」） |

## 常驻验证手段

以下是仓库内长期存在的验证手段，不属于某一次改动；各次记录引用它们即可。

| 手段 | 覆盖 | 前置条件 | 说明 |
|---|---|---|---|
| `python -m unittest discover -s tests -v` | 配置、运行时、发布、日志、路由清单 | 无需外部服务 | README「验证」节记录的交付基线为 27 项通过、1 项跳过；2026-12-01 本机为 38 项通过、2 项跳过，见 logging-loguru 记录 |
| `tests/test_fastmcp_live.py` | 真实 FastMCP 编译、发现与 HTTP 调用 | fastmcp 4.2.6 与 httpx2 | 缺依赖时自动跳过，交付前必须在具备依赖的环境实际执行 |
| `tests/test_database_roundtrip.py` | HTTP → PostgreSQL → MCP 全链路 | 一次性测试库，`testing.database_roundtrip: true` | 会显式建表并写数据，用完关闭开关 |
| `tests/integration/market_acceptance.py` | 运行中服务的市场与白泽生命周期验收 | 服务已启动并连接测试库 | 用例与标准见 [tests/integration/README.md](../../tests/integration/README.md) |
| 白泽真实 Dify 联调 | chat-messages、workflows/run 的真实调用 | 已订阅的测试应用与测试用户 | 手工执行，步骤见 tests/integration/README.md 末段 |

## 记录要求

- 环境写清 Python 与关键包版本、数据库与 Nacos 是否可用、是否在受限沙箱中执行；跳过的用例必须写明原因与补验计划。
- 每份记录必须带「功能模块覆盖」表：逐个模块写明执行的命令或用例，未执行的模块写明原因与补验计划。
- 每份记录必须带「集成用例结果」表：`tests/integration/market_acceptance.py` 的三个用例及执行过的 `tests/test_database_roundtrip.py` 逐个写明通过 / 失败 / 跳过 / 未执行，并附脚本输出中对应的行。
- 结果逐项写通过 / 失败 / 跳过，证据放日志或输出摘录并脱敏，不出现密码、apiKey、Authorization 头。
- 出现过失败时记录失败现象、根因、修复内容与重跑结果；用例不通过必须迭代修复后再交付，确实受环境限制时在「遗留」中写明排查与阻塞原因。
- 遗留项写明原因与计划；遗留项未关闭前结论只能是「有条件通过」。

## 命名

`<topic>.md`，与对应设计文档 `docs/design/<topic>.md` 同名。

## 模板

复制以下骨架新建记录：

```markdown
# 验证记录：<主题>

| 项 | 内容 |
|---|---|
| 日期 | YYYY-MM-DD（Asia/Shanghai） |
| 关联设计 | docs/design/<topic>.md |
| 变更范围 | 提交哈希或文件列表 |
| 结论 | 通过 / 有条件通过 / 不通过 |

## 1. 验证范围
逐条列出要证明的点，对应设计目标或 AGENTS.md 的必做项。

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | |
| 关键依赖版本 | fastmcp、uvicorn、fastapi、loguru 等 |
| 数据库 / Nacos | 可用 / 不可用 / 模拟 |
| 执行限制 | 沙箱、网络、命名管道等 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | | | |
| 日志 | | | |
| 管理 API | | | |
| 数据库 | | | |
| 市场 MCP | | | |
| 白泽 MCP | | | |
| OpenAPI 编译与 Dify 流 | | | |
| 打包 | | | |
| 文档 | | | |

## 6. 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 通过 / 失败 / 跳过 / 未执行 | |
| test_invalid_requests | 通过 / 失败 / 跳过 / 未执行 | |
| test_baize_registration | 通过 / 失败 / 跳过 / 未执行 | |
| test_database_roundtrip（执行过时填写） | 通过 / 失败 / 跳过 / 未执行 | |

## 7. 失败与修复迭代

没有失败时写「无」。

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| | | | | |

## 8. 证据

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
```
