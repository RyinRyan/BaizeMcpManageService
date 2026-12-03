# 工号切换验证

## 2026-12-03：启动日志打印定时任务信息（基线 740f40d）

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-03（Asia/Shanghai） |
| 关联设计 | [account-migration.md](../design/account-migration.md) |
| 变更范围 | `src/account_migration.py`、`tests/test_account_migration.py`、README、`docs/design/account-migration.md` |
| 结论 | 有条件通过：本机 83 项，82 项通过、1 项跳过；服务启动日志的实际输出待部署环境确认 |

### 验证范围

1. 未配置 `account_migration.url` 时，启动日志记录 WARNING `Account migration scheduler disabled: account_migration.url is empty`，任务不注册。
2. 注册成功后记录 INFO `Account migration scheduler started: job=account_migration cron='<表达式>' timezone=Asia/Shanghai next_run=<下次执行时间>`，next_run 按北京时间格式化。
3. 日志不包含换号接口地址。

### 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3（`.venv`） |
| 关键依赖版本 | APScheduler 3.11.3、tzlocal 5.3.1、loguru 0.8.0 |
| 数据库 / Nacos | 不可用：无一次性 PostgreSQL，Nacos 地址不可达 |
| 执行限制 | 无沙箱。`python.exe` 写入 `__pycache__` 与系统临时目录仍被 Windows 拒绝（原因未明），`compileall` 改用内存编译；`tempfile` 因此回退到在工作区根目录创建临时目录 |

### 命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 语法 | `python -m compileall -q main.py pack.py src tests`；无法写缓存时等价为 `compile()` 逐文件内存编译 | 无输出，或 0 个语法错误 |
| V2 | 单元测试 | `python -m unittest discover -s tests -v` | `OK` |
| V3 | 启动日志 | `test_account_migration.MigrationTests.test_scheduler_reports_schedule_in_startup_log` | 两条日志的内容与顺序正确，且不含接口地址 |

### 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | `compileall` 因 `__pycache__` 写入被拒而失败（环境问题）；内存编译 69 个文件，0 个语法错误 |
| V2 | 通过 | 首次运行 `test_pack` 一个用例在清理临时目录时报 `WinError 32`（目录被其他进程占用），单独重跑两次均 `OK`，再次全量运行 `Ran 83 tests in 6.594s`，`OK (skipped=1)` |
| V3 | 通过 | 新增用例通过。全量运行的日志中出现 `Account migration scheduler started: job=account_migration cron='15 14 * * *' timezone=Asia/Shanghai next_run=2026-12-04 14:15:00` 与 `Account migration scheduler disabled: account_migration.url is empty` |

### 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | V1；`test_config` 20 项 | 通过 | — |
| 日志 | V3；`test_logging` 14 项 | 通过 | 服务启动时 stderr 的实际输出未检查：无法连接数据库与 Nacos。部署后启动服务核对 |
| 管理 API | `test_management_contract` 3 项 | 通过 | 服务冒烟未执行：无法连接数据库与 Nacos |
| 数据库 | `test_database_roundtrip` | 跳过 | 未配置一次性 PostgreSQL。开启 `testing.database_roundtrip: true` 后补验 |
| 市场 MCP | `test_core` 9 项、`test_fastmcp_live` 6 项 | 通过 | 真实上游联调未执行：无企业环境 |
| 白泽 MCP | `test_core`、`test_fastmcp_live` | 通过 | 真实 Dify 联调未执行：无企业环境 |
| OpenAPI 编译与 Dify 流 | `test_core`、`test_publication` 5 项 | 通过 | — |
| 打包 | `test_pack` 5 项 | 通过 | — |
| 文档 | README「工号切换」、设计文档与实现逐项核对 | 通过 | — |

### 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 本次改动不涉及集成路径，且无企业联调环境 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip | 跳过 | `test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

