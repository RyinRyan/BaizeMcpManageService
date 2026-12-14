"""Read current tool bindings in short sessions and parse Baize JSON after releasing the connection."""

import hashlib
import json
from typing import NamedTuple
from uuid import UUID

from src.database.conn import get_db_context
from src.database.mapper import runtime_mapper


class MarketDefinition(NamedTuple):
    name: str
    base_url: str
    document: str
    author: str
    digest: bytes


def _definition(name: str, base_url: str, document: str, author: str) -> MarketDefinition:
    header = json.dumps([name, base_url, author]).encode()
    digest = hashlib.sha256(header)
    digest.update(document.encode())
    return MarketDefinition(name, base_url, document, author, digest.digest())


def endpoint_id(endpoint: str) -> UUID | None:
    with get_db_context() as db:
        return runtime_mapper.endpoint_id(db, endpoint)


def market_rows(endpoint: str, server_id: UUID, name: str | None = None) -> list[MarketDefinition]:
    with get_db_context() as db:
        rows = runtime_mapper.market_definitions(db, endpoint, server_id, name)
    return [_definition(*row) for row in rows]


def baize_rows(ids: set[str], name: str | None = None) -> list[tuple[str, str, dict]]:
    if not ids:
        return []
    with get_db_context() as db:
        rows = runtime_mapper.subscribed_definitions(db, ids, name)
    return [(tool, app, json.loads(spec)) for tool, app, spec in rows]
