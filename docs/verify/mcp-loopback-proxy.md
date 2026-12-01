# 验证记录：MCP 客户端与回环上游的代理处理（mcp-loopback-proxy）

| 项 | 内容 |
|---|---|
| 日期 | 2026-12-01（Asia/Shanghai） |
| 关联设计 | [../design/mcp-loopback-proxy.md](../design/mcp-loopback-proxy.md) |
| 变更范围 | `src/mcp_runtime/providers.py`（新增）、`src/mcp_runtime/upstream.py`（新增）、`src/mcp_runtime/app.py`、`tests/integration/market_acceptance.py`、`tests/test_database_roundtrip.py`、`tests/test_core.py`、`tests/test_fastmcp_live.py` |
| 结论 | 有条件通过：本机在真实 FastMCP 4.2.6 / mcp 2.3.0 依赖下可执行的验证全部通过；真实数据库与内网系统代理下的三个集成用例需在企业环境补验（V5） |

## 1. 验证范围

| 编号 | 要证明的点 |
|---|---|
| V1 | 改动文件语法编译通过 |
| V2 | 单元测试全部通过；`tests/test_fastmcp_live.py` 在 fastmcp 4.2.6 + httpx2 下实际执行而非跳过 |
| V3 | 根因可复现：代理拦截回环请求时默认 FastMCP Client 报 `Server returned an error response` 且服务端没有访问日志；修复后同样的代理环境下两个 MCP 应用均可 initialize、list_tools、call_tool |
| V4 | 启动期不再出现无堆栈的 `get_tasks` 告警；请求内 provider 失败以完整堆栈（含 ExceptionGroup 叶子）写入 loguru |
| V5 | 企业环境：三个集成用例 `OK`，服务日志出现 MCP 访问记录（本记录未执行） |

## 2. 环境

| 项 | 值 |
|---|---|
| 操作系统 / Python | Windows，Python 3.13.3（项目 `.venv`；企业环境为 3.12） |
| 关键依赖版本 | fastmcp 4.2.6、fastmcp-slim 4.2.6、mcp 2.3.0、mcp-types 2.3.0、starlette 1.10.0、fastapi 0.165.0、anyio 4.16.0、uvicorn 0.55.0、httpx 0.29.0、httpx2 2.17.0（企业环境 2.16.2）、loguru 0.8.0、pydantic 2.14.4、SQLAlchemy 2.0.58、fastapi-pagination 0.16.3、psycopg 3.3.9、PyYAML 6.0.4，均取自公共 PyPI |
| 未安装依赖 | `nacos-sdk-python==1.0.0`（仅企业包源提供）；本次验证不经过 Nacos，代码未改动 Nacos 路径 |
| 数据库 / Nacos | 不可用。live 用例与复现脚本把 `repository.market_rows`、`baize_rows`、`record_usage`、`query_subscribe_list` 替换为内存实现；REST 部分未在本机执行 |
| 执行限制 | 前半段在 DSH 沙箱内（workspace-write）：禁止命名管道，loguru `enqueue` 用例报 `PermissionError`；沙箱内创建的 `.venv\Scripts\python.exe` 以低完整性运行，无法在既有的 `src`、`tests` 目录写 `__pycache__`；pip 需要 `NO_PROXY=*` 才能访问 PyPI。随后会话切换为不受限模式，以下结果全部来自不受限模式的重新执行；`compileall` 用全局 Python 3.13.3 执行 |

## 3. 验证项与命令

| 编号 | 验证项 | 命令 / 步骤 | 预期 |
|---|---|---|---|
| V1 | 语法 | `python -m compileall -q main.py src tests` | 无输出，退出码 0 |
| V2-a | 单元测试 | `.venv\Scripts\python.exe -m unittest discover -s tests -v` | `OK`，仅 `test_database_roundtrip` 跳过 |
| V2-b | live 用例 | 同上，检查 `test_fastmcp_live` 的 5 个用例均为 `ok` | 不出现 `skipped 'requires FastMCP 4.2.6 + httpx2'` |
| V3-a | 修复前复现 | 临时脚本（不入库）：真实 `create_app()` + uvicorn，数据库用内存替身；启动一个对任何请求回答 502 的假代理并设置 `HTTP_PROXY`；用默认 `Client(url)` 连接 `/baize/mcp`、`/market/mcp/<endpoint>` | `MCPError: Server returned an error response`；uvicorn 无 `POST /baize/mcp`、`POST /market/mcp/...` 访问日志 |
| V3-b | 只修客户端 | 同 V3-a，MCP Client 改为 `trust_env=False`，服务端未修 | `initialize`、`list_tools` 通过；`call_tool` 报 `ToolError: ... HTTP error 502`（服务端调用回环上游也经过代理） |
| V3-c | 修复后 | 同 V3-a，使用修复后的服务端与验收脚本同款客户端 | 6 步全部通过，假代理收到 0 个请求 |
| V4-a | 启动期叶子异常 | 修复前用 loguru 打印 `Provider.get_tasks()` 捕获的 ExceptionGroup | 显示 `RuntimeError: No active HTTP request found.` |
| V4-b | 修复后启动日志 | 观察 V3-c 的启动日志与 `test_startup_does_not_list_request_scoped_tools` | 无 `get_tasks` 告警 |
| V4-c | 请求内失败日志 | `test_listing_failure_is_logged_with_its_leaf_traceback` | loguru 捕获的 `ERROR` 含 `LookupError: database unavailable` |
| V5 | 企业环境集成验收 | 启动服务后执行 `.\.venv\Scripts\python.exe tests/integration/market_acceptance.py --base-url http://127.0.0.1:8000`，对照服务日志 | `Ran 3 tests ... OK`；日志出现 `/baize/mcp`、`/market/mcp/...` 的 200 访问记录，无启动告警 |