### 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | 新用例断言的日志行与捕获内容相差一个换行符 | loguru 会为每条记录追加换行符 | 测试中去除行尾换行后再比较 | 通过 |
| 2 | 全量运行中 `test_pack.test_rev_archives_the_commit_only` 报错，工作区根目录残留临时目录 | 清理临时目录时 `WinError 32`，目录仍被其他进程占用；因 `python.exe` 无法写入系统临时目录，`tempfile` 回退到工作区 | 单独重跑确认偶发；删除残留目录 | `test_pack` 单独两次 `OK`，全量 `OK (skipped=1)` |

### 证据

```
compiled 69 files in memory, syntax errors: 0
unittest exit code: 0
Ran 83 tests in 6.594s
OK (skipped=1)
```

```
Account migration scheduler disabled: account_migration.url is empty
Account migration scheduler started: job=account_migration cron='15 14 * * *' timezone=Asia/Shanghai next_run=2026-12-04 14:15:00
```

### 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| 服务启动日志的实际输出 | 无法连接数据库与 Nacos，服务未启动 | 部署后启动服务，在 stderr 中核对 WARNING 或 INFO 行及其时间格式 |
| `compileall` 与 `tempfile` 受本机 `python.exe` 写入限制影响 | 写入 `__pycache__` 与系统临时目录被 Windows 拒绝，原因未明 | 排查本机对 `python.exe` 的限制后重跑 `python -m compileall -q main.py pack.py src tests` |

---

## 2026-12-03：触发时间改为 cron 表达式（基线 fa30b05）

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-03（Asia/Shanghai） |
| 关联设计 | [account-migration.md](../design/account-migration.md) |
| 变更范围 | `src/config/settings.py`、`src/account_migration.py`、`src/utils/constants.py`、`config.yaml`、`tests/test_config.py`、`tests/test_account_migration.py`、README、`docs/design/account-migration.md` |
| 结论 | 有条件通过：本机 81 项，80 项通过、1 项跳过；集成用例与服务冒烟待企业环境补验 |

### 验证范围

1. `account_migration.cron` 默认值为 `0 2 * * *`，表达式被规范化为单空格分隔。
2. 非法表达式（字段数不是 5、取值越界、未知符号、`@daily` 宏、空值、非字符串）在加载配置时抛 `ValueError`，信息以 `account_migration.cron must be` 开头。
3. 调度器用 `CronTrigger.from_crontab` 编译表达式，分、时、日、月、周五个字段都参与计算下一次触发时间，时区仍为 Asia/Shanghai，`max_instances=1` 不变。
4. README「工号切换」、设计文档与 config.yaml 同步。

### 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3（`.venv`） |
| 关键依赖版本 | APScheduler 3.11.3、tzlocal 5.3.1、fastmcp 4.2.6、httpx2 2.17.0、SQLAlchemy 2.0.58、loguru 0.8.0 |
| 数据库 / Nacos | 不可用：无一次性 PostgreSQL，Nacos 地址不可达 |
| 执行限制 | 分两轮执行。第一轮在 DSH 受限沙箱中：无出站网络，禁止创建管道，拒绝写入 `__pycache__` 与临时子目录。第二轮解除沙箱后复验。本机 pip 经系统代理 `127.0.0.1:7897` 请求索引会挂起，依赖改为直接下载 wheel 后 `pip install --no-index` 离线安装。第二轮中 `python.exe` 写入 `__pycache__` 被 Windows 拒绝（`WinError 5`），`pwsh`、`cmd`、`git` 不受影响 |

### 命令

| 编号 | 命令 / 用例 | 预期 |
|---|---|---|
| V1 | `python -m compileall -q main.py pack.py src tests`。无法写缓存时等价为用 `compile()` 逐文件在内存中编译 | 无输出，或 0 个语法错误 |
| V2 | `python -m unittest discover -s tests -v` | `OK` |
| V3 | `test_config.ConfigTests.test_account_migration_config`、`test_remote_url_and_schedule` | 默认值、规范化与非法表达式校验 |
| V4 | `test_account_migration.MigrationTests.test_scheduler`、`test_scheduler_cron_fields_control_schedule`、`test_scheduler_cron_day_and_month` | 触发器类型、时区，以及分、时、日、月、周各字段生效 |

