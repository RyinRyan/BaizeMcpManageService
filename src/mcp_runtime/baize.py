"""Discover subscribed Baize tools and execute Dify requests using current credentials."""

import asyncio
import json
from copy import deepcopy
from typing import Any

from fastmcp.server.dependencies import get_context, get_http_request
from fastmcp.tools import Tool, ToolResult
from jsonschema import validate

from src.config.settings import required
from src.tool_definition.model import check_refs

from . import repository
from .dify import consume
from .identity import app_key as query_app_key
from .identity import pools
from .identity import subscribed as query_subscribe_list
from .providers import RequestScopedProvider

RESERVED = {"user", "authorization", "response_mode"}


def identity() -> tuple[str, str]:
    headers = get_http_request().headers
    return headers.get("x-user-id", ""), headers.get("x-app-id", "")


class DifyTool(Tool):
    app_id: str
    upstream_path: str

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        user, app = identity()
        if not user or not app or self.app_id not in await query_subscribe_list(user, app):
            raise ValueError("application subscription required")
        if any(key.lower() in RESERVED for key in arguments):
            raise ValueError("reserved argument")
        validate(arguments, self.parameters)
        key = await query_app_key(self.app_id, user, app)
        if not key:
            raise ValueError("application credential unavailable")
        url = required("mcp", "baizeagent", "url").rstrip("/") + self.upstream_path
        ctx = get_context()

        async def notify(item):
            await ctx.report_progress(progress=1, total=1)
            await ctx.info(json.dumps([{"from": "dify"}, item], ensure_ascii=False))

        async with pools().borrow("dify", url, 60) as client:
            async with client.stream(
                "POST",
                url,
                headers={"Authorization": "Bearer " + key},
                json={**arguments, "user": user, "response_mode": "streaming"},
            ) as response:
                response.raise_for_status()
                result = await consume(response.aiter_lines(), self.upstream_path == "/chat-messages", notify)
        return ToolResult(content=result)


class BaizeProvider(RequestScopedProvider):
    async def _list_tools(self):
        return await self._resolve_tools(None)

    async def _get_tool(self, name, version=None):
        tools = await self._resolve_tools(name)
        if not tools or (version and not version.matches(tools[0].version)):
            return None
        return tools[0]

    async def _resolve_tools(self, requested: str | None) -> list[DifyTool]:
        user, app = identity()
        if not user or not app:
            return []
        ids = set(await query_subscribe_list(user, app))
        tools = {}
        for name, app_id, spec in await asyncio.to_thread(repository.baize_rows, ids, requested):
            if app_id not in ids:
                continue
            for path, methods in spec["paths"].items():
                path = "/" + path.lstrip("/")
                op = methods.get("post", {})
                if path not in {"/chat-messages", "/workflows/run"} or op.get("operationId") != name:
                    continue
                schema = deepcopy(op["requestBody"]["content"]["application/json"]["schema"])
                if "$ref" in schema:
                    prefix = "#/components/schemas/"
                    ref = schema["$ref"]
                    if not ref.startswith(prefix):
                        raise ValueError("unsupported Dify body reference")
                    schema = deepcopy(spec["components"]["schemas"][ref[len(prefix) :]])
                for field in list(schema.get("properties", {})):
                    if field.lower() in RESERVED:
                        schema["properties"].pop(field)
                schema["required"] = [k for k in schema.get("required", []) if k.lower() not in RESERVED]
                schema["components"] = deepcopy(spec.get("components", {}))
                check_refs(schema, schema)
                if name in tools:
                    raise ValueError(f"duplicate Baize tool {name}")
                tools[name] = DifyTool(
                    name=name,
                    description=op.get("description") or name,
                    parameters=schema,
                    app_id=app_id,
                    upstream_path=path,
                )
        return list(tools.values())
