# 验证记录：同名 MCP 工具的创建校验与统一错误信息

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-02（Asia/Shanghai） |
| 关联设计 | docs/design/duplicate-tool-name.md |
| 变更范围 | 基于 59befe9；`src/mcp_management/services/tool_service.py`、`src/mcp_management/services/baizeagents_service.py`、`src/mcp_management/schemas/tool.py`、`src/database/mapper/tool_mapper.py`、`tests/test_tool_names.py`（新增）、`tests/integration/market_acceptance.py`，以及 README、user-guide、契约比对与索引文档 |
| 结论 | 有条件通过：本机 69 项 `OK (skipped=1)`；真实数据库下的集成验收与冒烟待补验 |

## 1. 验证范围

1. `POST /api_mkt/tool` 新增工具与已有工具同名时返回 400，`message` 为「[duplicate name] MCP工具名称已存在，请更换名称后重试」（b0845e0 时为不带前缀的文案，前缀为后续追加），且不写入同名记录。
2. 通过导入改名、`PUT /api_mkt/tool/{tool_id}` 改名到已有名称时同样被拒绝（400 / 409）。
3. 同一作者、同一地址（base_url、path、method）的重新导入仍更新原工具，不报重名。
4. `POST /bz_router/tool` 重复 operationId 返回 409 与同一文案。
5. HTTP 响应体为 `BaseResponse` 结构，文案出现在 `message` 字段。
6. 其余模块不受影响：语法检查与全部单元测试通过。

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows / Python 3.13.3（项目虚拟环境 `.venv`） |
| 关键依赖版本 | fastmcp 4.2.6、httpx2 2.17.0、fastapi 0.165.0、sqlalchemy 2.0.58、pydantic 2.14.4、loguru 0.8.0、uvicorn 0.55.0、anyio 4.16.0、psycopg 3.3.9 |
| 数据库 / Nacos | 不可用：config.yaml 指向占位 Nacos 地址。服务层用例使用 SQLite 内存库（同一套 mapper 与模型）；`test_database_roundtrip` 与集成验收脚本未执行 |
| 执行限制 | 前半程在 DSH 受限沙箱中执行（命名管道被禁止、Python 在临时目录与 `__pycache__` 下创建文件被拒绝）；取得完全权限后完整重跑单元测试 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 基线复现 | 临时脚本：真实 `ToolService` + SQLite 内存库 + 真实 FastMCP 编译，同名不同路径导入两次 | 改动前第二次返回 201 并写入两行同名记录 |
| V2 | 语法 | `python -m compileall -q main.py pack.py src tests`（沙箱内加 `PYTHONPYCACHEPREFIX=.tmp/pycache`） | 无输出 |
| V3 | 新增用例 | `python -m unittest tests.test_tool_names -v` | 7 项通过 |
| V4 | 修复后复现 | 同 V1 | 第二次返回 `HTTP 400: MCP工具名称已存在，请更换名称后重试`，表中仍只有一行 |
| V5 | 全量单元测试 | `python -m unittest discover -s tests -v`（完全权限） | `OK` |
| V6 | 集成验收 | `python tests/integration/market_acceptance.py --base-url http://127.0.0.1:8000` | 未执行 |
| V7 | 冒烟 | `python main.py` 后访问 `/docs` | 未执行 |
| V8 | 文案增加 `[duplicate name] ` 前缀后重跑 | V2、V3、V5 同样的命令 | 无输出；7 项与全量均 `OK`，HTTP 响应体 `message` 以 `[duplicate name] ` 开头 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | 基线行为与设计文档第 1 节一致：同名不同路径 201，`t_mcp_tool` 出现 `('listOrders', '/orders')`、`('listOrders', '/v2/orders')` 两行 |
| V2 | 通过 | 沙箱内 `PYTHONPYCACHEPREFIX` 重定向后无输出、退出码 0；沙箱内直接执行时因无法写入既有 `__pycache__` 报 `PermissionError`，均为写字节码缓存失败，无语法错误 |
| V3 | 通过 | `Ran 7 tests in 0.753s` / `OK` |
| V4 | 通过 | 同名不同路径：`HTTP 400: MCP工具名称已存在，请更换名称后重试`，表中只有 `('listOrders', '/orders')`；同地址重新导入仍为 201 且只有一行 |
| V5 | 通过 | `Ran 69 tests in 7.647s` / `OK (skipped=1)`，跳过项为 `test_database_roundtrip` |
| V6 | 未执行 | 没有可用的数据库与 Nacos，见第 9 节 |
| V7 | 未执行 | 同上 |
| V8 | 通过 | `compileall` 无输出、退出码 0；`Ran 7 tests in 0.738s` / `OK`；`Ran 69 tests in 7.896s` / `OK (skipped=1)`。`test_http_response_carries_duplicate_name_message` 断言的 `message` 为 `[duplicate name] MCP工具名称已存在，请更换名称后重试`（见第 8 节） |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 配置 | `tests/test_config.py`（16 项） | 通过 | — |
| 日志 | `tests/test_logging.py`（14 项，含请求诊断 3 项） | 通过（完全权限下） | 沙箱内 `test_default_sink_queues_writes` 因命名管道被禁止报错，请求诊断用例在 `mkdtemp` 目录内写文件挂起；完全权限下全部通过 |
| 管理 API | `tests/test_tool_names.py` 7 项（新增、改名、PUT 改名、同地址重新导入、白泽重复注册、HTTP 响应体）；`tests/test_management_contract.py` 2 项 | 通过 | 集成验收脚本的同名断言待真实数据库补验 |
| 数据库 | `tests/test_tool_names.py` 通过 SQLite 内存库执行 mapper 与模型；`test_database_roundtrip` | 通过 / 跳过 | `test_database_roundtrip` 需要 `testing.database_roundtrip: true` 与一次性 PostgreSQL，本机没有；计划在测试库上开启开关后执行 |
| 市场 MCP | `tests/test_fastmcp_live.py` 6 项（真实 FastMCP 编译、发现、调用、代理拦截） | 通过 | `call_tool` 到真实上游未执行，按 tests/integration/README.md 另行联调 |
| 白泽 MCP | `tests/test_fastmcp_live.py` 中 `/baize/mcp` 匿名与订阅发现；`tests/test_publication.py` 的 `test_baize_schema` | 通过 | 真实 Dify 调用未执行，需测试应用与订阅用户 |
| OpenAPI 编译与 Dify 流 | `tests/test_core.py` 9 项、`tests/test_publication.py` 5 项、V1/V4 的真实 `compile_import` | 通过 | — |
| 打包 | `tests/test_pack.py` 5 项 | 通过（完全权限下） | 沙箱内因临时目录权限报错；完全权限下全部通过 |
| 文档 | README 入口与行为表、user-guide 第 4/8/9 节、契约比对表、设计与验证索引 | 已更新 | — |

