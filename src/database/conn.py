"""Initialize the SQLAlchemy engine once without import-time network access."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from time import monotonic

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session
from sqlalchemy.pool import PoolProxiedConnection, QueuePool

from src.config.settings import database_url, pool_options
from src.utils.telemetry import DB_ACTIVE, DB_QUERY, DB_TIMEOUT, DB_WAIT, stage

_LOCK = Lock()
_engine: Engine | None = None


class TimedPool(QueuePool):
    def connect(self) -> PoolProxiedConnection:
        with DB_WAIT.time(), stage("db.checkout"):
            return super().connect()


def build_engine() -> Engine:
    engine = create_engine(
        database_url(), poolclass=TimedPool, pool_pre_ping=True, hide_parameters=True, **pool_options()
    )

    @event.listens_for(engine, "before_cursor_execute")
    def start(conn, cursor, statement, parameters, context, many):
        context.query_start = monotonic()

    @event.listens_for(engine, "after_cursor_execute")
    def end(conn, cursor, statement, parameters, context, many):
        DB_QUERY.observe(monotonic() - context.query_start)

    event.listen(engine, "checkout", lambda *args: DB_ACTIVE.inc())
    event.listen(engine, "checkin", lambda *args: DB_ACTIVE.dec())
    return engine


def get_engine() -> Engine:
    global _engine
    with _LOCK:
        if _engine is None:
            _engine = build_engine()
        return _engine


def dispose_engine() -> None:
    global _engine
    with _LOCK:
        engine, _engine = _engine, None
    if engine is not None:
        engine.dispose()


def check_database() -> bool:
    try:
        with get_engine().connect() as conn:
            return conn.scalar(text("SELECT 1")) == 1
    except Exception:
        return False


@contextmanager
def get_db_context() -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as session:
        try:
            yield session
        except PoolTimeout:
            DB_TIMEOUT.inc()
            raise


def get_db() -> Iterator[Session]:
    with get_db_context() as session:
        yield session
