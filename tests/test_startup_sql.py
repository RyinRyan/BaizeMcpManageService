"""Verify startup script ordering, replay and failure handling."""

import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

from src.database import startup_sql


class StartupSqlTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(startup_sql, "SQL_DIR", self.folder))
        self.engine = self.enterContext(patch.object(startup_sql, "get_engine"))
        self.transaction = self.engine.return_value.begin.return_value
        self.execute = self.transaction.__enter__.return_value.exec_driver_sql

    def test_empty_then_replay(self):
        (self.folder / "README.md").touch()
        startup_sql.run_startup_sql()
        self.engine.assert_not_called()
        sql = "SELECT '50%'; SELECT 2;"
        (self.folder / "02.sql").write_text(sql, encoding="utf-8-sig")
        (self.folder / "01.sql").write_text("SELECT 1")
        for _ in range(2):
            startup_sql.run_startup_sql()
        options = {"no_parameters": True}
        expected = [
            call("SELECT pg_advisory_xact_lock(742183610521)"),
            call("SELECT 1", execution_options=options),
            call(sql, execution_options=options),
        ]
        self.assertEqual(self.execute.call_args_list, expected * 2)
        self.assertEqual(self.transaction.__exit__.call_args_list, [call(None, None, None)] * 2)

    def test_failure_aborts_transaction_and_prevents_serving(self):
        for name in ("01.sql", "02.sql"):
            (self.folder / name).write_text("SELECT 1")
        self.execute.side_effect = [None, ValueError("private SQL")]
        self.enterContext(
            patch(
                "src.config.settings.settings",
                return_value={
                    "server": {
                        "log_level": "INFO",
                        "log_dir": ".",
                        "operation_log_dir": ".",
                    }
                },
            )
        )
        self.enterContext(patch("src.utils.common_logger.setup_logging"))
        serve = self.enterContext(patch("uvicorn.run"))
        with self.assertRaisesRegex(RuntimeError, "01.sql") as caught:
            runpy.run_module("main", run_name="__main__")
        self.assertNotIn("private", str(caught.exception))
        self.assertIs(self.transaction.__exit__.call_args.args[0], ValueError)
        self.assertEqual(self.execute.call_count, 2)
        serve.assert_not_called()
