"""SQL queries and writes for market servers, their paginated listings and usage records."""
from sqlalchemy import select, func
from fastapi_pagination.ext.sqlalchemy import paginate
from src.database.table.mcp_crud import McpServer, McpToolReference
from src.mcp_management.schemas.server import ServerResponse
from .tool_mapper import filtered


def search_server_by_endpoint(db, endpoint):
    return db.query(McpServer).filter_by(endpoint=endpoint).one_or_none()


def create_server(db, server_create):
    item = McpServer(**server_create.model_dump(exclude={"tool_list"}))
    db.add(item)
    db.flush()
    return item


def get_server(db, server_id):
    return db.get(McpServer, server_id)


def update_server_info(db, server, update_data):
    for key, value in update_data.items():
        setattr(server, key, value)
    db.flush()


def delete_server(db, server_id):
    db.query(McpServer).filter_by(id=server_id).delete(synchronize_session=False)


def search_servers_with_pagination(db, filter, sort_by, sort_order, author):
    count = select(func.count(McpToolReference.id)).where(McpToolReference.server_id == McpServer.id).scalar_subquery()
    query = filtered(select(McpServer, count.label("tools_count")), McpServer, filter, sort_by, sort_order, author)

    def transform(rows):
        return [ServerResponse.model_validate(server).model_copy(update={"tools_count": total})
                for server, total in rows]
    return paginate(db, query, transformer=transform)


def insert_market_usage(db, usage):
    db.add(usage)
    db.commit()
