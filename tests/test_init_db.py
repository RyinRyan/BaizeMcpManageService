"""Check the standalone initialization script against the current PostgreSQL models."""

import re
import unittest

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from src.database.startup_sql import SQL_DIR
from src.database.table.baize_table import Base as BaizeBase
from src.database.table.mcp_crud import Base as MarketBase


class InitDbTests(unittest.TestCase):
    def test_baseline_matches_postgresql_metadata(self):
        baseline = SQL_DIR / "000_init_db.sql"
        self.assertEqual(min(SQL_DIR.glob("*.sql")), baseline)
        tables = [table for base in (MarketBase, BaizeBase) for table in base.metadata.sorted_tables]
        self.assertEqual(len(tables), 6)
        ddl = [CreateTable(table, if_not_exists=True) for table in tables]
        ddl.extend(CreateIndex(index, if_not_exists=True) for table in tables for index in table.indexes)
        dialect = postgresql.dialect()
        expected = [" ".join(str(stmt.compile(dialect=dialect)).split()) for stmt in ddl]
        sql = re.sub(r"(?m)^\s*--.*$", "", baseline.read_text(encoding="utf-8-sig"))
        actual = [" ".join(stmt.split()) for stmt in sql.split(";") if stmt.strip()]
        self.assertCountEqual(actual, expected)
