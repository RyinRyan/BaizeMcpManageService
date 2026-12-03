# 验证记录：代码问题整改——禁止函数内 import、每个文件开头补 docstring

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-03（Asia/Shanghai） |
| 关联设计 | 无。本次为代码风格整改，不改变接口契约、数据格式、配置与运行时行为；规则已登记在 AGENTS.md「代码风格与依赖」第 2、6、7 条 |
| 变更范围 | 基线 `cf09f22`；修改 52 个文件（`app.sh`、`main.py`、`src/` 下 44 个、`tests/` 下 6 个）并新增 `tests/test_code_style.py`；AGENTS.md 同步更新 |
| 结论 | 有条件通过：沙箱外全量 `unittest` 86 项 `OK (skipped=1)`；`compileall` 因本机禁止创建 `__pycache__` 无法落盘，已用等价的内存编译完成语法检查；冒烟与集成验收待部署环境补验 |

## 1. 验证范围

1. 生产代码（`main.py`、`pack.py`、`src/`）不再有函数内 import：整改前 20 处，整改后剩 1 处（`src/account_migration.py` 的 `run_migration`，原因见第 9 节，已登记到守护测试白名单）。
2. 所有 Python 文件以模块 docstring 开头：整改前 47 个文件缺失，整改后 0 个（含 10 个 `__init__.py`、6 个测试文件）。
3. 新增 `tests/test_code_style.py` 静态检查两条规则，白名单只减不增。
4. 上提 import 不引入循环导入、不改变导入时序：`unittest` 全量通过，`test_fastmcp_live.py` 的真实 FastMCP 编译与 HTTP 调用用例实际执行而非跳过。

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows；Python 3.13.3（项目虚拟环境 `.venv`） |
| 关键依赖版本 | fastmcp 4.2.6、fastapi 0.165.0、uvicorn 0.55.0、loguru 0.8.0、sqlalchemy 2.0.58、APScheduler 3.11.3、nacos-sdk-python 1.0.0、httpx2 2.17.0、httpx 0.29.0、pydantic 2.14.4、fastapi-pagination 0.16.3 |
| 数据库 / Nacos | 均不可用（`config.yaml` 中 `testing.database_roundtrip: false`，Nacos 地址为 `.invalid` 域名） |
| 执行限制 | 先在 DSH 受限沙箱（workspace-write）内执行，再经用户批准在沙箱外执行标准命令。沙箱禁止创建 `__pycache__` 目录、打开命名管道、写入与遍历系统临时目录，并导致解释器退出阶段阻塞 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 语法 | `python -m compileall -q main.py pack.py src tests`；失败时用内存 `compile()` 对同一批文件做等价检查 | 无输出 / 0 个语法错误 |
| V2 | 单元与契约测试 | `python -m unittest discover -s tests -v` | `OK`，仅允许跳过 `test_database_roundtrip` |
| V3 | 两条规则的守护测试 | `python -m unittest tests.test_code_style -v` | 3 项 `ok` |
| V4 | 整改前后审计 | AST 脚本统计函数内 import 与缺少模块 docstring 的文件（脚本为临时文件，用后已删除，统计口径与 V3 一致） | 生产代码函数内 import 19 → 1；缺 docstring 47 → 0 |
| V5 | 行尾与临时文件 | 逐文件统计 CRLF / 孤立 LF；`git status --short` | 无混合行尾；无临时文件残留 |
| V6 | 冒烟 | `python main.py` 后访问 `/docs` | 200，日志格式统一 |
| V7 | 集成验收 | `python tests/integration/market_acceptance.py --base-url ...` | 三个用例通过 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过（等价方式） | `compileall` 在沙箱内、沙箱外均因 `PermissionError: [WinError 5] ... __pycache__` 退出码 1，属于本机策略，不是语法错误；对 `main.py`、`pack.py`、`src/`、`tests/` 共 71 个文件执行内存 `compile()`，语法错误 0 |
| V2 | 通过 | 沙箱外：`Ran 86 tests in 10.255s` / `OK (skipped=1)`，跳过项为 `test_database_roundtrip`（需要一次性测试库） |
| V3 | 通过 | `Ran 3 tests` / `OK` |
| V4 | 通过 | 函数内 import：80 → 61（生产 20 → 1，测试 60 → 60）；缺 docstring 文件：47 → 0 |
| V5 | 通过 | 71 个文件无混合行尾（CRLF 58、LF 13，LF 文件为新增或原即如此，`core.autocrlf=true` 提交时统一）；临时文件已删除，`git status` 仅多出 `tests/test_code_style.py` |
| V6 | 未执行 | 需要可用的数据库与 Nacos；部署环境补验 |
| V7 | 未执行 | 需要运行中的服务与测试库；部署环境补验 |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | V2；`tests.test_config` 19 项（`src/config/settings.py` 的 6 处 import 上提后由本模块覆盖） | 通过 | — |
| 日志 | V2；`tests.test_logging` 14 项（本次仅补 docstring，未改 `common_logger.py`、`request_diagnostics.py`） | 通过（沙箱外）；沙箱内 4 项受限于命名管道与临时目录 | — |
| 管理 API | V2；`tests.test_management_contract` 3 项、`tests.test_tool_names` 7 项、`tests.test_managed_headers_fastmcp4` 5 项 | 通过 | — |
| 数据库 | V2；`tests.test_database_roundtrip` 1 项 | 跳过 | 无可用测试库；按 README 在一次性测试库上执行并关闭开关 |
| 市场 MCP | V2；`tests.test_fastmcp_live` 6 项（真实 FastMCP 4.2.6 + httpx2，未跳过）、`tests.test_core` 10 项 | 通过 | — |
| 白泽 MCP | V2；`tests.test_account_migration` 8 项（`start_scheduler` 的 apscheduler import 上提后由本模块覆盖）、`tests.test_publication` 5 项 | 通过 | — |
| OpenAPI 编译与 Dify 流 | V2；`tests.test_publication`、`tests.test_core.test_chat` / `test_workflow` / `test_failures` | 通过 | — |
| 打包 | V2；`tests.test_pack` 5 项（`pack.py` 原本已有 docstring 且无函数内 import，本次未改动） | 通过（沙箱外）；沙箱内 5 项因无法写入临时目录报 `PermissionError` | — |
| 文档 | AGENTS.md「代码风格与依赖」新增第 2、6、7 条并登记守护测试；本记录 | 通过 | — |