## 4. 结果

| 编号 | 结果 | 说明 |
|---|---|---|
| V1 | 通过 | 无输出，退出码 0 |
| V2-a | 通过 | `Ran 43 tests in 4.057s`，`OK (skipped=1)`。跳过项：`test_database_roundtrip`（需一次性 PostgreSQL 与 `testing.database_roundtrip: true`）。沙箱内为 41 通过、1 error、1 跳过（error 为 `test_default_sink_queues_writes`，命名管道限制），与 logging-loguru 记录一致 |
| V2-b | 通过 | `test_generated_tool_calls_upstream`、`test_mcp_apps_initialize_while_a_proxy_intercepts_loopback`、`test_startup_does_not_list_request_scoped_tools`、`test_listing_failure_is_logged_with_its_leaf_traceback`、`test_loopback_upstream_client_ignores_environment_proxy` 均为 `ok`；`test_core.test_loopback_detection` 通过 |
| V3-a | 通过 | 与企业环境现象一致：`Server returned an error response`，服务端没有任何 MCP 访问日志 |
| V3-b | 通过 | 证明服务端 `compile_tool` 的上游客户端存在同一问题 |
| V3-c | 通过 | 6/6 步通过；新增 live 用例在 unittest 中固定了该场景 |
| V4-a | 通过 | 叶子异常为 `RuntimeError: No active HTTP request found.` |
| V4-b | 通过 | 修复后启动日志无 `get_tasks` 告警；`assertNoLogs` 断言通过 |
| V4-c | 通过 | 捕获行含 `Probe: listing tools failed` 与 `LookupError: database unavailable` |
| V5 | 未执行 | 本机无数据库与内网代理，见第 9 节 |

## 5. 功能模块覆盖

| 功能模块 | 执行的验证（命令 / 用例） | 结果 | 未执行的原因与补验计划 |
|---|---|---|---|
| 市场 MCP | V2-b `test_fastmcp_live`（真实 FastMCP 4.2.6 下编译、initialize、list_tools、call_tool，含 502 假代理环境）；V3 复现脚本 6 步 | 通过 | — |
| 白泽 MCP | V2-b live 用例：匿名 list_tools 为空、订阅用户 list_tools 含注册工具；V4 启动期 `get_tasks` | 通过 | `call_tool` 到真实 Dify 未执行（没有 Dify 与身份服务），按 tests/integration/README.md 末段另行联调 |
| 日志 | `test_listing_failure_is_logged_with_its_leaf_traceback`、`test_startup_does_not_list_request_scoped_tools` | 通过 | — |
| 配置、管理 API、数据库、OpenAPI 编译 | 回归：V2-a 全量 unittest（`test_config`、`test_management_contract`、`test_core`、`test_publication`） | 通过 | REST 与数据库代码未改动；真实 PostgreSQL 读写未在本机执行，随 V5 补验 |
| 打包 | — | 未执行 | 当时还没有 pack.py，见 pack-script 记录 |
| 文档 | README、AGENTS.md、tests/integration/README.md、设计记录与本记录 | 已同步 | — |

## 6. 集成用例结果

| 用例 | 结果 | 脚本输出摘录 |
|---|---|---|
| test_market_lifecycle | 未执行 | 本机无数据库与内网代理。用户已于 2026-12-01 在内网确认修复生效，脚本输出待回填（V5） |
| test_invalid_requests | 未执行 | 同上；修复前该用例在企业环境已通过（`ok`） |
| test_baize_registration | 未执行 | 同上 |
| test_database_roundtrip | 跳过 | `skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'` |

## 7. 失败与修复迭代

