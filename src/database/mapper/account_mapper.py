"""Scan a stable snapshot once and update accounts in bounded transactions."""

from collections.abc import Generator

from sqlalchemy import Connection, case, select, text, union, update

from src.database.table.baize_table import BaizeServerUsage, BaizeTool
from src.database.table.mcp_crud import McpMarketUsage, McpServer, McpTool

COLUMNS = (McpTool.author, McpServer.author, BaizeTool.author, McpMarketUsage.user_id, BaizeServerUsage.user_id)


def account_pages(conn: Connection) -> Generator[list[str], None, None]:
    query = union(*(select(col.label("account")).where(col.is_not(None)) for col in COLUMNS)).order_by("account")
    if conn.dialect.name != "postgresql":
        with conn.begin():
            rows = conn.scalars(query).all()
        for index in range(0, len(rows), 1000):
            yield [item for item in rows[index : index + 1000] if item is not None]
        return
    # WITH HOLD detaches the snapshot at commit. No transaction spans an HTTP call.
    with conn.begin():
        conn.execute(text("DECLARE migration_accounts CURSOR WITH HOLD FOR " + str(query.compile(conn))))
    try:
        while True:
            with conn.begin():
                page = conn.scalars(text("FETCH FORWARD 1000 FROM migration_accounts")).all()
            if not page:
                break
            yield list(page)
    finally:
        if not conn.invalidated:
            with conn.begin():
                conn.execute(text("CLOSE migration_accounts"))


def apply_changes(conn: Connection, mapping: dict[str, str]) -> int:
    updated = 0
    with conn.begin():
        for col in COLUMNS:
            stmt = (
                update(col.class_.__table__).where(col.in_(mapping)).values({col: case(mapping, value=col, else_=col)})
            )
            updated += conn.execute(stmt).rowcount
    return updated