### 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | 第一轮把字节码缓存重定向到临时目录后退出码 0、无输出；第二轮内存编译 69 个文件，0 个语法错误 |
| V2 | 通过 | `Ran 81 tests in 6.826s`，`OK (skipped=1)`。跳过项为 `test_database_roundtrip`，原因是没有一次性数据库。rebase 到远程 `6ed2d32` 后复验：`Ran 82 tests in 6.114s`，`OK (skipped=1)`，多出的 1 项为远程新增用例 |
| V3 | 通过 | `test_config` 19 项通过，覆盖 `*/15 9-18 * * mon-fri`、`0 2 * * SUN`（星期名不区分大小写）与 10 组非法值 |
| V4 | 通过 | `test_account_migration` 7 项通过：`0 2 * * *` 的下一次触发为 02:00 Asia/Shanghai；`*/15 9-18 * * mon-fri` 在周五 18:45 之后为下周一 09:00；`30 4 1 1 *` 为 2027-01-01 04:30 |

### 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | V1；`test_config` 19 项 | 通过 | — |
| 日志 | `test_logging` 14 项 | 通过 | 启动后检查 stderr 格式与敏感信息的冒烟未执行：无法连接数据库与 Nacos。部署后补验 |
| 管理 API | `test_management_contract` 3 项 | 通过 | 服务冒烟与集成验收未执行：无法连接数据库与 Nacos。部署后访问 `/docs`，并运行 `tests/integration/market_acceptance.py` |
| 数据库 | `test_database_roundtrip` | 跳过 | 未配置一次性 PostgreSQL。开启 `testing.database_roundtrip: true` 后补验 |
| 市场 MCP | `test_core` 9 项、`test_fastmcp_live` 6 项（实际执行，未跳过） | 通过 | 真实上游联调未执行：无企业环境 |
| 白泽 MCP | `test_core`、`test_fastmcp_live` | 通过 | 真实 Dify 联调未执行：无企业环境 |
| OpenAPI 编译与 Dify 流 | `test_core`、`test_publication` 5 项 | 通过 | — |
| 打包 | `test_pack` 5 项 | 通过 | — |
| 文档 | README「工号切换」、设计文档与实现逐项核对 | 通过 | — |

### 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 无企业联调环境，数据库与 Nacos 不可达 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip | 跳过 | `test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

### 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | `test_account_migration_config (cron='0 2 * * SUN')` 失败：`ValueError not raised` | 测试预期有误。APScheduler 对星期名不区分大小写，`SUN` 是合法表达式 | 把该值从非法列表移到正向断言，断言被原样接受 | 通过 |
| 2 | 第一轮受限沙箱中，`compileall` 在 `__pycache__` 报 `PermissionError`，`pip install` 无进展，全量 `unittest` 有 9 项报错或挂起 | 沙箱限制：拒绝写入 `__pycache__` 与临时子目录，阻断出站网络，禁止创建管道 | 不改系统权限。字节码缓存重定向到临时目录；临时引用系统解释器中的 APScheduler；用逐用例记录加超时的运行器；用 `git archive` 导出基线 fa30b05 复核 | 72 项中 71 项通过、1 项跳过。阻断的 9 项在基线上现象一致 |
| 3 | 第二轮 `pip install` 卡在索引请求 | pip 经系统代理 `127.0.0.1:7897` 的请求无响应，绕过代理后仍挂起 | 直接从镜像下载 wheel，用 `pip install --no-index` 离线安装 APScheduler 3.11.3、tzlocal 5.3.1、nacos-sdk-python 1.0.0 | `pip check` 无冲突。全量 81 项 `OK (skipped=1)`，此前阻断的 9 项全部通过 |
| 4 | 第二轮 `compileall` 创建 `__pycache__` 报 `WinError 5` | `python.exe` 的写入被本机拒绝，原因未明；同一命令下 `pwsh`、`cmd`、`git` 可正常写入 | 用 `compile()` 对 69 个源文件做内存编译 | 0 个语法错误 |
| 5 | 推送前发现远程 `main` 新增 2 个提交（`d117420`、`6ed2d32`），rebase 时 `config.yaml` 冲突 | 双方都修改了 `account_migration` 段及其相邻行 | 保留 `cron` 配置与远程新增的 `textwise` 段；README、`settings.py`、`test_config.py` 自动合并 | 合并后全量 82 项 `OK (skipped=1)` |

