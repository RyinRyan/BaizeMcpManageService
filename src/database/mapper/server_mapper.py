"""SQL queries and writes for market servers, and their paginated listings."""

from uuid import UUID

from fastapi_pagination.bases import AbstractPage
from fastapi_pagination.ext.sqlalchemy import paginate
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.database.table.mcp_crud import McpServer, McpToolReference

from .tool_mapper import filtered


def create_server(db: Session, server_create) -> McpServer:
    item = McpServer(**server_create.model_dump(exclude={"tool_list"}))
    item.normalized_endpoint = item.endpoint
    db.add(item)
    db.flush()
    return item


def get_server(db: Session, server_id: UUID) -> McpServer | None:
    return db.get(McpServer, server_id)


def update_server_info(db: Session, server: McpServer, update_data: dict) -> None:
    if "endpoint" in update_data:
        server.normalized_endpoint = update_data["endpoint"]
    for key, value in update_data.items():
        setattr(server, key, value)
    db.flush()


def delete_server(db: Session, server_id: UUID) -> None:
    db.query(McpServer).filter_by(id=server_id).delete(synchronize_session=False)


def search_servers_with_pagination(db, keyword, sort_by, sort_order, author, transform) -> AbstractPage:
    count = select(func.count(McpToolReference.id)).where(McpToolReference.server_id == McpServer.id).scalar_subquery()
    query = filtered(select(McpServer, count.label("tools_count")), McpServer, keyword, sort_by, sort_order, author)

    return paginate(db, query, transformer=transform)
