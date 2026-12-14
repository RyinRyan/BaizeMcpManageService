"""Project only the columns needed for MCP discovery and invocation."""

from uuid import UUID

from sqlalchemy import Text, cast, select
from sqlalchemy.orm import Session

from src.database.table.baize_table import BaizeTool
from src.database.table.mcp_crud import McpServer, McpTool, McpToolReference


def endpoint_id(db: Session, endpoint: str) -> UUID | None:
    return db.scalar(select(McpServer.id).where(McpServer.endpoint == endpoint))


def market_definitions(db: Session, endpoint: str, server_id: UUID, name: str | None) -> list[tuple]:
    stmt = (
        select(McpTool.name, McpTool.base_url, cast(McpTool.route, Text), McpTool.author)
        .join(McpToolReference, McpToolReference.tool_id == McpTool.id)
        .join(McpServer, McpServer.id == McpToolReference.server_id)
        .where(McpServer.endpoint == endpoint, McpServer.id == server_id)
    )
    if name is not None:
        stmt = stmt.where(McpTool.name == name).limit(2)
    else:
        stmt = stmt.order_by(McpTool.name)
    return [tuple(row) for row in db.execute(stmt)]


def subscribed_definitions(db: Session, ids: set[str], name: str | None) -> list[tuple]:
    stmt = select(BaizeTool.tool_name, BaizeTool.app_id, BaizeTool.tool_openapi).where(BaizeTool.app_id.in_(ids))
    if name is not None:
        stmt = stmt.where(BaizeTool.tool_name == name)
    return [tuple(row) for row in db.execute(stmt)]
