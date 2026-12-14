"""Initialize the SQLAlchemy engine once, on first use, without import-time network access."""
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from src.config.settings import database_url, pool_options

_LOCK = Lock()
_engine: Engine | None = None


def build_engine() -> Engine:
    return create_engine(database_url(), pool_pre_ping=True, **pool_options())


def get_engine() -> Engine:
    global _engine
    with _LOCK:
        if _engine is None:
            _engine = build_engine()
        return _engine


@contextmanager
def get_db_context() -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session


def get_db() -> Iterator[Session]:
    with get_db_context() as session:
        yield session
