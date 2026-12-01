# 需求设计：MCP 客户端与回环上游的代理处理（mcp-loopback-proxy）

| 项 | 内容 |
|---|---|
| 状态 | 已实现，待企业环境补验 |
| 日期 | 2026-12-01（Asia/Shanghai） |
| 基线提交 | 81b12de |
| 关联验证记录 | [../verify/mcp-loopback-proxy.md](../verify/mcp-loopback-proxy.md) |
| 说明 | 集成验收脚本在公司内网 Windows 机器上 MCP 初始化失败的排查结论与修复 |

## 1. 背景与需求

现象：服务连接真实数据库正常启动，REST 用例 `test_invalid_requests` 通过；`test_market_lifecycle` 与 `test_baize_registration` 在 FastMCP Client 初始化阶段报 `MCPError: Server returned an error response`，每次耗时约 13 秒。服务启动时另有两条告警：`Error during get_tasks from provider MarketProvider()/BaizeProvider(): unhandled errors in a TaskGroup (1 sub-exception)`。

| 编号 | 需求 | 验收口径 |
|---|---|---|
| R1 | 找到真正原因，不靠屏蔽异常或跳过初始化解决 | 根因能解释服务日志中「没有任何 `/baize/mcp`、`/market/mcp/...` 访问记录」 |
| R2 | 隐藏在 ExceptionGroup 里的异常能以完整堆栈进入 loguru | 启动不再出现无堆栈的 `get_tasks` 告警；请求内 provider 失败有 `ERROR` 堆栈 |
| R3 | Provider 与 FastMCP 4.2.6 兼容 | 两个 MCP 应用均可 initialize、list_tools、call_tool |
| R4 | REST、工具注册、数据库结构、业务逻辑与测试预期不变 | 契约测试通过，验收脚本断言未改 |
| R5 | 三个集成测试通过 | `tests/integration/market_acceptance.py` 输出 `OK` |

## 2. 目标与非目标

目标：

- 验收脚本、roundtrip 测试访问本机服务时不经过任何代理，与脚本中 REST 客户端一致。
- 服务调用回环地址（127.0.0.0/8、`localhost`、`::1`）的工具上游时不经过代理。
- 请求作用域的 Provider 不在启动期被枚举；请求内失败记录完整堆栈。

非目标：

- 不改变远程上游、Dify、身份服务对环境代理的处理。
- 不新增代理配置项，不改变 FastMCP 对 provider 失败「记录并降级为空」的策略。

## 3. 现状分析（根因）

### 3.1 启动告警：启动期枚举了请求作用域的 Provider

FastMCP 4.2.6 在服务启动时调用每个 provider 的 `get_tasks()`（`fastmcp/server/mixins/lifespan.py` 的 `_validate_task_extension_registered`，用于登记后台任务组件）。基类 `Provider.get_tasks()` 会并行执行 `_list_tools()` 等方法；本项目两个 Provider 的 `_list_tools()` 依赖当前 HTTP 请求（`get_http_request()` 取 endpoint 或身份头），启动期没有请求上下文，`fastmcp/server/dependencies.py:605` 抛出 `RuntimeError: No active HTTP request found.`。`gather` 把它包成 ExceptionGroup，`AggregateProvider._collect_list_results` 只打印 `{result}`，日志因此只剩摘要行。该告警不致命：服务照常启动，请求期 `list_tools` 走 `Provider.list_tools()` → `_list_tools()` 正常。FastMCP 自带的 OpenAPI provider 同样重写 `get_tasks()` 返回空列表。

### 3.2 initialize 失败：请求没有到达服务

证据链：

1. uvicorn 0.55.0 在 `http.response.start` 时写访问日志，仅在客户端已断开（`disconnected`）时跳过；应用抛出未处理异常时还会写 `Exception in ASGI application`。用户的服务日志里 REST 请求逐条可见，却没有一条 `POST /baize/mcp` 或 `POST /market/mcp/...`，也没有 ASGI 异常。
2. mcp 2.3.0 客户端 `mcp/client/streamable_http.py::_handle_post_request`：HTTP 状态 ≥400、非 404、且响应体不是 JSON-RPC 错误时，合成 `ErrorData(code=INTERNAL_ERROR, message="Server returned an error response")`。连接时先发 `server/discover` 探测，失败后回退 `initialize`，两次都得到该错误，即两次都被某个 HTTP 服务以 ≥400 拒绝。
3. `create_mcp_http_client()` 创建 `httpx2.AsyncClient` 时使用默认 `trust_env=True`；httpx2 的 `get_environment_proxies()` 调用 `urllib.request.getproxies()`，在 Windows 上包含系统（注册表）代理，且只认环境变量 `NO_PROXY` 作为例外。公司内网机器的系统代理无法回连开发者本机的 127.0.0.1:8000，等待超时后返回网关错误（对应约 13 秒）。
4. 同一脚本的 REST 客户端显式 `trust_env=False`，所以 REST 正常。

