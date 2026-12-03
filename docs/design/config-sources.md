# 需求设计：配置来源固定拆分

| 项 | 内容 |
|---|---|
| 状态 | 已实现，待部署环境补验 |
| 日期 | 2026-12-03（Asia/Shanghai） |
| 基线提交 | 6f668ab |
| 关联验证记录 | [../verify/config-sources.md](../verify/config-sources.md) |

## 1. 背景与需求

配置此前有两个来源：随部署包发布的 `config.yaml` 和 Nacos 下发的文档。两者之间没有稳定的边界，同一个功能的配置项会分别落在两边：`account_migration.url` 跟随 `nacos.enabled` 取自 Nacos，`account_migration.cron` 却固定读本地文件；`textwise.url` 则是「本地非空值优先，Nacos 兜底」。使用配置的人必须记住每个段落各自的规则，新增配置项时也没有依据判断该放在哪一边。

需求方提出两点要求：

1. 配置项面向数据类别而非业务场景。同一个值被多处使用时只声明一次。
2. 明确 `config.yaml` 与 Nacos 的边界，新增配置项按边界归类，不再出现同一项配置在两处声明或来源随开关变化的情况。

## 2. 目标与非目标

目标：

- 每一项配置只有一个来源，来源不随任何开关改变。
- 两类来源按数据类别划分，互不重叠。
- 新增配置项时有明确的归类规则，并有测试和 README 登记要求。

非目标：

- 不改变各配置项的含义、默认值和校验规则。
- 不引入第三个配置源或热加载。
- 不调整 Nacos 连接参数（地址、命名空间、分组、data_id）的读取方式。

## 3. 现状分析

`src/config/settings.py` 的 `load_settings` 原先按 `nacos.enabled` 决定「远程文档」：启用时是 Nacos 文档，关闭时直接使用本地 `config.yaml`。`database`、`mcp` 与 `account_migration.url` 读远程文档，`account_migration.cron` 读本地文件，`textwise` 先读本地再回退远程。由此产生三个问题：

- `nacos.enabled: false` 时本地文件可以承载全部配置，仓库里的 `config.yaml` 因而出现了本应只属于 Nacos 的段落占位。
- 同一段落内的字段来源不一致，运维需要在两处分别维护。
- `tests/test_config.py` 的大部分用例依赖本地模式，没有覆盖「Nacos 不可用」的失败路径。

## 4. 方案设计

**选择：按数据类别固定拆分，来源不随开关变化。**

| 来源 | 段落 | 判定依据 |
|---|---|---|
| 本地 `config.yaml` | `server`、`testing`、`nacos` | 进程引导配置：读取 Nacos 之前就必须确定，或只影响本机测试行为，且不含敏感值 |
| Nacos | `database`、`mcp`、`textwise`、`account_migration` | 部署环境的值：真实地址、凭据、数据库，以及随环境变化的调度时间 |

- 理由：边界可以用一句话说明——引导配置在本地，环境值在 Nacos。每一项只有一个来源，不存在回退或优先级问题。
- 代价：不再有「关闭 Nacos、全部写本地文件」的运行模式。Nacos 不可达时服务无法启动。

关键决策：

| 决策 | 选择 | 理由 | 代价 |
|---|---|---|---|
| `nacos.enabled` | 删除 | 来源不再随开关变化，开关没有合法取值 | 旧的 `config.yaml` 若仍带该键会被忽略，不会报错 |
| `textwise` 本地优先 | 删除，整段取自 Nacos | 违反「一项配置只有一个来源」 | `6ed2d32` 引入的本地覆盖行为不再生效，`textwise.url` 需配置在 Nacos |
| `account_migration.cron` | 随整段取自 Nacos | 与 `url` 同属一段，不能拆到两个来源 | 部署环境须在 Nacos 文档中补上 `account_migration.cron`，缺省为 `0 2 * * *` |
| 仓库 `config.yaml` 中的 Nacos 段落占位 | 删除 | 避免同一项在两处声明 | 本地文件不再提示这些段落的存在，由 README 的「Nacos 配置」表承担说明 |
| `load_settings` 的 `fetch` 参数 | 默认值改为 `None`，调用时再解析 `fetch_config` | 测试可以直接替换 `fetch_config`，无需触碰真实 Nacos | 无 |

对部署的影响：

- Nacos 文档必须包含 `database` 与 `mcp.baizeagent`，否则启动报错；`textwise.url` 与 `account_migration` 段可选。
- `config.yaml` 只保留 `server`、`testing`、`nacos` 三段。
- 本地开发或联调同样需要一个可访问的 Nacos（或指向测试环境的 Nacos），不再支持纯本地文件运行。

## 5. 备选方案与取舍

| 备选 | 做法 | 不采用的原因 |
|---|---|---|
| 整段随 `nacos.enabled` 切换 | 启用时整段取自 Nacos，关闭时整段取自本地 | 同一组配置项仍有两个可能的来源，边界依赖开关，是本次要消除的问题 |
| 本地优先、Nacos 兜底推广到所有段落 | 本地非空值优先 | 两处都能声明同一项，优先级规则成为新的记忆负担 |
| 保留 `nacos.enabled` 但要求必须为 true | 开关只用于报错提示 | 一个只有唯一合法取值的开关是无效配置 |
| 项目不使用 Nacos | 全部配置放本地文件 | 数据库密码、apiKey 等敏感值没有合规的存放位置，且与现网部署方式冲突 |

## 6. 风险、兼容性与回退

- 风险：部署时 Nacos 文档缺少 `account_migration.cron`，任务按默认时间 02:00 执行。上线前在 Nacos 文档中补上该段，并以启动日志 `Account migration scheduler started` 中的 `cron` 与 `next_run` 核对。
- 风险：依赖 `textwise.url` 本地覆盖的环境在升级后读取不到地址，作者展示名回退为原始工号。升级前把该地址写入 Nacos。
- 兼容性：接口、数据表与各配置项的键名不变；`nacos.enabled` 被忽略，不影响启动。
- 回退：还原本次提交即可恢复开关与本地模式；Nacos 文档无需改动。

## 7. 验证要求

- `python -m compileall -q main.py pack.py src tests` 无输出。
- `python -m unittest discover -s tests -v` 输出 `OK`。`tests/test_config.py` 须覆盖：本地文件中出现 Nacos 段落时被忽略；Nacos 未下发必需段落时报错且不回退本地值；缺少 `nacos` 段时报错；仓库 `config.yaml` 不含 Nacos 段落与 `enabled` 键。
- 部署环境启动服务，确认 `/docs` 返回 200，stderr 中出现 `Account migration scheduler started` 行。

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-03 | 配置来源固定拆分：删除 `nacos.enabled` 与本地模式，`textwise`、`account_migration` 整段取自 Nacos，仓库 `config.yaml` 只保留引导配置 | 待提交 |
