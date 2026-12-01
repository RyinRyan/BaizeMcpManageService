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
| V3 | 真实仓库 | `git add` 新文件后 `python pack.py`，再用 `zipfile` 检查条目 | 见第 4 节 |
| V4 | 命令行 | `python pack.py --help`、`--rev nope`、`--rev HEAD -o dist/head.zip --prefix=` | 帮助可读；`pack: unknown revision 'nope'` 退出码 1；条目位于压缩包根目录 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | 无输出，退出码 0 |
| V2-a | 通过 | `Ran 48 tests in 8.293s`，`OK (skipped=1)` |
| V2-b | 通过 | 两个解释器均 `Ran 5 tests … OK` |
| V3 | 通过 | 80 个跟踪文件对应 80 个归档条目；无禁止条目；无 CRLF；`app.sh` 为 LF |
| V4 | 通过 | 见第 5 节 |

## 5. 证据

V3 的命令输出：

    Archive: D:\develop\BaizeMcpManageService\dist\BaizeMcpManageService-e97634a-dirty.zip
    Version: e97634a-dirty
    Revision: e97634aa2f4f plus uncommitted changes of tracked files (snapshot f986645e74f1)
    Files: 80, 232 KiB unpacked, 114 KiB packed
    SHA-256: b964fdf1e08d42691e00449e53acb6241e681ec9eb68b21c13126571994233a7

对同一压缩包的检查：

    tracked files: 80
    archive files: 80
    forbidden entries: []
    entries containing CRLF: []
    app.sh: b'#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexec python3 main.py\n'
    top-level dir: BaizeMcpManageService-e97634a-dirty
    pack.py included: True

V4 的错误输出：

    pack: unknown revision 'nope'

## 6. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| Linux 上解压后运行 `./app.sh` | 本机无 Linux 环境，只验证了行尾为 LF | 首次用压缩包部署时执行一次并回填 |
| tar.gz 格式 | 交付物为 zip，未实现 | 需要时按设计文档 D1 增加 `--format` |

## 7. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-01 | 首次记录 | 待提交（基线 e97634a） |
