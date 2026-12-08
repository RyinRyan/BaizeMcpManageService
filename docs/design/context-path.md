# 服务上下文根

2026-12-07，工作区基线 06d48ef。

网关将包含服务上下文根的完整请求路径转发给服务。服务在本地 config.yaml 的 server.context_path 下挂载整个 ASGI 应用，默认 /baize-mcp-manage。修改后重启。即使配置项省略，也使用非空默认值。上下文根可分多级，不注册无前缀的兼容入口。

统一挂载让 REST、Swagger UI、ReDoc、OpenAPI 和两套 MCP 共享同一个边界。仅设置 FastAPI 的 root_path 无法保证拒绝无前缀的请求。市场 MCP 解析时分离挂载路径和 endpoint；数据库仍保存原 endpoint，上游 URL 和工具规范不变。进程启动和关闭继续驱动原有管理与 MCP 生命周期。

宿主只转发请求和生命周期消息，不承载业务状态。Starlette 调用生命周期时把最外层的宿主应用作为 app 传入，而管理路由里的 request.app 是内部的 FastAPI 应用，两者的 state 互不相通。生命周期中供路由读取的状态（如 Textwise 作者目录）必须写在内部 FastAPI 应用上；test_author_directory_reaches_management_routes_after_startup 按真实启动流程回归这一点。

发布时同步更新网关转发规则、探针和客户端基址。恢复旧路径需要回退服务版本和网关配置，无须迁移数据库。
