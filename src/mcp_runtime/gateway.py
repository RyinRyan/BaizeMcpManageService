"""Resolve dynamic market endpoint paths before entering the stateless MCP transport."""

import asyncio

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount

from src.utils.request_diagnostics import RequestDiagnostics

from . import repository
from .clients import ClientPools


def build_gateway(root: Starlette, context_path: str, clients: ClientPools) -> RequestDiagnostics:
    async def gateway(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["clients"] = clients
            path = scope["path"]
            prefix = scope["root_path"] + "/market/mcp"
            if path == prefix or path.startswith(prefix + "/"):
                endpoint = path[len(prefix) :]
                server_id = await asyncio.to_thread(repository.endpoint_id, endpoint)
                if server_id is None and endpoint.endswith("/"):
                    endpoint = endpoint[:-1]
                    server_id = await asyncio.to_thread(repository.endpoint_id, endpoint)
                if server_id is None:
                    response = JSONResponse(
                        {"error": "Endpoint not configured", "code": 404, "message": "Endpoint is not configured"},
                        status_code=404,
                    )
                    return await response(scope, receive, send)
                scope = {
                    **scope,
                    "path": prefix,
                    "raw_path": prefix.encode(),
                    "state": {**scope.get("state", {}), "endpoint": endpoint, "server_id": server_id},
                }
        await root(scope, receive, send)

    host = Starlette(routes=[Mount(context_path, app=gateway)], lifespan=root.router.lifespan_context)
    return RequestDiagnostics(host)
