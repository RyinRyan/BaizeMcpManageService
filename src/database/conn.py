from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from runtime.settings import required

engine = create_engine(required("DATABASE_URL"), pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def get_db_context():
    with SessionLocal() as session:
        yield session


def get_db():
    with get_db_context() as session:
        yield session
