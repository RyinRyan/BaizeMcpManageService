"""SQL queries and writes for the tool-to-server bindings in t_mcp_tool_reference."""
from src.database.table.mcp_crud import McpToolReference


def create_tool_reference(db, tool_reference_create_list):
    rows = [McpToolReference(**item.model_dump()) for item in tool_reference_create_list]
    db.add_all(rows)
    db.flush()
    return len(rows)


def delete_tool_reference(db, server_id):
    return db.query(McpToolReference).filter_by(server_id=server_id).delete(synchronize_session=False)


def count_tool_reference(db, server_id):
    return db.query(McpToolReference).filter_by(server_id=server_id).count()


def is_tool_in_server(db, tool_id):
    return db.query(McpToolReference.id).filter_by(tool_id=tool_id).first()


def delete_tool_reference_by_tool_id(db, tool_id):
    return db.query(McpToolReference).filter_by(tool_id=tool_id).delete(synchronize_session=False)
