"""Resolve current market bindings and record usage without retaining identity across requests."""

import asyncio
from typing import Any

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_request
from fastmcp.server.middleware import Middleware

from src.utils.telemetry import stage

from . import repository
from .access import require_binding
from .providers import RequestScopedProvider
from .usage import UsageEvent, UsageWriter


class Usage(Middleware):
    def __init__(self, market: bool, writer: UsageWriter):
        self.market = market
        self.writer = writer

    def record(self, name: str | None) -> None:
        request = get_http_request()
        self.writer.submit(
            UsageEvent(
                self.market, request.headers.get("x-user-id", ""), name, getattr(request.state, "server_id", None)
            )
        )

    async def on_list_tools(self, context, call_next) -> Any:
        with stage("mcp.list"):
            self.record(None)
            return await call_next(context)

    async def on_call_tool(self, context, call_next) -> Any:
        with stage("mcp.call"):
            if self.market:
                get_http_request().state.verified_tool = await bound_tool(context.message.name)
            self.record(context.message.name)
            return await call_next(context)


class MarketProvider(RequestScopedProvider):
    def __init__(self, catalog):
        super().__init__()
        self.catalog = catalog

    async def _list_tools(self):
        state = get_http_request().state
        rows = await asyncio.to_thread(repository.market_rows, state.endpoint, state.server_id)
        return await self.catalog.resolve(rows)

    async def _get_tool(self, name, version=None):
        row = getattr(get_http_request().state, "verified_tool", None)
        if row is None or row[0] != name:
            row = await bound_tool(name)
        (tool,) = await self.catalog.resolve([row])
        return tool if not version or version.matches(tool.version) else None


async def bound_tool(name: str) -> tuple:
    state = get_http_request().state
    rows = await asyncio.to_thread(repository.market_rows, state.endpoint, state.server_id, name)
    try:
        return require_binding(rows, name)
    except LookupError as exc:
        raise ToolError("Tool unavailable on this endpoint") from exc
