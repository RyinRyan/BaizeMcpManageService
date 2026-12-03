import unittest
from unittest.mock import MagicMock, patch
import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.account_migration import COLUMNS, migrate, migrate_if_available, start_scheduler
from src.database.table import baize_table, mcp_crud


class MigrationTests(unittest.TestCase):
    def test_five_columns_and_repeat_run(self):
        engine = create_engine("sqlite://")
        for base in (baize_table.Base, mcp_crud.Base):
            base.metadata.create_all(engine)
        with Session(engine) as db:
            for col in COLUMNS:
                model = col.class_
                fields = {c.name: "sample" for c in model.__table__.columns
                          if not c.nullable and c.default is None}
                fields[col.key] = "Old"
                db.add(model(**fields))
            db.commit()

        def respond(request):
            return httpx.Response(200, json={"code": 0, "data": [
                {"oldW3Account": "old", "newW3Account": "New"}]})

        with engine.connect() as conn, httpx.Client(transport=httpx.MockTransport(respond)) as client:
            self.assertEqual(migrate(conn, client, "https://example.invalid"), 5)
            self.assertEqual(migrate(conn, client, "https://example.invalid"), 0)
            for col in COLUMNS:
                self.assertEqual(conn.scalars(select(col)).all(), ["New"])

    def test_competing_instance_skips_scan(self):
        conn = MagicMock()
        conn.scalar.return_value = False
        with patch("src.account_migration.migrate") as work:
            self.assertIsNone(migrate_if_available(conn, "unused"))
            work.assert_not_called()
        self.assertEqual(conn.scalar.call_count, 1)

    def test_releases_lock_on_migration_failure(self):
        conn = MagicMock()
        conn.invalidated = False
        conn.scalar.side_effect = [True, True]
        with patch("src.account_migration.migrate", side_effect=ValueError("lookup failed")):
            with self.assertRaisesRegex(ValueError, "lookup failed"):
                migrate_if_available(conn, "unused")
        self.assertIn("pg_advisory_unlock", str(conn.scalar.call_args.args[0]))
        conn.invalidate.assert_not_called()

    def test_discards_session_on_unlock_failure(self):
        conn = MagicMock()
        conn.invalidated = False
        conn.scalar.side_effect = [True, RuntimeError("disconnect")]
        with patch("src.account_migration.migrate", return_value=5):
            with self.assertRaisesRegex(RuntimeError, "disconnect"):
                migrate_if_available(conn, "unused")
        conn.invalidate.assert_called_once()

    def test_scheduler(self):
        self.assertIsNone(start_scheduler({}))
        scheduler = start_scheduler({"hour": 2, "url": "https://example.invalid"})
        try:
            job = scheduler.get_job("account_migration")
            self.assertEqual(job.next_run_time.hour, 2)
            self.assertEqual(str(job.next_run_time.tzinfo), "Asia/Shanghai")
            self.assertEqual(job.max_instances, 1)
        finally:
            scheduler.shutdown()
