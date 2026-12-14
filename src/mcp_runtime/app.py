"""Assemble management and MCP applications and manage shared resources."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools import Tool, ToolResult
from pydantic import Field
from pydantic.json_schema import SkipJsonSchema

from src.account_migration import start_scheduler
from src.config.settings import settings
from src.mcp_management.host import install_management
from src.mcp_management.services.author_display import AuthorDirectory
from src.tool_definition.importer import compile_public_tool
from src.tool_definition.managed_headers import public_spec
from src.tool_definition.model import spec_for
from src.utils.common_logger import logger
from src.utils.outbound import textwise_client
from src.utils.request_diagnostics import RequestDiagnostics

from .baize import BaizeProvider
from .catalog import Catalog
from .gateway import build_gateway
from .market import MarketProvider, Usage
from .upstream import upstream_client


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


def create_app() -> RequestDiagnostics:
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

    return build_gateway(root, settings()["server"]["context_path"])
