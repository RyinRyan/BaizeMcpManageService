"""Account migration: column coverage, advisory locking, scheduler cron handling and the startup log."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import httpx
from apscheduler.triggers.cron import CronTrigger
from loguru import logger
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.database.mapper.account_mapper import COLUMNS
from src.database.table import baize_table, mcp_crud
from src.jobs.account_migration import migrate, migrate_if_available, start_scheduler
from src.utils.constants import TZ_UTC_8
from src.utils.time_util import date_format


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
                {"old_w3account": "old", "new_w3account": "New"}]})

        with engine.connect() as conn, httpx.Client(transport=httpx.MockTransport(respond)) as client:
            self.assertEqual(migrate(conn, client, "https://example.invalid"), 5)
            self.assertEqual(migrate(conn, client, "https://example.invalid"), 0)
            for col in COLUMNS:
                self.assertEqual(conn.scalars(select(col)).all(), ["New"])

    def test_competing_instance_skips_scan(self):
        conn = MagicMock()
        conn.scalar.return_value = False
        with patch("src.jobs.account_migration.migrate") as work:
            self.assertIsNone(migrate_if_available(conn, "unused"))
            work.assert_not_called()
        self.assertEqual(conn.scalar.call_count, 1)

    def test_releases_lock_on_migration_failure(self):
        conn = MagicMock()
        conn.invalidated = False
        conn.scalar.side_effect = [True, True]
        with patch("src.jobs.account_migration.migrate", side_effect=ValueError("lookup failed")):
            with self.assertRaisesRegex(ValueError, "lookup failed"):
                migrate_if_available(conn, "unused")
        self.assertIn("pg_advisory_unlock", str(conn.scalar.call_args.args[0]))
        conn.invalidate.assert_not_called()

    def test_discards_session_on_unlock_failure(self):
        conn = MagicMock()
        conn.invalidated = False
        conn.scalar.side_effect = [True, RuntimeError("disconnect")]
        with patch("src.jobs.account_migration.migrate", return_value=5):
            with self.assertRaisesRegex(RuntimeError, "disconnect"):
                migrate_if_available(conn, "unused")
        conn.invalidate.assert_called_once()

    def test_scheduler(self):
        self.assertIsNone(start_scheduler({}))
        scheduler = start_scheduler({"cron": "0 2 * * *", "url": "https://example.invalid"})
        try:
            job = scheduler.get_job("account_migration")
            self.assertIsInstance(job.trigger, CronTrigger)
            self.assertEqual((job.next_run_time.hour, job.next_run_time.minute), (2, 0))
            self.assertEqual(str(job.next_run_time.tzinfo), "Asia/Shanghai")
            self.assertEqual(job.max_instances, 1)
        finally:
            scheduler.shutdown()

    def test_scheduler_cron_fields_control_schedule(self):
        # minute step, hour range and weekday come from the expression, not from a fixed hour
        scheduler = start_scheduler({"cron": "*/15 9-18 * * mon-fri", "url": "https://example.invalid"})
        try:
            trigger = scheduler.get_job("account_migration").trigger
            first = trigger.get_next_fire_time(None, datetime(2026, 12, 4, 18, 40, tzinfo=TZ_UTC_8))  # Friday
            self.assertEqual((first.isoweekday(), first.hour, first.minute), (5, 18, 45))
            second = trigger.get_next_fire_time(None, first + timedelta(seconds=1))
            self.assertEqual((second.isoweekday(), second.hour, second.minute), (1, 9, 0))  # next Monday
        finally:
            scheduler.shutdown()

    def test_scheduler_cron_day_and_month(self):
        scheduler = start_scheduler({"cron": "30 4 1 1 *", "url": "https://example.invalid"})
        try:
            trigger = scheduler.get_job("account_migration").trigger
            fire = trigger.get_next_fire_time(None, datetime(2026, 12, 3, 10, 0, tzinfo=TZ_UTC_8))
            self.assertEqual((fire.year, fire.month, fire.day, fire.hour, fire.minute), (2027, 1, 1, 4, 30))
        finally:
            scheduler.shutdown()

    def test_scheduler_reports_schedule_in_startup_log(self):
        lines = []
        sink = logger.add(lines.append, level="INFO", format="{message}")
        self.addCleanup(logger.remove, sink)
        self.assertIsNone(start_scheduler({}))
        scheduler = start_scheduler({"cron": "15 14 * * *", "url": "https://secret.example.invalid/lookup"})
        self.addCleanup(scheduler.shutdown)
        next_run = scheduler.get_job("account_migration").next_run_time.astimezone(TZ_UTC_8).strftime(date_format)
        messages = [line.rstrip("\n") for line in lines]  # loguru appends a newline to each record
        self.assertEqual(messages, [
            "Account migration scheduler disabled: account_migration.url is empty",
            "Account migration scheduler started: job=account_migration cron='15 14 * * *' "
            "timezone=Asia/Shanghai next_run=" + next_run])
        self.assertNotIn("secret.example.invalid", "\n".join(messages))  # the internal lookup URL stays out of the log
