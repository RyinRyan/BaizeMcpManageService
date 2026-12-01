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
        self.assertRegex(line, r"\| INFO +\| .*test_logging:test_records_carry_utc8_timestamp_and_caller:\d+ - hello world\n$")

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
