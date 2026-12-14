"""Read current tool bindings in short sessions and parse Baize JSON after releasing the connection."""
import json
from uuid import UUID

from src.database.conn import get_db_context
from src.database.mapper import runtime_mapper


def endpoint_id(endpoint: str) -> UUID | None:
    with get_db_context() as db:
        return runtime_mapper.endpoint_id(db, endpoint)


def market_rows(endpoint: str, server_id: UUID, name: str | None = None) -> list[tuple]:
    with get_db_context() as db:
        return runtime_mapper.market_definitions(db, endpoint, server_id, name)


def baize_rows(ids: set[str], name: str | None = None) -> list[tuple[str, str, dict]]:
    if not ids:
        return []
    with get_db_context() as db:
        rows = runtime_mapper.subscribed_definitions(db, ids, name)
    return [(tool, app, json.loads(spec)) for tool, app, spec in rows]
