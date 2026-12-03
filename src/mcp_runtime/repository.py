"""Read the current endpoint bindings and Baize tool definitions from the database on every request."""
import json
from src.database.conn import get_db_context
from src.database.mapper.server_mapper import search_server_by_endpoint
from src.database.mapper.tool_mapper import get_tools_by_server
from src.database.table.baize_table import BaizeTool


def market_rows(endpoint):
    with get_db_context() as db:
        server = search_server_by_endpoint(db, endpoint)
        if server is None:
            return None
        return [(tool.name, tool.base_url, tool.route, tool.author) for tool in get_tools_by_server(db, server.id)]


def baize_rows():
    with get_db_context() as db:
        return [(row.tool_name, row.app_id, json.loads(row.tool_openapi)) for row in db.query(BaizeTool)]
