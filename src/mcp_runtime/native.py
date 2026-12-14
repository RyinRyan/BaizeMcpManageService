"""Isolate the FastMCP 4.2.6 OpenAPITool client binding behind one version-specific adapter."""

from contextvars import ContextVar

import httpx2
from fastmcp.server.providers.openapi.components import OpenAPITool
from fastmcp.tools import Tool, ToolResult

_headers: ContextVar[dict | None] = ContextVar("managed_headers", default=None)


async def inject_headers(request: httpx2.Request) -> None:
    headers = _headers.get()
    if headers:
        request.headers.update(headers)


async def invoke_native(native: Tool, client: httpx2.AsyncClient, headers: dict, arguments: dict) -> ToolResult:
    if not isinstance(native, OpenAPITool):
        raise RuntimeError("Incompatible FastMCP OpenAPI client binding")
    tool = native.model_copy()
    tool._client = client
    hooks = client.event_hooks["request"]
    if inject_headers not in hooks:
        hooks.append(inject_headers)
    token = _headers.set(headers)
    try:
        return await tool.run(arguments)
    finally:
        _headers.reset(token)
