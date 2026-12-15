"""Tests for logging, HTTP diagnostics, redaction and error records."""
import io
import json
import logging
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from loguru import logger

from src.utils.common_logger import (
    LOG_FILE_NAME,
    OPERATION_FILE_NAME,
    InterceptHandler,
    _rotate_daily_or_full,
    console_sink,
    log_operation,
    setup_logging,
)
from src.utils.constants import TZ_UTC_8
from src.utils.request_diagnostics import MAX_BODY_BYTES, RequestDiagnostics


class Stream(io.StringIO):
    """Stand-in for sys.stderr whose terminal behaviour is chosen by the test."""

    def __init__(self, terminal):
        super().__init__()
        self.terminal = terminal

    def isatty(self):
        return self.terminal


class Message(str):
    """Loguru message carrying the record time the rotation rule inspects."""

    def __new__(cls, text, moment):
        message = super().__new__(cls, text)
        message.record = {"time": moment}
        return message


def run_log_directory(test):
    """Create an empty directory for a run log and remove it after the test.

    tempfile.TemporaryDirectory() is deliberately not used: Python 3.13 gives it a private ACL on
    Windows that a process inside a restricted sandbox cannot read back.
    """
    directory = Path(tempfile.gettempdir()) / f"baize-test-logging-{uuid4().hex}"
    directory.mkdir()
    test.addCleanup(remove_directory, directory)
    return directory


def remove_directory(directory):
    """Delete a directory holding a run log.

    The sink is stopped first because Windows cannot delete an open log file; a scanner may still hold
    freshly written files for a moment, so the removal is retried briefly.
    """
    logger.remove()
    for _ in range(5):
        try:
            shutil.rmtree(directory)
            return
        except OSError:
            time.sleep(0.2)
    shutil.rmtree(directory)


def read(path):
    return path.read_text(encoding="utf-8")


def backdate(path, moment):
    """Make ``path`` look like it was last written at ``moment``."""
    os.utime(path, (moment.timestamp(), moment.timestamp()))


def taken_over_loggers():
    """Loggers setup_logging() may reset, so the test can restore them afterwards."""
    managers = logging.Logger.manager.loggerDict
    return {name: lib for name, lib in managers.items()
            if isinstance(lib, logging.Logger) and name.startswith(("uvicorn", "fastmcp"))}


