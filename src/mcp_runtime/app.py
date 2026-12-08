"""Run from the checked-out repository: uvicorn src.mcp_runtime.app:create_app --factory."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from copy import deepcopy
import json
from typing import Any

from src.utils.outbound import async_client, textwise_client
from fastapi import FastAPI
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_context, get_http_request
from fastmcp.server.middleware import Middleware
from fastmcp.tools import Tool, ToolResult
from jsonschema import validate
from starlette.responses import JSONResponse
from starlette.applications import Starlette
from starlette.routing import Mount

from . import repository
from .catalog import Catalog
from .importer import compile_public_tool
from .access import require_binding
from fastmcp.exceptions import ToolError
from .dify import consume
from .model import check_refs, spec_for
from .identity import app_key as query_app_key, subscribed as query_subscribe_list
from .providers import RequestScopedProvider
from .upstream import upstream_client
from .managed_headers import public_spec
from src.account_migration import start_scheduler
from src.config.settings import required, settings
from src.database.conn import get_db_context
from src.database.mapper.baize_server_mapper import insert_server_usage
from src.database.mapper.server_mapper import insert_market_usage, search_server_by_endpoint
from src.database.table.baize_table import BaizeServerUsage
from src.database.table.mcp_crud import McpMarketUsage
from src.mcp_management.host import install_management
from src.mcp_management.services.author_display import AuthorDirectory
from pydantic import Field
from pydantic.json_schema import SkipJsonSchema
from urllib.parse import urlsplit
from src.utils.common_logger import logger
from src.utils.request_diagnostics import RequestDiagnostics

RESERVED = {"user", "authorization", "response_mode"}


def identity():
    headers = get_http_request().headers
    return headers.get("x-user-id", ""), headers.get("x-app-id", "")


def record_usage(market, user, name, endpoint):
    fields = {"user_id": user, "type": "tool" if name else "server"}
    if name:
        fields["tool_name"] = name
    with get_db_context() as db:
        if market:
            if not name:
                server = search_server_by_endpoint(db, endpoint)
                if server is None:
                    return
                fields["server_id"] = str(server.id)
            insert_market_usage(db, McpMarketUsage(**fields))
        else:
            insert_server_usage(db, BaizeServerUsage(**fields))


class Usage(Middleware):
    def __init__(self, market):
        self.market = market

    async def record(self, name):
        request = get_http_request()
        try:
            await asyncio.to_thread(record_usage, self.market, identity()[0], name,
                                    getattr(request.state, "endpoint", ""))
        except Exception:
            logger.exception("MCP usage recording failed")

    async def on_list_tools(self, context, call_next):
        await self.record(None)
        return await call_next(context)

    async def on_call_tool(self, context, call_next):
        if self.market:
            endpoint = get_http_request().state.endpoint
            rows = await asyncio.to_thread(repository.market_rows, endpoint)
            try:
                require_binding(rows, context.message.name)
            except LookupError as exc:
                raise ToolError("Tool unavailable on this endpoint") from exc
        await self.record(context.message.name)
        return await call_next(context)


class MarketProvider(RequestScopedProvider):
    def __init__(self, catalog):
        super().__init__()
        self.catalog = catalog

    async def _list_tools(self):
        rows = await asyncio.to_thread(repository.market_rows, get_http_request().state.endpoint)
        return await self.catalog.resolve(rows or [])


class ManagedHeaderTool(Tool):
    """Build an isolated upstream client per call, with server-owned headers."""
    base_url: SkipJsonSchema[str] = Field(exclude=True)
    upstream_path: SkipJsonSchema[str] = Field(exclude=True)
    author: SkipJsonSchema[str] = Field(exclude=True)
    spec: SkipJsonSchema[dict] = Field(exclude=True)
    references: SkipJsonSchema[dict] = Field(exclude=True)

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        protected = {name.lower().replace("-", "_") for name in self.references}
        if any(name.lower().replace("-", "_") in protected for name in arguments):
            raise ToolError("Managed header cannot be supplied by caller")
        target = self.base_url.rstrip("/") + "/" + self.upstream_path.lstrip("/")
        if urlsplit(self.base_url).scheme.lower() != "https":
            raise ToolError("Managed headers require HTTPS")
        headers = {}
        secrets = settings()["mcp"]["tool_secrets"]
        for header, reference in self.references.items():
            entry = secrets.get(reference)
            if not entry or not self.author:
                raise ToolError("Managed header configuration unavailable or unauthorized")
            if not ({self.author, "*"} & set(entry["allowed_authors"])) or not (
                    {target, "*"} & set(entry["allowed_targets"])):
                raise ToolError("Managed header configuration unavailable or unauthorized")
            headers[header] = entry["value"]
        async with upstream_client(self.base_url, 30) as client:
            client.headers.update(headers)
            tool = await compile_public_tool(self.spec, client, self.name)
            return await tool.run(arguments)


class DifyTool(Tool):
    app_id: str
    upstream_path: str

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        user, app = identity()
        if not user or not app or self.app_id not in await asyncio.to_thread(query_subscribe_list, user, app):
            raise ValueError("application subscription required")
        if any(key.lower() in RESERVED for key in arguments):
            raise ValueError("reserved argument")
        validate(arguments, self.parameters)
        key = await asyncio.to_thread(query_app_key, self.app_id, user, app)
        if not key:
            raise ValueError("application credential unavailable")
        url = required("mcp", "baizeagent", "url").rstrip("/") + self.upstream_path
        ctx = get_context()

        async def notify(item):
            await ctx.report_progress(progress=1, total=1)
            await ctx.info(json.dumps([{"from": "dify"}, item], ensure_ascii=False))

        async with async_client(url, timeout=60) as client:
            async with client.stream("POST", url, headers={"Authorization": "Bearer " + key},
                                     json={**arguments, "user": user, "response_mode": "streaming"}) as response:
                response.raise_for_status()
                result = await consume(response.aiter_lines(), self.upstream_path == "/chat-messages", notify)
        return ToolResult(content=result)


class BaizeProvider(RequestScopedProvider):
    async def _list_tools(self):
        user, app = identity()
        if not user or not app:
            return []
        ids = set(await asyncio.to_thread(query_subscribe_list, user, app))
        tools = {}
        for name, app_id, spec in await asyncio.to_thread(repository.baize_rows):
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
                    schema = deepcopy(spec["components"]["schemas"][ref[len(prefix):]])
                for field in list(schema.get("properties", {})):
                    if field.lower() in RESERVED:
                        schema["properties"].pop(field)
                schema["required"] = [k for k in schema.get("required", []) if k.lower() not in RESERVED]
                schema["components"] = deepcopy(spec.get("components", {}))
                check_refs(schema, schema)
                if name in tools:
                    raise ValueError(f"duplicate Baize tool {name}")
                tools[name] = DifyTool(name=name, description=op.get("description") or name,
                                       parameters=schema, app_id=app_id, upstream_path=path)
        return list(tools.values())


def create_app():
    stack = AsyncExitStack()
    clients = {}

    async def compile_tool(name, base_url, route, author=None):
        spec = route["document"] if route.get("format") == "openapi-v1" else spec_for(name, route)
        spec, managed = public_spec(spec)
        if base_url not in clients:
            clients[base_url] = await stack.enter_async_context(upstream_client(base_url, 30))
        tool = await compile_public_tool(spec, clients[base_url], name)
        if managed:
            return ManagedHeaderTool(name=name, description=tool.description, parameters=tool.parameters,
                                     output_schema=tool.output_schema, base_url=base_url,
                                     upstream_path=route["path"], author=author or "", spec=spec, references=managed)
        return tool

    market = FastMCP("Management", providers=[MarketProvider(Catalog(compile_tool))])
    baize = FastMCP("baizeagentMCP", providers=[BaizeProvider()])
    market.add_middleware(Usage(True))
    baize.add_middleware(Usage(False))
    market_app = market.http_app(path="/mcp", stateless_http=True)
    baize_app = baize.http_app(path="/mcp", stateless_http=True)

    @asynccontextmanager
    async def lifespan(app):
        async with stack:
            await stack.enter_async_context(market_app.lifespan(app))
            await stack.enter_async_context(baize_app.lifespan(app))
            url = settings().get("textwise", {}).get("url")
            if url:
                client = await stack.enter_async_context(textwise_client(url, timeout=2))
                # The context-path host starts this lifespan with the outer Starlette app, while management
                # routes read request.app.state from root; the directory must live on the app that serves them.
                root.state.author_directory = AuthorDirectory(client)
                logger.info("Textwise author lookup enabled for host {}", client.base_url.host)
            else:
                logger.warning("Textwise author lookup disabled: textwise.url is empty")
            scheduler = start_scheduler(settings().get("account_migration", {}))
            if scheduler is not None:
                stack.push_async_callback(asyncio.to_thread, scheduler.shutdown)
            yield

    root = FastAPI(lifespan=lifespan)
    install_management(root)
    root.mount("/market", market_app)
    root.mount("/baize", baize_app)

    return _gateway(root)


def _gateway(root):
    async def gateway(scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            prefix = scope["root_path"] + "/market/mcp"
            if path == prefix or path.startswith(prefix + "/"):
                endpoint = path[len(prefix):]
                rows = await asyncio.to_thread(repository.market_rows, endpoint)
                if rows is None and endpoint.endswith("/"):
                    endpoint = endpoint[:-1]
                    rows = await asyncio.to_thread(repository.market_rows, endpoint)
                if rows is None:
                    response = JSONResponse({"error": "Endpoint not configured", "code": 404,
                                             "message": "Endpoint is not configured"}, status_code=404)
                    return await response(scope, receive, send)
                scope = {**scope, "path": prefix, "raw_path": prefix.encode(),
                         "state": {**scope.get("state", {}), "endpoint": endpoint}}
        await root(scope, receive, send)
    host = Starlette(routes=[Mount(settings()["server"]["context_path"], app=gateway)],
                     lifespan=root.router.lifespan_context)
    return RequestDiagnostics(host)
