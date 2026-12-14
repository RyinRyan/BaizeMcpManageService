"""Resolve current market bindings and record usage without retaining identity across requests."""
import asyncio
from uuid import UUID

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_request
from fastmcp.server.middleware import Middleware

from src.database.conn import get_db_context
from src.database.mapper.baize_server_mapper import insert_server_usage
from src.database.mapper.server_mapper import insert_market_usage
from src.database.table.baize_table import BaizeServerUsage
from src.database.table.mcp_crud import McpMarketUsage
from src.utils.common_logger import logger

from . import repository
from .access import require_binding
from .providers import RequestScopedProvider


def record_usage(market: bool, user: str, name: str | None, server_id: UUID | None) -> None:
    fields = {"user_id": user, "type": "tool" if name else "server"}
    if name:
        fields["tool_name"] = name
    with get_db_context() as db:
        if market:
            if not name:
                fields["server_id"] = str(server_id)
            insert_market_usage(db, McpMarketUsage(**fields))
        else:
            insert_server_usage(db, BaizeServerUsage(**fields))


class Usage(Middleware):
    def __init__(self, market):
        self.market = market

    async def record(self, name: str | None) -> None:
        request = get_http_request()
        try:
            await asyncio.to_thread(record_usage, self.market, request.headers.get("x-user-id", ""), name,
                                    getattr(request.state, "server_id", None))
        except Exception:
            logger.exception("MCP usage recording failed")

    async def on_list_tools(self, context, call_next):
        await self.record(None)
        return await call_next(context)

    async def on_call_tool(self, context, call_next):
        if self.market:
            get_http_request().state.verified_tool = await bound_tool(context.message.name)
        await self.record(context.message.name)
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
        tool, = await self.catalog.resolve([row])
        return tool if not version or version.matches(tool.version) else None


async def bound_tool(name: str) -> tuple:
    state = get_http_request().state
    rows = await asyncio.to_thread(repository.market_rows, state.endpoint, state.server_id, name)
    try:
        return require_binding(rows, name)
    except LookupError as exc:
        raise ToolError("Tool unavailable on this endpoint") from exc
