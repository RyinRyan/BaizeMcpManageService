"""Logging setup and HTTP request diagnostics: format, takeover of library loggers, redaction and error records."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.utils.request_diagnostics import MAX_BODY_BYTES, RequestDiagnostics

import io
import logging
import sys
import unittest
from datetime import datetime

from loguru import logger

from src.utils.common_logger import InterceptHandler, setup_logging
from src.utils.constants import TZ_UTC_8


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

    def test_default_sink_writes_to_current_stderr(self):
        stderr, sys.stderr = sys.stderr, io.StringIO()
        self.addCleanup(setattr, sys, "stderr", stderr)
        setup_logging("INFO", enqueue=False)
        logger.info("to stderr")
        self.assertIn(" - to stderr\n", sys.stderr.getvalue())

    def test_default_sink_queues_writes(self):
        setup_logging("INFO", sink=self.lines.append)
        logger.info("queued")
        logger.complete()
        self.assertEqual(len(self.lines), 1, self.lines)
        self.assertTrue(self.lines[0].endswith(" - queued\n"))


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
