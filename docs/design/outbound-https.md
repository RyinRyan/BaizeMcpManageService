# 出站 HTTPS

基线 d32b28a。按目标 URL 的完整主机名匹配研发域及回环地址，共享宿主机 TLS 上下文并直连。其他目标保留 HTTP 库已有的代理与 CA 配置。客户端继续由对应业务管理生命周期与超时。

统一客户端入口位于 src/utils/outbound.py。同步业务使用 sync_client，异步业务使用 async_client，FastMCP 工具通过 upstream_client 获取兼容客户端。业务按原生命周期关闭客户端。
