# 验证记录：源码打包脚本 pack.py（pack-script）

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-01（Asia/Shanghai） |
| 关联设计 | [../design/pack-script.md](../design/pack-script.md) |
| 变更范围 | `pack.py`（新增）、`tests/test_pack.py`（新增）、`README.md`、`AGENTS.md`、`docs/design/pack-script.md`（新增）、`docs/design/README.md`、`docs/verify/README.md` |
| 结论 | 通过 |

## 1. 验证范围

| 编号 | 要证明的点 |
|---|---|
| V1 | 改动文件语法编译通过 |
| V2 | 单元测试全部通过；`tests/test_pack.py` 在临时仓库中覆盖：只含跟踪文件（含未提交修改、已暂存新文件，排除未跟踪、被忽略、已删除）、行尾为仓库存储内容、`--rev` 只含提交内容、默认命名与顶层目录、`--prefix=`、`-o`、报告格式、非仓库与空仓库的报错 |
| V3 | 真实仓库：归档文件数等于 `git ls-files` 数量，不含 `.venv`、`__pycache__`、`dist`、`.env`，所有条目无 CRLF，`app.sh` 为 LF |
| V4 | 命令行：`--help`、`--rev` 不存在的版本、无参数默认输出到 `dist/` |

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3（项目 `.venv` 与全局解释器各一） |
| 关键依赖 | git 2.51.2.windows.1；`core.autocrlf=true` 来自系统级 gitconfig；脚本只用标准库 |
| 数据库 / Nacos | 不涉及 |
| 执行限制 | 工作区在 DSH 沙箱内创建，`.venv` 的解释器以低完整性运行，不能写 `.git/index.lock`：工作区有修改时 `git stash create` 在该解释器下失败（脚本原样报告 git 的错误），因此 V3 用全局解释器执行。单元测试在临时目录建仓库，两个解释器下均通过 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 语法 | `python -m compileall -q main.py pack.py src tests` | 无输出，退出码 0 |
| V2-a | 单元测试 | `.venv\Scripts\python.exe -m unittest discover -s tests -v` | `OK`，仅 `test_database_roundtrip` 跳过 |
| V2-b | 打包用例 | `python -m unittest discover -s tests -p test_pack.py -v`（全局解释器重复一次） | 5 项通过 |
| V3 | 真实仓库 | `git add` 新文件后 `python pack.py`，再用 `zipfile` 检查条目 | 文件数等于 `git ls-files`；文件直接位于压缩包根目录；见第 4 节 |
| V4 | 命令行 | `python pack.py --help`、`--rev nope`、`--rev HEAD -o dist/wrapped.zip --prefix=app/` | 帮助可读；`pack: unknown revision 'nope'` 退出码 1；`--prefix` 按需加一层目录 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | 无输出，退出码 0 |
| V2-a | 通过 | `Ran 48 tests in 10.303s`，`OK (skipped=1)` |
| V2-b | 通过 | 两个解释器均 `Ran 5 tests … OK` |
| V3 | 通过 | 81 个跟踪文件对应 81 个归档条目，全部位于根目录；无禁止条目；无 CRLF |
| V4 | 通过 | 见第 8 节 |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 打包 | V2-b `tests/test_pack.py` 5 个用例；V3 真实仓库 `python pack.py` 与 `zipfile` 检查；V4 命令行参数 | 通过 | — |
| 文档 | README「启动」段、AGENTS.md 目录结构与常用命令、设计记录与本记录 | 已同步 | — |
| 配置、日志、管理 API、数据库、市场 MCP、白泽 MCP、OpenAPI 编译与 Dify 流 | 回归：V2-a 全量 unittest（`test_config`、`test_logging`、`test_management_contract`、`test_core`、`test_publication`、`test_fastmcp_live`） | 通过（1 项环境用例跳过） | 本次改动不涉及这些模块的代码；`test_database_roundtrip` 跳过（无一次性数据库），Dify 真实联调按 tests/integration/README.md 另行执行 |

## 6. 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 本次只新增打包脚本，服务与集成路径未改动，本机也没有数据库 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip | 跳过 | `skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | 真实仓库打包后 `app.sh` 为 CRLF | `git archive` 会按打包机的 `core.autocrlf` 转换行尾 | 归档命令加 `-c core.autocrlf=false -c core.eol=lf` | `app.sh` 为 LF，所有条目无 CRLF |
| 2 | `test_clean_tree_output_prefix_and_report`：期望 `v1.0`，实得 `v1.0-dirty` | 测试在 `core.autocrlf=true` 下提交后又手写 CRLF，git 把该文件视为已修改 | 测试改为先提交、再设置 autocrlf 并 `reset --hard` 做真实检出；脚本改为比较快照树与 HEAD 的树 | 通过 |
| 3 | `test_fails_clearly_outside_a_repository_or_without_commits`：非仓库目录没有报错 | 本机解释器以低完整性运行，临时目录回退到仓库内，git 向上找到了项目仓库 | 测试设置 `GIT_CEILING_DIRECTORIES` | 两个解释器下均通过 |
| 4 | 用户反馈：压缩包里多了一层 `<仓库名>-<版本>/` 目录，应当直接是代码 | 初版把顶层目录作为默认值 | 默认不带目录，文件直接位于压缩包根目录；`--prefix NAME/` 改为可选；更新测试、README、AGENTS.md 与设计记录 | 5 项用例通过；真实仓库 81 个条目全部位于根目录 |

## 8. 证据

V3 的命令输出：

    Archive: D:\develop\BaizeMcpManageService\dist\BaizeMcpManageService-f74bfca-dirty.zip
    Version: f74bfca-dirty
    Revision: f74bfca64439 plus uncommitted changes of tracked files (snapshot 73a10e882049)
    Files: 81, 245 KiB unpacked, 113 KiB packed
    SHA-256: 5602be535db3b2fac8c344fb124923315efacb6a21980e67765580e9e2c90481

对同一压缩包的检查：

    tracked files: 81
    archive files: 81
    first entries: ['.dockerignore', '.gitignore', 'AGENTS.md', 'Dockerfile', 'README.md', 'app.sh']
    entries containing CRLF: []
    app.sh at root: True
    forbidden entries: []

V4 的 `--prefix=app/` 与错误输出：

    Archive: D:\develop\BaizeMcpManageService\dist\wrapped.zip
    ['app/', 'app/.dockerignore', 'app/.gitignore']
    pack: unknown revision 'nope'

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| Linux 上解压后运行 `./app.sh` | 本机无 Linux 环境，只验证了行尾为 LF | 首次用压缩包部署时执行一次并回填 |
| tar.gz 格式 | 交付物为 zip，未实现 | 需要时按设计文档 D1 增加 `--format` |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-01 | 首次记录 | 0b92a2d（基线 e97634a） |
| 2026-12-01 | 按 AGENTS.md 新要求补充功能模块覆盖、集成用例结果与失败迭代记录 | f74bfca |
| 2026-12-01 | 默认不再包一层目录；重跑 V1–V4 并更新证据 | 待提交 |