class LoggingTests(unittest.TestCase):
    def setUp(self):
        self.lines = []
        root = logging.getLogger()
        self.root_state = (list(root.handlers), root.level)
        self.library_state = {name: (list(lib.handlers), lib.propagate, lib.level)
                              for name, lib in taken_over_loggers().items()}
        self.addCleanup(self.restore)

    def restore(self):
        logger.remove()
        logger.add(sys.stderr)  # the default sink setup_logging() removed
        logger.configure(patcher=None)
        root = logging.getLogger()
        root.handlers[:] = self.root_state[0]
        root.setLevel(self.root_state[1])
        for name, (handlers, propagate, level) in self.library_state.items():
            lib = logging.getLogger(name)
            lib.handlers[:] = handlers
            lib.propagate = propagate
            lib.setLevel(level)

    def setup(self, level="DEBUG"):
        return setup_logging(level, sink=self.lines.append, enqueue=False)

    def test_records_carry_utc8_timestamp_and_caller(self):
        self.setup()
        before = datetime.now(TZ_UTC_8)
        logger.info("hello {}", "world")
        after = datetime.now(TZ_UTC_8)
        line, = self.lines
        stamp = datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_UTC_8)
        self.assertTrue(before.replace(microsecond=0) <= stamp <= after, line)
        self.assertEqual(line[19], ".")
        self.assertTrue(line[20:23].isdigit(), line)
        self.assertEqual(line[24:30], "+08:00")
        self.assertRegex(line,
            r"\| INFO +\| .*test_logging:test_records_carry_utc8_timestamp_and_caller:\d+ - hello world\n$")

    def test_standard_logging_is_intercepted(self):
        self.setup()
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "10.0.0.1:5", "GET", "/docs", "1.1", 200)
        line, = self.lines
        self.assertIn("| uvicorn.access:test_standard_logging_is_intercepted:", line)
        self.assertTrue(line.endswith(' - 10.0.0.1:5 - "GET /docs HTTP/1.1" 200\n'), line)

    def test_tracebacks_are_appended_once(self):
        self.setup()
        for log in (logger, logging.getLogger("sqlalchemy.engine")):
            try:
                1 / 0
            except ZeroDivisionError:
                log.exception("boom")
        self.assertEqual(len(self.lines), 2)
        for line, origin in zip(self.lines, ("test_logging", "sqlalchemy.engine")):
            self.assertRegex(line, r"\| (tests\.)?" + origin + r":\w+:\d+ - boom\n")
            self.assertIn(" - boom\nTraceback (most recent call last):", line)
            self.assertTrue(line.endswith("ZeroDivisionError: division by zero\n"), line)
            self.assertEqual(line.count("Traceback"), 1)

    def test_braces_in_messages_are_preserved(self):
        self.setup()
        logger.info("{'a': 1}")
        logging.getLogger("httpx").info("{'b': 2}")
        self.assertTrue(self.lines[0].endswith(" - {'a': 1}\n"), self.lines[0])
        self.assertTrue(self.lines[1].endswith(" - {'b': 2}\n"), self.lines[1])

    def test_level_filters_both_pipelines(self):
        self.setup("WARNING")
        logger.info("dropped")
        logging.getLogger("uvicorn.access").info("dropped too")
        logger.warning("kept")
        self.assertEqual(len(self.lines), 1, self.lines)
        self.assertTrue(self.lines[0].endswith(" - kept\n"))
        self.lines.clear()
        self.setup("debug")
        logger.debug("lower case config value")
        self.assertEqual(len(self.lines), 1, self.lines)
        self.assertTrue(self.lines[0].endswith(" - lower case config value\n"))

    def test_invalid_level_keeps_previous_configuration(self):
        self.setup()
        with self.assertRaisesRegex(ValueError, "server.log_level 'LOUD'.*DEBUG"):
            setup_logging("LOUD", sink=self.lines.append, enqueue=False)
        logger.info("still configured")
        self.assertEqual(len(self.lines), 1, self.lines)

    def test_self_configured_loggers_are_taken_over(self):
        for name in ("fastmcp", "uvicorn.access"):
            lib = logging.getLogger(name)
            lib.addHandler(logging.NullHandler())
            lib.propagate = False
            lib.setLevel(logging.INFO)
        self.setup()
        for name in ("fastmcp", "uvicorn.access"):
            lib = logging.getLogger(name)
            self.assertEqual((lib.handlers, lib.propagate, lib.level), ([], True, logging.NOTSET), name)
        logging.getLogger("fastmcp.tools").warning("through loguru")
        self.assertTrue(self.lines[0].endswith(" - through loguru\n"), self.lines[0])

    def test_setup_replaces_previous_configuration(self):
        first = self.setup()
        logger.info("once")
        self.lines.clear()
        second = self.setup("INFO")
        logger.info("twice")
        self.assertNotEqual(first, second)
        self.assertEqual(len(self.lines), 1, self.lines)
        self.assertTrue(self.lines[0].endswith(" - twice\n"))
        interceptors = [h for h in logging.getLogger().handlers if isinstance(h, InterceptHandler)]
        self.assertEqual(len(interceptors), 1)
        self.assertEqual(logging.getLogger().level, logging.INFO)

    def test_custom_standard_level_keeps_severity(self):
        self.setup("INFO")
        logging.getLogger("vendor").log(25, "notice")
        self.assertEqual(len(self.lines), 1, self.lines)
        self.assertTrue(self.lines[0].endswith(" - notice\n"))

    def use_stderr(self, terminal):
        """Replace sys.stderr with a stream that reports whether it is a terminal."""
        stderr, sys.stderr = sys.stderr, Stream(terminal)
        self.addCleanup(setattr, sys, "stderr", stderr)
        return sys.stderr

    def test_default_sink_writes_to_current_stderr(self):
        stderr, sys.stderr = sys.stderr, io.StringIO()
        self.addCleanup(setattr, sys, "stderr", stderr)
        terminal_id, file_id, operation_id = setup_logging("INFO", enqueue=False)
        logger.info("to stderr")
        self.assertIn(" - to stderr\n", sys.stderr.getvalue())
        self.assertIsNotNone(terminal_id)
        self.assertIsNone(file_id)
        self.assertIsNone(operation_id)

    def test_default_sink_queues_writes(self):
        setup_logging("INFO", sink=self.lines.append)
        logger.info("queued")
        logger.complete()
        self.assertEqual(len(self.lines), 1, self.lines)
        self.assertTrue(self.lines[0].endswith(" - queued\n"))


    def test_run_log_file_receives_every_record_without_colors(self):
        directory = run_log_directory(self) / "nested" / "logs"  # created together with the file
        stderr = self.use_stderr(terminal=False)
        terminal_id, file_id, operation_id = setup_logging("INFO", log_dir=directory, enqueue=False)
        self.assertIsNone(terminal_id)
        self.assertIsNotNone(file_id)
        logger.info("from loguru {}", 1)
        logging.getLogger("uvicorn.access").info("GET /docs")
        logger.complete()
        run_log = read(directory / LOG_FILE_NAME)
        lines = run_log.splitlines()
        self.assertEqual(len(lines), 2, run_log)
        for line in lines:
            self.assertRegex(
                line, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} \+08:00 \| INFO +\| [\w.]+:\w+:\d+ - .+$")
        self.assertTrue(lines[0].endswith(" - from loguru 1"), lines[0])
        self.assertIn("| uvicorn.access:", lines[1])
        self.assertTrue(lines[1].endswith(" - GET /docs"), lines[1])
        self.assertTrue(run_log.endswith("\n"))
        self.assertNotIn("\x1b", run_log)
        self.assertEqual(stderr.getvalue(), "")  # a redirected stderr is replaced by the run log
        self.assertEqual(sorted(path.name for path in directory.iterdir()),
                         sorted([LOG_FILE_NAME, OPERATION_FILE_NAME]))
        self.assertIsNotNone(operation_id)

    def test_operation_log_receives_only_operation_records(self):
        self.assertEqual(OPERATION_FILE_NAME, "operation.log")
        directory = run_log_directory(self)
        self.use_stderr(terminal=False)
        setup_logging("INFO", log_dir=directory, enqueue=False)
        logger.info("ordinary record")
        log_operation(operator="u001", action="import_tools_from_spec", status=201, error=None)
        log_operation(operator="u002", error="Invalid sort")  # a value with whitespace is quoted
        logger.complete()
        operation_log = read(directory / OPERATION_FILE_NAME)
        lines = operation_log.splitlines()
        self.assertEqual(len(lines), 2, operation_log)
        self.assertRegex(lines[0], r"^.+,\d{3} \[.+\] WARN \{")
        self.assertIn('"operator":"u001"', lines[0])
        self.assertIn('"error":"Invalid sort"', lines[1])
        self.assertNotIn("ordinary record", operation_log)

    def test_audit_survives_error_threshold(self):
        directory = run_log_directory(self)
        setup_logging("ERROR", log_dir=directory, enqueue=False)
        log_operation(operator="a\nb")
        self.assertEqual(len(read(directory / OPERATION_FILE_NAME).splitlines()), 1)

    def test_operation_log_can_use_its_own_directory(self):
        run_directory = run_log_directory(self)
        audit_directory = run_log_directory(self) / "audit"  # created together with the file
        self.use_stderr(terminal=False)
        setup_logging("INFO", log_dir=run_directory, operation_log_dir=audit_directory, enqueue=False)
        logger.info("ordinary record")
        log_operation(operator="u001")
        logger.complete()
        self.assertEqual([path.name for path in run_directory.iterdir()], [LOG_FILE_NAME])
        self.assertEqual([path.name for path in audit_directory.iterdir()], [OPERATION_FILE_NAME])
        self.assertIn('"operator":"u001"', read(audit_directory / OPERATION_FILE_NAME))
        self.assertIn(" - ordinary record\n", read(run_directory / LOG_FILE_NAME))

    def test_ide_console_and_file_receive_queued_records(self):
        directory = run_log_directory(self)
        stderr = self.use_stderr(terminal=False)
        setup_logging("INFO", sink=console_sink(), log_dir=directory)
        logger.info("business message")
        logging.getLogger("uvicorn.error").info("startup complete")
        logger.complete()
        for output in (stderr.getvalue(), read(directory / LOG_FILE_NAME)):
            self.assertEqual(output.count("business message"), 1)
            self.assertEqual(output.count("startup complete"), 1)

    def test_pipe_and_file_redirection(self):
        directory = run_log_directory(self)
        reader, writer = os.pipe()
        with os.fdopen(reader) as source, os.fdopen(writer, "w") as pipe:
            with patch.object(sys, "stderr", pipe):
                self.assertIs(console_sink(), pipe)
                console_sink().write("visible\n")
                pipe.flush()
                self.assertEqual(source.readline(), "visible\n")
        with (directory / "terminal.log").open("w") as file, patch.object(sys, "stderr", file):
            self.assertIsNone(console_sink())

    def test_interactive_terminal_keeps_receiving_records(self):
        directory = run_log_directory(self)
        stderr = self.use_stderr(terminal=True)
        terminal_id, file_id, operation_id = setup_logging("INFO", log_dir=directory, enqueue=False)
        self.assertIsNotNone(terminal_id)
        self.assertIsNotNone(file_id)
        logger.info("both outputs")
        logger.complete()
        self.assertIn(" - both outputs\n", stderr.getvalue())
        self.assertIn(" - both outputs\n", read(directory / LOG_FILE_NAME))

    def test_run_log_is_appended_to_across_restarts(self):
        directory = run_log_directory(self)
        self.use_stderr(terminal=False)
        setup_logging("INFO", log_dir=directory, enqueue=False)
        logger.info("first start")
        setup_logging("INFO", log_dir=directory, enqueue=False)
        logger.info("second start")
        logger.complete()
        self.assertEqual([line.rsplit(" - ", 1)[-1] for line in read(directory / LOG_FILE_NAME).splitlines()],
                         ["first start", "second start"])

    def test_unwritable_log_directory_stops_startup(self):
        blocker = run_log_directory(self) / "blocker"
        blocker.write_text("not a directory", encoding="utf-8")
        self.use_stderr(terminal=False)
        with self.assertRaises(OSError):
            setup_logging("INFO", log_dir=blocker, enqueue=False)
        self.assertFalse((blocker / LOG_FILE_NAME).exists())

    def test_run_log_rotates_on_a_new_day_and_keeps_the_log_extension(self):
        directory = run_log_directory(self)
        self.use_stderr(terminal=False)
        setup_logging("INFO", log_dir=directory, enqueue=False)
        current = directory / LOG_FILE_NAME
        logger.info("written yesterday")
        logger.complete()
        backdate(current, datetime.now(TZ_UTC_8) - timedelta(days=1))
        logger.info("written today")
        logger.complete()
        rotated, = [path for path in directory.iterdir()
                    if path.name not in (LOG_FILE_NAME, OPERATION_FILE_NAME)]
        self.assertRegex(rotated.name, r"^baize-mcp-manage\.\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_\d{6}\.log$")
        self.assertEqual(read(rotated).rstrip().rsplit(" - ", 1)[-1], "written yesterday")
        self.assertEqual(read(current).rstrip().rsplit(" - ", 1)[-1], "written today")

    def test_rotation_rule_starts_a_new_file_for_another_day_or_a_full_file(self):
        path = run_log_directory(self) / LOG_FILE_NAME
        now = datetime.now(TZ_UTC_8)
        with patch("src.utils.common_logger.LOG_MAX_BYTES", 12):
            path.write_text("x" * 10, encoding="utf-8")
            with path.open("a", encoding="utf-8") as file:
                self.assertFalse(_rotate_daily_or_full(Message("12", now), file))  # same day, still fits
                self.assertTrue(_rotate_daily_or_full(Message("123", now), file))  # one byte too many
                self.assertTrue(_rotate_daily_or_full(Message("中", now), file))
                backdate(path, now - timedelta(days=1))
                self.assertTrue(_rotate_daily_or_full(Message("", now), file))

    def test_expired_run_logs_are_removed_at_rotation(self):
        directory = run_log_directory(self)
        self.use_stderr(terminal=False)
        expired = directory / "baize-mcp-manage.2000-01-01_00-00-00_000000.log"
        expired.write_text("expired", encoding="utf-8")
        backdate(expired, datetime(2000, 1, 1, tzinfo=TZ_UTC_8))
        setup_logging("INFO", log_dir=directory, enqueue=False)
        current = directory / LOG_FILE_NAME
        logger.info("before rotation")
        logger.complete()
        self.assertTrue(expired.is_file())  # retention runs only when a file is rotated
        backdate(current, datetime.now(TZ_UTC_8) - timedelta(days=1))
        logger.info("after rotation")
        logger.complete()
        self.assertFalse(expired.exists())
        self.assertEqual(read(current).rstrip().rsplit(" - ", 1)[-1], "after rotation")


class RequestDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.error_directory = Path(directory.name)
        app = FastAPI()

        @app.post("/echo/{status}")
        async def echo(status: int, request: Request):
            body = await request.json()
            return JSONResponse({"value": body["value"]}, status_code=status)

        @app.get("/exception")
        async def exception():
            raise RuntimeError("simulated failure")

        transport = httpx.ASGITransport(app=RequestDiagnostics(app, self.error_directory),
                                        raise_app_exceptions=False)
        self.client = await self.enterAsyncContext(httpx.AsyncClient(transport=transport,
                                                                   base_url="http://test", trust_env=False))

    def failures(self):
        return [json.loads(path.read_text(encoding="utf-8")) for path in self.error_directory.glob("*.json")]

    async def test_debug_logs_parameters_without_consuming_request_or_exposing_secrets(self):
        with patch("src.utils.request_diagnostics.logger") as log:
            response = await self.client.post("/echo/200?tag=a&tag=b&api_key=hidden-key",
                                              json={"value": {"password": "hidden-password", "name": "demo"}},
                                              headers={"X-User-Id": "demo-user", "X-App-Id": "demo-app",
                                                       "Authorization": "Bearer hidden-header",
                                                       "Cookie": "session=hidden-cookie"})
        self.assertEqual(response.json()["value"]["password"], "hidden-password")
        log.debug.assert_called_once()
        raw = log.debug.call_args.args[1]
        record = json.loads(raw)
        self.assertEqual((record["method"], record["path"]), ("POST", "/echo/200"))
        self.assertEqual(record["query"], [["tag", "a"], ["tag", "b"], ["api_key", "[REDACTED]"]])
        self.assertEqual(record["body"], {"value": {"password": "[REDACTED]", "name": "demo"}})
        self.assertEqual(record["headers"], {"x-user-id": "demo-user", "x-app-id": "demo-app"})
        self.assertNotIn("hidden-header", raw)
        self.assertNotIn("hidden-cookie", raw)
        self.assertNotIn("hidden-password", raw)
        self.assertEqual(self.failures(), [])

    async def test_http_errors_and_unhandled_exception_each_write_one_record(self):
        response = await self.client.post("/echo/409", json={"value": "conflict"},
                                          headers={"x-user-id": "demo-user", "x-app-id": "demo-app",
                                                   "X-Api-Key": "hidden-key"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual((await self.client.get("/missing")).status_code, 404)
        self.assertEqual((await self.client.get("/exception")).status_code, 500)
        records = {record["status_code"]: record for record in self.failures()}
        self.assertEqual(set(records), {404, 409, 500})
        self.assertEqual(len(self.failures()), 3)
        self.assertEqual(records[409]["headers"], {"x-user-id": "demo-user", "x-app-id": "demo-app"})
        self.assertEqual(records[404]["headers"], {})
        self.assertEqual(records[409]["body"], {"value": "conflict"})
        self.assertEqual(records[500]["exception_type"], "RuntimeError")
        for record in records.values():
            self.assertTrue((self.error_directory / f"{record['request_id']}.json").is_file())

    async def test_large_request_reaches_handler_and_failure_records_size_limit(self):
        value = "a" * MAX_BODY_BYTES
        response = await self.client.post("/echo/422", json={"value": value})
        self.assertEqual(response.json()["value"], value)
        record, = self.failures()
        self.assertEqual(record["body_capture"], "size_limit")
        self.assertNotIn("body", record)
