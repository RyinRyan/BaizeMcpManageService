# 需求设计：源码打包脚本 pack.py（pack-script）

| 项 | 内容 |
|---|---|
| 状态 | 已实现 |
| 日期 | 2026-12-01（Asia/Shanghai） |
| 基线提交 | e97634a |
| 关联验证记录 | [../verify/pack-script.md](../verify/pack-script.md) |

## 1. 背景与需求

README 约定「解压目录可独立安装」，交付物是一个源码压缩包。开发目录里同时存在虚拟环境 `.venv`、`__pycache__`、`dist`、`.env*` 等本机产物，手工压缩容易把它们一起带走，也容易漏掉文件。

| 编号 | 需求 | 验收口径 |
|---|---|---|
| R1 | 压缩包内容 = git 跟踪的文件 | 未跟踪、被忽略的文件不出现；已跟踪文件的当前内容（含未提交修改）出现 |
| R2 | 与打包机无关 | 在 `core.autocrlf=true` 的 Windows 机器上打包，解压到 Linux 后 `./app.sh` 可执行 |
| R3 | 可追溯 | 文件名与报告能说明来源版本，附 SHA-256 |
| R4 | 不改变仓库 | 脚本不修改工作区、索引或 stash 列表 |

## 2. 目标与非目标

目标：一条命令 `python pack.py` 生成 `dist/<仓库>-<时间戳>.zip`，只含跟踪文件，文件直接位于压缩包根目录，行尾为仓库存储内容。

非目标：不做增量包、不签名、不生成安装器；不按目录裁剪 tests/docs（需要时用 `.gitattributes` 的 `export-ignore`，`git archive` 原生支持）。

## 3. 现状分析

- 仓库无 `.gitattributes`，Windows 检出时 `i/lf w/crlf`，包括 `app.sh`；直接压缩工作区会得到 CRLF 的 shell 脚本，Linux 下报 `/bin/sh^M`。
- `git archive` 会按检出规则转换行尾，受打包机 `core.autocrlf`（本机来自系统级 gitconfig）影响，本身也不满足 R2。
- `git archive HEAD` 只含已提交内容，不满足 R1 中「含未提交修改」的部分。

## 4. 方案设计

| 决策 | 选择 | 理由 | 代价 |
|---|---|---|---|
| D1 内容来源 | 默认用 `git stash create` 生成一次性的工作区快照提交，再 `git archive` 它；快照为空或其树等于 HEAD 的树时归档 HEAD。`--rev` 直接归档指定提交或标签 | `git stash create` 不改变工作区内容与 stash 列表（和 `git status` 一样会短暂持有 index.lock 刷新索引），却精确给出「跟踪文件的当前内容」：已暂存的新文件在，未跟踪与被忽略的不在，已删除的不在 | 工作区有修改时需要 git 提交身份（`user.name`/`user.email`）与 `.git` 的写权限 |
| D2 行尾 | 归档命令加 `-c core.autocrlf=false -c core.eol=lf` | 让包里是仓库存储的内容，而不是打包机会检出的内容；仓库将来若用 `.gitattributes` 指定 `eol=crlf` 仍会被尊重 | 行为与「在打包机上 checkout 出来再压缩」不同，README 需说明 |
| D3 命名 | `dist/<目录名>-<北京时间 YYYYMMDDHHMMSS>.zip`；文件直接位于压缩包根目录，不再包一层目录（需要时 `--prefix NAME/` 可选） | 解压得到的就是代码本身，交付物不带多余的包裹目录；通过打包报告中的版本和修订信息追溯 | 目录名里的非法文件名字符替换为 `-`；同一秒重复打包会覆盖同名文件；解压前先建目标目录 |
| D4 输出 | 报告路径、版本、来源提交、文件数与体积、SHA-256；工作区模式下列出被排除的未跟踪文件 | 未跟踪文件被排除是设计行为，但忘记 `git add` 时需要提示 | 多一行输出 |
| D5 实现 | 仅标准库（`subprocess`、`zipfile`、`argparse`），不依赖 loguru | 任何装有 git 与 Python 的机器都能运行，不要求先安装 requirements | 不接入服务的统一日志，用 stdout 输出报告 |

相对输出路径以仓库根目录为基准，而不是当前目录，便于从子目录调用。

## 5. 备选方案与取舍

| 方案 | 结论 |
|---|---|
| `git ls-files` + `zipfile` 逐个读取工作区文件 | 需要自行处理行尾、二进制判定、缺失文件、`export-ignore`；改为让 git 完成内容与属性处理 |
| 直接 `git archive HEAD` | 不含未提交修改；且受 `core.autocrlf` 影响 |
| tar.gz | 需要时可在 D1 之上增加 `--format`，当前交付物是 zip，未实现 |

## 6. 风险、兼容性与回退

| 项 | 说明 |
|---|---|
| 未提交修改会进入默认包 | 文件名带 `-dirty`、报告标明「plus uncommitted changes」；需要干净包时用 `--rev <tag>` |
| 冲突状态 | 存在未合并路径时 `git stash create` 失败，脚本原样输出 git 的错误信息 |
| 回退 | 删除 `pack.py`、`tests/test_pack.py` 与本文档即可，服务代码不受影响 |

## 7. 验证要求

| 编号 | 验证项 |
|---|---|
| V1 | `python -m compileall -q main.py src tests pack.py` 无输出 |
| V2 | `python -m unittest discover -s tests -v` 为 `OK`，`tests/test_pack.py` 在临时仓库中覆盖 R1–R4 |
| V3 | 真实仓库：生成的包不含 `.venv`、`__pycache__`、`dist`，`app.sh` 为 LF，文件数等于 `git ls-files` 的数量 |

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-01 | 首次成文 | 0b92a2d（基线 e97634a） |
| 2026-12-01 | 默认不再包一层目录，文件直接位于压缩包根目录；`--prefix` 改为可选 | 待提交 |