| 轮次 | 失败现象 | 根因 | 修复 | 重跑结果 |
|---|---|---|---|---|
| 1 | 集成用例在 MCP initialize 阶段报 `Server returned an error response`，服务端没有访问日志；启动期两条 `get_tasks` 告警 | 验收脚本的 MCP Client 读取系统代理；服务端上游客户端同样走代理；Provider 在启动期被枚举 | 第 4 节 D1–D3 | V3-c 6/6 通过，启动无告警；用户内网确认 |
| 2 | 新增 provider 用例 `NameError: name 'Tool' is not defined` | `providers.py` 的类型标注在定义期求值，`Tool` 只在 `TYPE_CHECKING` 下导入 | 加 `from __future__ import annotations` | 通过 |
| 3 | `test_loopback_upstream_client_ignores_environment_proxy` 断言 `all://` 不存在 | httpx2 环境代理的挂载键是 `http://`、`https://`，`NO_PROXY` 条目也会生成挂载 | 改为断言 `http://`、`https://` 存在、回环客户端无挂载 | 通过 |
| 4 | 用例输出中偶现 `OSError: [WinError 10038]` | 测试清理先关闭了临时 HTTP 服务的套接字，`serve_forever` 线程随后在已关闭的套接字上 select | 清理函数改为先 `shutdown()` 再 `server_close()` | 连续 3 次全量运行无该输出 |

## 8. 证据

V3-a（修复前，假代理 502，默认 Client）：

    [harness] proxy env -> 127.0.0.1:56079 (answers 502 after 0.5s)
    [step] baize anonymous list_tools: FAIL MCPError: Server returned an error response (1.0s)
    [step] market bound list+call: FAIL MCPError: Server returned an error response (1.0s)
    [step] market unbound list_tools: FAIL MCPError: Server returned an error response (1.0s)
    [step] market rebound list_tools: FAIL MCPError: Server returned an error response (1.0s)
    [step] market deleted -> GET 404: OK 404 (0.0s)
    [harness] upstream hits: []

同一轮 uvicorn 日志只有脚本自己用 `trust_env=False` 的 httpx 客户端发出的一行 `GET /market/mcp/it_repro HTTP/1.1" 404`，没有任何 `POST /baize/mcp`、`POST /market/mcp/...`。

V3-b（只修客户端）：

    [step] baize anonymous list_tools: OK [] (0.1s)
    [step] market bound list+call: FAIL ToolError: Error calling tool 'it_repro': HTTP error 502: Bad Gateway (0.7s)
    [harness] upstream hits: []

V3-c（修复后，同样的假代理）：

    2026-12-01 12:30:39,894 INFO uvicorn.access:send:473 - 127.0.0.1:58590 - "POST /baize/mcp HTTP/1.1" 200
    2026-12-01 12:30:39,916 INFO uvicorn.access:send:473 - 127.0.0.1:58596 - "POST /market/mcp/it_repro HTTP/1.1" 200
    [harness] proxy env -> 127.0.0.1:58587 (answers 502 after 0.5s)
    [step] baize anonymous list_tools: OK [] (0.1s)
    [step] baize subscribed list_tools: OK [('it_repro', ['city'])] (0.0s)
    [step] market bound list+call: OK (['it_repro'], False, '{"ok":true}') (0.2s)
    [step] market unbound list_tools: OK [] (0.0s)
    [step] market rebound list_tools: OK ['it_repro'] (0.0s)
    [step] market deleted -> GET 404: OK 404 (0.0s)
    [harness] upstream hits: ['/it_repro']
    [harness] 6/6 steps OK

V4-a（修复前启动告警背后的异常，loguru 打印）：

    [reveal] get_tasks leaf exception for MarketProvider: RuntimeError:No active HTTP request found.
      File ".../fastmcp/server/providers/base.py", line 613, in get_tasks
      File ".../fastmcp/utilities/async_utils.py", line 103, in gather
      ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
        File ".../fastmcp/server/dependencies.py", line 605, in get_http_request
          raise RuntimeError("No active HTTP request found.")
    [reveal] get_tasks leaf exception for BaizeProvider: RuntimeError:No active HTTP request found.

V2-a 的跳过原因：

    skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'

## 9. 遗留与后续验证

| 事项 | 原因 | 计划 |
|---|---|---|
| V5 三个集成用例（真实 PostgreSQL、Nacos、内网系统代理） | 本机无数据库，也无法复现公司代理 | 在企业机器重启服务后执行 `tests/integration/market_acceptance.py`，把输出与服务日志附到本记录；预期 `OK`，日志出现 MCP 访问记录且无 `get_tasks` 告警 |
| 白泽真实 Dify、身份服务调用与系统代理 | 本次只处理回环地址；Dify 与身份服务是非回环地址，仍按环境代理规则处理 | 联调若出现同类 `502`/超时，为服务进程设置 `NO_PROXY=<Dify 与身份服务域名>`；是否把回环规则扩展到这些调用由负责人决定 |
| `httpx2` 版本差异 | 本机 2.17.0，企业环境 2.16.2 | V5 时顺带确认 `tests/test_fastmcp_live.py` 在 2.16.2 下同样执行 |
| Docker 镜像 | `requirements.txt` 与 Dockerfile 未改动 | 不需要重新构建 |

## 10. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-01 | 首次记录 | e97634a（基线 81b12de） |
| 2026-12-01 | 按 AGENTS.md 新要求补充功能模块覆盖、集成用例结果与失败迭代记录 | 待提交 |