## 6. 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 本次改动不涉及集成路径，且本机无可用数据库、Nacos 与运行中的服务 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip（执行过时填写） | 跳过 | `test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | 沙箱内首次全量运行 10 分钟未结束 | 测试 14 秒即跑完，但解释器退出阶段被沙箱阻塞的线程卡住；输出又被 PowerShell 的 `>` 包装成 `NativeCommandError` 难以判读 | 改用 `Start-Process` 分别重定向 stdout / stderr，并设置超时 | 定位到沙箱内的真实失败项 |
| 2 | 沙箱内 `test_logging`：`setup_logging(enqueue=True)` 报 `PermissionError: [WinError 5]`，`RequestDiagnosticsTests` 两项挂起、一项报错 | loguru 的 `enqueue` 通过 `multiprocessing.SimpleQueue` 打开命名管道，沙箱禁止；`tempfile.NamedTemporaryFile` 与遍历临时目录在沙箱内被拒或阻塞。均为环境限制，相关源码本次未改动 | 不改代码；经用户批准在沙箱外重跑 V2 | 沙箱外 `test_logging` 14 项全部通过 |
| 3 | 沙箱内 `test_pack` 5 项报 `PermissionError` | `TemporaryDirectory()` 位于沙箱临时目录，写入被拒 | 不改代码；沙箱外重跑 | 沙箱外全部通过 |
| 4 | `compileall` 退出码 1，沙箱外同样失败 | 本机禁止创建 `__pycache__` 目录（PowerShell `New-Item` 同样被拒），与代码无关 | 以内存 `compile()` 对同一批 71 个文件做等价语法检查 | 0 个语法错误 |
| 5 | 沙箱内 Python 进程改写 `src/__init__.py` 被拒 | 沙箱不允许 Python 进程就地改写该文件；该操作只是把新增文件的 LF 统一为 CRLF，属美观性调整 | 放弃该步骤；`core.autocrlf=true` 在提交时统一行尾 | 无需重跑 |

## 8. 证据

- 沙箱外全量测试：`Ran 86 tests in 10.255s` / `OK (skipped=1)`；唯一非 `ok` 行为 `test_publish_bind_discover_revoke ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'`。
- 守护测试：`test_every_python_file_starts_with_a_docstring ... ok`、`test_function_level_import_allowlist_matches_the_code ... ok`、`test_production_modules_import_at_module_level ... ok`，`Ran 3 tests in 0.143s` / `OK`。
- 内存语法检查：`compiled 71 files in memory; syntax errors: 0`。
- 沙箱内除 `test_logging` 外的模块：`Ran 72 tests in 14.034s`，除 `test_pack` 5 项（临时目录写入被拒）与 1 项跳过外全部通过；`test_fastmcp_live` 6 项在沙箱内实际执行并通过。
- 整改明细：上提 `src/config/settings.py` 6 处（nacos、apscheduler、sqlalchemy、constants）、`src/mcp_runtime/app.py` 8 处、`src/account_migration.py` 2 处（apscheduler）、`src/mcp_runtime/importer.py` 2 处（fastmcp、upstream）、`src/database/mapper/server_mapper.py` 1 处；`load_settings` 中与模块级 `nacos` 同名的局部变量改名为 `nacos_section`。

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| `src/account_migration.py` 的 `run_migration` 仍在函数内导入 `src.database.conn` | `conn.py` 在导入时就执行 `create_engine(database_url(), ...)`，会立刻读取 `config.yaml` 并访问 Nacos；`account_migration` 目前可以在引擎创建之前被导入，上提后导入该模块就会触发配置加载。生产路径只由 `src/mcp_runtime/app.py` 在 `conn` 已加载后导入，上提对生产无影响，但 `tests/test_account_migration.py` 在模块顶部导入它且不打桩配置 | 待确认处理方式：把引擎改为首次使用时创建（`get_engine()`，启动时在 `lifespan` 中显式创建以保留 fail-fast）后上提并清空白名单；或保留为唯一登记例外 |
| 测试文件中的 60 处函数内 import | 按要求本次不处理测试依赖顺序问题 | 如需处理：约 29 处与依赖顺序无关可直接上提；12 处需先解决 `conn.py` 的导入时副作用；19 处是测试对 fastmcp / httpx2 的可选依赖导入 |
| `importer.py` 改为在模块顶部导入 fastmcp 与 httpx2 | 两者是 `requirements.txt` 的固定依赖，`app.py`、`outbound.py` 与 `tests/test_managed_headers_fastmcp4.py` 已在模块级依赖它们；影响是缺少这两项依赖的环境中 `importer.py` 本身将无法导入（此前只有调用编译函数时才失败） | 无需补验；在 README「验证」节所述具备依赖的环境中执行即可 |
| 冒烟与集成验收 | 本机无数据库、Nacos 与运行中的服务 | 部署环境执行 V6、V7，并在允许创建 `__pycache__` 的主机上执行标准 `compileall` |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-03 | 生产代码函数内 import 上提、全部 Python 文件补模块 docstring、新增 `tests/test_code_style.py`、AGENTS.md 登记规则 | 未提交 |
