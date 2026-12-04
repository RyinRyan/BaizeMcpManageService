"""SQL queries and writes for market tools, including filtered and paginated listings."""
from sqlalchemy import select, or_
from fastapi import HTTPException
from fastapi_pagination.ext.sqlalchemy import paginate
from src.database.table.mcp_crud import McpTool, McpToolReference


def search_tool_by_id(id, db):
    return db.get(McpTool, id)


def search_tool_by_url(db, tool):
    return db.query(McpTool).filter_by(base_url=tool.base_url, path=tool.path, method=tool.method).one_or_none()


def search_other_tool_by_name(db, name, exclude_id=None):
    """Return the first tool called ``name`` whose id is not ``exclude_id``, or None.

    ``first()`` keeps the lookup usable when legacy rows already share a name.
    """
    query = db.query(McpTool).filter_by(name=name)
    if exclude_id is not None:
        query = query.filter(McpTool.id != exclude_id)
    return query.first()


def update_tool(db, old_tool, tool):
    for field in ("name", "description", "route", "input_schema", "output_schema", "updated_at"):
        setattr(old_tool, field, getattr(tool, field))
    db.flush()


def insert_tool(db, tool):
    db.add(tool)
    db.flush()


def delete_tool_by_id(db, tool_id):
    db.query(McpTool).filter_by(id=tool_id).delete(synchronize_session=False)


def get_tools_by_server(db, server_id):
    return db.scalars(select(McpTool).join(McpToolReference, McpToolReference.tool_id == McpTool.id)
                      .where(McpToolReference.server_id == server_id).order_by(McpTool.name)).all()


def filtered(query, model, keyword, sort_by, sort_order, author):
    if keyword:
        query = query.where(or_(
            model.name.icontains(keyword, autoescape=True),
            model.description.icontains(keyword, autoescape=True),
        ))
    if author:
        query = query.where(model.author == author)
    if sort_by not in model.__table__.columns or sort_order not in {"asc", "desc"}:
        raise HTTPException(422, "Invalid sort")
    column = model.__table__.columns[sort_by]
    return query.order_by(column.desc() if sort_order == "desc" else column.asc(), model.id)


def search_tools_with_pagination(db, tool_filter, sort_by, sort_order, author):
    return paginate(db, filtered(select(McpTool), McpTool, tool_filter, sort_by, sort_order, author))
