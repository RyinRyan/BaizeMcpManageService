"""Explicit creation of the six service tables in a configured test database."""

from src.database.conn import get_engine
from src.database.table.baize_table import Base as BaizeBase
from src.database.table.mcp_crud import Base as MarketBase

if __name__ == "__main__":
    engine = get_engine()
    MarketBase.metadata.create_all(engine)
    BaizeBase.metadata.create_all(engine)
