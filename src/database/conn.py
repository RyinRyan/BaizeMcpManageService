"""Create the process-wide SQLAlchemy engine and the request-scoped session helpers."""
from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from src.config.settings import database_url, pool_options

engine = create_engine(database_url(), pool_pre_ping=True, **pool_options())
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def get_db_context():
    with SessionLocal() as session:
        yield session


def get_db():
    with get_db_context() as session:
        yield session