本地用 FastMCP 4.2.6 + mcp 2.3.0 复现：起一个对任何请求都回答 502 的假代理并设置 `HTTP_PROXY`，默认 Client 得到同样的 `MCPError: Server returned an error response`，服务端同样没有访问日志；把 Client 改为 `trust_env=False` 后全部通过。

### 3.3 同一机制的第二个故障点：服务端调用回环上游

`create_app().compile_tool` 用 `httpx2.AsyncClient(base_url=base_url, timeout=30)` 调用工具上游，同样是 `trust_env=True`。验收脚本的上游是脚本临时启动的 127.0.0.1 服务，在配置了系统或环境代理的宿主上会被送往代理，`call_tool` 返回 `ToolError: ... HTTP error 502`。本地复现一致。

### 3.4 Provider 与 FastMCP 4.2.6 的兼容性结论

`_list_tools`、`DifyTool`（`Tool` 子类增加 `app_id`、`upstream_path`）、`Usage` 中间件在 4.2.6 下工作正常；`MarketProvider`、`BaizeProvider` 唯一的不兼容点是启动期 `get_tasks()`。

## 4. 方案设计

| 决策 | 选择 | 理由 | 代价 |
|---|---|---|---|
| D1 `RequestScopedProvider`（`src/mcp_runtime/providers.py`） | `get_tasks()` 返回空，不再在启动期枚举；`list_tools`、`get_tool` 失败时 `logger.exception` 记录完整堆栈后原样抛出 | 与 FastMCP 自带 provider 做法一致；loguru 会打印 ExceptionGroup 内各层叶子异常；FastMCP 降级策略不变 | 请求内 provider 失败会多一条 `ERROR` 日志 |
| D2 回环上游不走代理（`src/mcp_runtime/upstream.py`） | `upstream_client(base_url, timeout)` 以 `trust_env=not is_loopback(base_url)` 创建客户端；`is_loopback` 识别 127.0.0.0/8、`::1`、`localhost`、`*.localhost` | 代理到不了调用方自己的回环地址，经代理只会产生网关错误；远程上游行为不变 | 回环上游不再读取 `SSL_CERT_FILE` 等环境覆盖，TLS 仍用系统信任链 |
| D3 验收脚本与 roundtrip 测试的 MCP 客户端 | `Client(StreamableHttpTransport(url, httpx_client_factory=...))`，工厂创建 `trust_env=False` 的 httpx2 客户端，超时沿用 MCP 默认 30s / 300s | 与同一脚本的 REST 客户端一致；`Client(url)` 没有暴露该参数 | 脚本多一个 10 行的辅助函数 |

`MarketProvider`、`BaizeProvider` 改为继承 `RequestScopedProvider`，`_list_tools` 实现与业务逻辑不变。

## 5. 备选方案与取舍

| 方案 | 结论 |
|---|---|
| 只在机器上设置 `NO_PROXY=127.0.0.1,localhost` | 依赖每台机器的环境，且与「程序不读环境变量」相悖；仅作为 Dify、身份服务受代理影响时的运维兜底写入 README |
| 服务端所有 HTTP 客户端 `trust_env=False` | 会让 `SSL_CERT_FILE`、`REQUESTS_CA_BUNDLE` 等企业 CA 环境覆盖失效，Dify 与身份服务可能依赖；影响面超出本次问题，未采用 |
| `FastMCP(..., provider_error_strategy="raise")` | 把 list 失败从「空列表」改成错误响应，属于对外行为变化，未授权，未采用 |
| 用 httpx2 `mounts` 精确排除回环 | 需要枚举 127.0.0.0/8 的通配模式，效果与 `trust_env=False` 相同，选更简单的后者 |

## 6. 风险、兼容性与回退

| 项 | 说明 |
|---|---|
| 行为变化范围 | 仅回环 `base_url` 的上游不再经代理；非回环上游、Dify、身份服务、REST 不变 |
| 回退 | `compile_tool` 恢复 `httpx2.AsyncClient(base_url=base_url, timeout=30)`；两个 Provider 改回 `Provider`；脚本恢复 `Client(url)`。三处互相独立 |
| 残余风险 | Windows 系统代理对 Dify、身份服务（非回环）调用的影响未改变，联调时如遇同类错误先设置 `NO_PROXY`；FastMCP 对 provider 失败仍降级为空列表，现在会留下 `ERROR` 堆栈 |

## 7. 验证要求

| 编号 | 验证项 |
|---|---|
| V1 | `python -m compileall -q main.py src tests` 无输出 |
| V2 | `python -m unittest discover -s tests -v` 为 `OK`；具备 fastmcp 4.2.6 与 httpx2 时 `tests/test_fastmcp_live.py` 实际执行 |
| V3 | 复现：假代理下默认 Client 失败且无访问日志；修复后 initialize、list_tools、call_tool 通过，启动无 `get_tasks` 告警 |
| V4 | 企业环境：三个集成用例 `OK`，服务日志出现 `/baize/mcp`、`/market/mcp/...` 的 200 访问记录且无启动告警 |

## 8. 变更记录

| 日期 | 内容 | 提交 |
|---|---|---|
| 2026-12-01 | 首次成文：根因、D1–D3 | 待提交（基线 81b12de） |
