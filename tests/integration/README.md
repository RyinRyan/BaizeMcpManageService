# Baize 服务集成验收

在 Windows 本机启动项目的测试实例，确认它使用测试数据库且六张业务表已创建。脚本通过 HTTP 访问运行中的进程，因此覆盖了该进程实际读取的 Nacos 配置、数据库登录、事务和路由。无需启用 testing.database_roundtrip，也不会执行建表或清表。请在服务所在机器运行，市场工具会回调脚本临时启动的 127.0.0.1 HTTP 服务。

从项目根目录启动服务后，在第二个 PowerShell 窗口执行：

```powershell
.\.venv\Scripts\python.exe tests/integration/market_acceptance.py --base-url http://127.0.0.1:8000/baize-mcp-manage
```

自定义上下文根时，将 `--base-url` 末尾的 `/baize-mcp-manage` 替换为实际值。下文接口路径均相对于此基址。

如果单独下载脚本，把命令中的 tests/integration/market_acceptance.py 换成下载文件路径。解释器使用服务的虚拟环境。每次执行使用新的工具名、作者、endpoint 和应用 ID。成功或断言失败后按 server、工具的顺序清理当前运行创建的资源。服务自身产生的访问统计会保留。强制终止进程时，可根据输出的资源 ID 清理。

| 用例 | 调用及验收标准 |
|---|---|
| test_market_lifecycle | POST /api_mkt/tool 导入 OpenAPI JSON，按 ID 查询工具，按作者和名称分页查询。校验工具名、路径、ID 与总数。同名不同路径再次导入返回 400「MCP工具名称“{name}”已存在，请更换名称后重试」。 |
| 同一流程：创建虚拟服务 | POST /api_mkt/servers 绑定工具，GET 列表和详情。校验 tools_count、分页 ID 和 tools 绑定。 |
| 同一流程：执行与更新 | FastMCP Client 向 /market/mcp/{endpoint} 发起 list_tools 和 call_tool。本地上游记录首次路径。非作者 PUT 工具返回 403，作者提交单 operation 的新版 OpenAPI 返回 201，ID 保留，再次调用命中新路径 /v2。 |
| 同一流程：更新和下线 | PUT 更新服务描述并解绑，详情和 MCP 清单均为空。重新绑定后删除 server，详情和 MCP 入口返回 404，工具仍可读取。删除工具后详情返回 404，分页过滤结果为空。 |
| test_invalid_requests | 错误 OpenAPI 版本和非法工具 UUID 返回 422。创建服务引用不存在的工具 UUID 返回 400。 |
| test_baize_registration | POST /bz_router/tool 注册工作流，重复注册返回 409「[duplicate name] MCP工具名称“{name}”已存在，请更换名称后重试」。匿名访问 /baize/mcp 没有可见工具。DELETE 按 app_id 注销，再次注销返回 404。 |

只重跑某条流程可在命令末尾添加 Acceptance.test_market_lifecycle、Acceptance.test_invalid_requests 或 Acceptance.test_baize_registration。脚本逐步打印方法、路径、HTTP 状态。全部成功以 unittest 的 OK 和进程退出码 0 为准。遇到 500 时对照服务窗口同一请求的异常。

脚本访问本机服务的 REST 与 MCP 客户端均忽略 HTTP(S)_PROXY、NO_PROXY 和 Windows 系统代理，服务调用回环地址的工具上游同样不经过代理，因此在配置了公司代理的开发机上也能直接运行。如果 MCP 阶段报 Server returned an error response 且服务窗口没有对应的 POST /baize/mcp 或 POST /market/mcp/... 访问记录，说明请求没有到达服务，先检查脚本与服务的 base-url、端口是否一致；Dify、身份服务等非回环地址仍按环境代理处理，联调失败时为服务进程设置 NO_PROXY。

白泽真实 Dify 调用需要另行联调。使用已订阅测试应用的测试用户，携带 x-user-id 和 x-app-id 连接 /baize/mcp，核对 list_tools 含预期工具，再用测试输入执行 call_tool。chat-messages 检查回答，workflows/run 检查工作流输出。这一步会执行真实应用，由所配身份服务和 Dify 环境决定结果。
