"""SQL queries and writes for market tools, including filtered and paginated listings."""

from collections.abc import Sequence
from uuid import UUID

from fastapi_pagination.bases import AbstractPage
from fastapi_pagination.ext.sqlalchemy import paginate
from sqlalchemy import Select, or_, select, tuple_
from sqlalchemy.orm import Session, defer

from src.database.table.mcp_crud import McpTool, McpToolReference


class InvalidSort(ValueError):
    """Unknown sort field or direction."""


def search_tool_by_id(id: UUID, db: Session) -> McpTool | None:
    return db.get(McpTool, id)


def import_candidates(db: Session, addresses: list[tuple], names: list[str]) -> list[McpTool]:
    """Read only matching rows, chunking composite keys to bound SQL parameter counts."""
    found = {}
    address = tuple_(McpTool.base_url, McpTool.path, McpTool.method)
    for start in range(0, len(addresses), 200):
        scope = slice(start, start + 200)
        stmt = select(McpTool).where(or_(address.in_(addresses[scope]), McpTool.name.in_(names[scope])))
        found.update((tool.id, tool) for tool in db.scalars(stmt))
    return list(found.values())


def search_other_tool_by_name(db, name, exclude_id=None) -> McpTool | None:
    """Return the first tool called ``name`` whose id is not ``exclude_id``, or None.

    ``first()`` keeps the lookup usable when legacy rows already share a name.
    """
    query = db.query(McpTool).filter_by(name=name)
    if exclude_id is not None:
        query = query.filter(McpTool.id != exclude_id)
    return query.first()


def update_tool(db, old_tool, tool) -> None:
    for field in ("name", "description", "route", "input_schema", "output_schema", "updated_at"):
        setattr(old_tool, field, getattr(tool, field))
    db.flush()


def insert_tool(db, tool) -> None:
    db.add(tool)
    db.flush()


def delete_tool_by_id(db, tool_id) -> None:
    db.query(McpTool).filter_by(id=tool_id).delete(synchronize_session=False)


def get_tools_by_server(db, server_id) -> Sequence[McpTool]:
    return db.scalars(
        select(McpTool)
        .join(McpToolReference, McpToolReference.tool_id == McpTool.id)
        .where(McpToolReference.server_id == server_id)
        .order_by(McpTool.name)
    ).all()


def filtered(query, model, keyword, sort_by, sort_order, author) -> Select:
    if keyword:
        query = query.where(
            or_(
                model.name.icontains(keyword, autoescape=True),
                model.description.icontains(keyword, autoescape=True),
            )
        )
    if author:
        query = query.where(model.author == author)
    if sort_by not in model.__table__.columns or sort_order not in {"asc", "desc"}:
        raise InvalidSort("Invalid sort")
    column = model.__table__.columns[sort_by]
    return query.order_by(column.desc() if sort_order == "desc" else column.asc(), model.id)


def search_tools_with_pagination(db, tool_filter, sort_by, sort_order, author) -> AbstractPage:
    return paginate(
        db, filtered(select(McpTool).options(defer(McpTool.route)), McpTool, tool_filter, sort_by, sort_order, author)
    )


def existing_ids(db: Session, tool_ids: set[UUID]) -> set[UUID]:
    return set(db.scalars(select(McpTool.id).where(McpTool.id.in_(tool_ids))))
