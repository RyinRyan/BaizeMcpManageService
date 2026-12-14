"""Assemble management and MCP applications and manage shared resources."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from fastmcp import FastMCP

from src.config.settings import settings
from src.database.conn import dispose_engine
from src.jobs.account_migration import start_scheduler
from src.mcp_management.host import install_management
from src.mcp_management.services.author_display import AuthorDirectory
from src.utils.common_logger import logger
from src.utils.outbound import textwise_client
from src.utils.request_diagnostics import RequestDiagnostics

from .baize import BaizeProvider
from .catalog import Catalog
from .clients import ClientPools, stateless
from .gateway import build_gateway
from .market import MarketProvider, Usage
from .market_tool import compiler_for
from .upstream import upstream_client
from .usage import UsageWriter


def create_app() -> RequestDiagnostics:
    stack = AsyncExitStack()
    clients = ClientPools(upstream_client)
    writer = UsageWriter()

    catalog = Catalog(compiler_for(clients))
    market = FastMCP("Management", providers=[MarketProvider(catalog)])
    baize = FastMCP("baizeagentMCP", providers=[BaizeProvider()])
    market.add_middleware(Usage(True, writer))
    baize.add_middleware(Usage(False, writer))
    market_app = market.http_app(path="/mcp", stateless_http=True)
    baize_app = baize.http_app(path="/mcp", stateless_http=True)

    @asynccontextmanager
    async def lifespan(app):
        async with stack:
            stack.push_async_callback(asyncio.to_thread, dispose_engine)
            stack.push_async_callback(clients.close)
            stack.push_async_callback(catalog.close)
            await stack.enter_async_context(writer)
            await stack.enter_async_context(market_app.lifespan(app))
            await stack.enter_async_context(baize_app.lifespan(app))
            url = settings().get("textwise", {}).get("url")
            if url:
                client = await stack.enter_async_context(textwise_client(url, timeout=2))
                # The context-path host starts this lifespan with the outer Starlette app, while management
                # routes read request.app.state from root; the directory must live on the app that serves them.
                root.state.author_directory = AuthorDirectory(stateless(client))
                stack.push_async_callback(root.state.author_directory.close)
                logger.info("Textwise author lookup enabled for host {}", client.base_url.host)
            else:
                logger.warning("Textwise author lookup disabled: textwise.url is empty")
            scheduler = start_scheduler(settings().get("account_migration", {}))
            if scheduler is not None:
                stack.push_async_callback(asyncio.to_thread, scheduler.shutdown)
            root.state.serving = True
            try:
                yield
            finally:
                root.state.serving = False
                probe = getattr(root.state, "db_probe", None)
                if probe:
                    await probe

    root = FastAPI(lifespan=lifespan)
    install_management(root)
    root.mount("/market", market_app)
    root.mount("/baize", baize_app)

    server = settings()["server"]
    host = build_gateway(root, server["context_path"], clients)
    host.debug = server.get("log_level", "INFO").upper() in {"DEBUG", "TRACE"}
    return host