### 证据

第二轮（解除沙箱，依赖已安装到 `.venv`）：

```
compiled 69 files in memory, syntax errors: 0
unittest exit code: 0   wall time: 10s
Ran 81 tests in 6.826s
OK (skipped=1)
```

rebase 到远程 `6ed2d32` 之后：

```
unittest exit code: 0
Ran 82 tests in 6.114s
OK (skipped=1)
```

| 模块 | 用例数 | 结果 |
|---|---|---|
| test_account_migration | 7 | 通过 |
| test_config | 19 | 通过 |
| test_core | 9 | 通过 |
| test_database_roundtrip | 1 | 跳过 |
| test_fastmcp_live | 6 | 通过 |
| test_logging | 14 | 通过 |
| test_managed_headers_fastmcp4 | 5 | 通过 |
| test_management_contract | 3 | 通过 |
| test_pack | 5 | 通过 |
| test_publication | 5 | 通过 |
| test_tool_names | 7 | 通过 |

第一轮（受限沙箱）：`compileall exit code: 0`（缓存重定向）；运行器 `discovered=81 selected=72`，`done: ok=true`，1 项跳过。基线 fa30b05 复核输出 `PermissionError: [WinError 5] 拒绝访问。`、`Timeout (0:00:45)!`、`FAILED (errors=10)`（`test_pack` 5 项含子测试）。

### 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| 三个集成用例、服务冒烟与 stderr 日志格式检查 | 无企业联调环境 | 部署后访问 `/docs`，运行 `tests/integration/market_acceptance.py`，并核对 stderr 日志格式与无敏感信息 |
| 真实调度触发 | 无可用数据库与换号接口 | 部署后把 cron 临时设为近期的分钟值，观察日志 `Account migration updated N rows` 与多实例锁互斥 |
| `hour` 配置项已移除 | 触发时间改为 `cron` | 仍配置 `account_migration.hour` 的部署需改为 `account_migration.cron`。原来的 `hour: 3` 对应 `cron: "0 3 * * *"` |
| 本机 `compileall` 无法写入 `__pycache__` | `python.exe` 的写入被本机拒绝，原因未明 | 排查本机对 `python.exe` 的限制后重跑 `python -m compileall -q main.py pack.py src tests` |

---

## 2026-12-03：多实例工号迁移（基线 d039b14）

2026-12-03，基线 d039b14，Python 3.12。执行 python -m unittest discover -s tests -v，77 项，76 项通过，1 项跳过。初次运行缺少依赖；安装项目依赖及测试代理依赖 socksio 后重跑通过。APScheduler 3.11.3。

| 模块 | 检查 |
|---|---|
| 配置、调度 | test_config、test_account_migration 验证缺少 URL 时跳过注册、远程 URL、上海时区、默认整点、单进程并发上限与调度器启停。 |
| 数据库迁移 | SQLite 五表各写入一行，模拟换号接口，验证首次更新五行、重跑零行；模拟连接验证未获锁时跳过扫描、迁移失败释放锁、解锁异常丢弃会话 |
| 日志、市场与白泽 MCP、OpenAPI、Dify、打包 | 全量 unittest，含 test_fastmcp_live |
| 管理 API、文档 | 未运行独立服务验收；文档按配置和实现核对 |

| 集成用例 | 结果 |
|---|---|
| test_market_lifecycle | 未运行，缺少企业联调环境 |
| test_invalid_requests | 未运行，同上 |
| test_baize_registration | 未运行，同上 |
| test_database_roundtrip | 跳过，未配置一次性 PostgreSQL |

临时 PostgreSQL 已初始化，但本环境禁止数据库创建 Unix socket（PermissionError），未完成真实双会话抢锁及断连恢复验证。

有条件通过。待在目标部署中验证每日触发、企业换号接口及 PostgreSQL 真实数据迁移。