## 6. 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 本机无可用数据库与 Nacos，服务无法启动。本次在脚本中新增了「同名不同路径再次导入返回 400 与统一文案」的断言，计划在连接测试库的服务上执行 `Acceptance.test_market_lifecycle` 补验 |
| test_invalid_requests | 未执行 | 同上 |
| test_baize_registration | 未执行 | 同上。脚本中新增了重复注册返回 409 与统一文案的断言，计划在测试库上补验 |
| test_database_roundtrip | 跳过 | `test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | 沙箱内 `compileall` 对 14 个文件报 `PermissionError`，无法在既有 `__pycache__` 下写 `.pyc` | 沙箱拒绝 Python 进程在工作区子目录创建文件；与代码无关 | 设置 `PYTHONPYCACHEPREFIX` 把字节码缓存写到可写目录后执行 | 无输出，退出码 0 |
| 2 | 沙箱内全量测试：`LoggingTests.test_default_sink_queues_writes` 报错，`PackTests` 5 项报错，`RequestDiagnosticsTests` 两项挂起 | 命名管道被沙箱禁止（loguru `enqueue=True` 使用 `multiprocessing.SimpleQueue`）；Python 3.13 的 `mkdtemp` 以 0o700 建目录，沙箱令牌无法在其中创建文件 | 取得完全权限后重跑全量测试 | `Ran 69 tests` / `OK (skipped=1)` |
| 3 | 首个临时复现脚本直接调用服务方法报 `NoEventLoopError` | 服务通过 `from_thread.run` 调用编译，必须在 anyio 工作线程内执行 | 复现脚本与新增用例改为 `anyio.to_thread.run_sync` 调用 | 复现与用例均正常执行 |

代码本身没有出现用例失败后的修复迭代：新增 7 项用例首次执行即通过。

## 8. 证据

- V1（基线，真实 FastMCP 编译）：

      [same name + different path] second import -> 201 names=['listOrders'] (NO ERROR)
      [same name + different path] rows in t_mcp_tool: [('listOrders', '/orders'), ('listOrders', '/v2/orders')]

- V4（修复后，同一脚本）：

      [same name + different path] HTTP 400: MCP工具名称已存在，请更换名称后重试
      [same name + different path] rows in t_mcp_tool: [('listOrders', '/orders')]
      [same name + same path] second import -> 201 names=['listOrders'] (NO ERROR)
      [same name + same path] rows in t_mcp_tool: [('listOrders', '/orders')]

- V3（新增用例）：

      test_baize_registration_rejects_name_already_registered ... ok
      test_http_response_carries_duplicate_name_message ... ok
      test_import_re_imports_same_tool_by_address ... ok
      test_import_rejects_name_already_used_by_another_address ... ok
      test_import_rejects_name_owned_by_another_author ... ok
      test_import_rejects_rename_onto_existing_name ... ok
      test_update_rejects_rename_onto_existing_name ... ok
      ----------------------------------------------------------------------
      Ran 7 tests in 0.753s

      OK

- V5（完全权限下全量）：

      Ran 69 tests in 7.647s

      OK (skipped=1)

- HTTP 响应体（`test_http_response_carries_duplicate_name_message` 断言；b0845e0 时为不带前缀的文案，增加前缀后重跑 V8 得到以下结果）：

      POST /api_mkt/tool      -> {"code": 400, "message": "[duplicate name] MCP工具名称已存在，请更换名称后重试", "data": null}
      POST /bz_router/tool    -> {"code": 409, "message": "[duplicate name] MCP工具名称已存在，请更换名称后重试", "data": null}

- V8（增加前缀后重跑）：

      Ran 7 tests in 0.738s

      OK

      Ran 69 tests in 7.896s

      OK (skipped=1)

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| 集成验收三个用例与冒烟 | 本机没有可用数据库与 Nacos | 在配置了测试库的环境启动服务，执行 `python tests/integration/market_acceptance.py --base-url http://127.0.0.1:8000`，核对 `test_market_lifecycle` 与 `test_baize_registration` 新增的文案断言；访问 `/docs` 返回 200 并检查 stderr 日志格式 |
| `test_database_roundtrip` | 需要一次性 PostgreSQL | 把 config.yaml 指向测试库并设置 `testing.database_roundtrip: true` 后执行，用完关闭 |
| 历史同名数据 | 校验按名称查重，不清理既有重复 | 上线前执行 `SELECT name, COUNT(*) FROM t_mcp_tool GROUP BY name HAVING COUNT(*) > 1`，如有重复先确认保留哪一条 |
| 同地址重新导入未校验同名 | 保留「重新导入即更新」流程 | 若历史数据中另有同名行，重新导入仍会成功，不会新增重复也不会修复 |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-02 | 创建、改名、白泽注册拒绝同名工具并统一文案；新增 7 项用例与验证记录 | b0845e0 |
| 2026-12-02 | 文案前增加 `[duplicate name] ` 前缀；重跑 V2、V3、V5 并记录为 V8 | 待提交 |
