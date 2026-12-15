"""Process-wide logging based on loguru.

``setup_logging`` is the single place that configures logging. It installs the loguru sinks for the
terminal, for the rotating run log file and for the operation log file, and routes every record of
the standard ``logging`` module (uvicorn, FastMCP, SQLAlchemy, httpx, ...) into them, so the whole
process writes one format with a UTC+8 timestamp.
"""

import inspect
import json
import logging
import os
import stat
import sys
from datetime import datetime
from pathlib import Path
from typing import TextIO

from loguru import logger

from src.utils.constants import TZ_UTC_8

# Libraries that install their own handlers without a timestamp. setup_logging() removes those
# handlers so their records propagate to the root logger like every other library.
TAKEN_OVER_LOGGERS = ("uvicorn", "fastmcp")
LEVELS = ("TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL")
# Do not add {exception}: loguru appends the traceback itself, adding it here would print it twice.
LOG_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS Z}</green> | <level>{level: <8}</level> | "
    "<cyan>{extra[logger_name]}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
    "<level>{message}</level>"
)
# Run log file written under server.log_dir. loguru renames a rotated file to
# "<name>.<creation time>.log", so every file in the directory still matches the platform's "*.log".
LOG_FILE_NAME = "baize-mcp-manage.log"
LOG_MAX_BYTES = 100 * 1024 * 1024
LOG_RETENTION = "30 days"
OPERATION_FILE_NAME = "operation.log"
OPERATION_FORMAT = "{time:YYYY-MM-DD HH:mm:ss,SSS} [{thread.name}] WARN {message}"


class InterceptHandler(logging.Handler):
    """Forward standard logging records to loguru, keeping the real caller and the logger name."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        frame, depth = inspect.currentframe(), 0
        while frame and (depth == 0 or frame.f_code.co_filename == logging.__file__):
            frame = frame.f_back
            depth += 1
        message = record.getMessage() + ("\n" + record.stack_info if record.stack_info else "")
        logger.bind(logger_name=record.name).opt(depth=depth, exception=record.exc_info).log(level, message)


def _patch_record(record):
    """Pin the timestamp to UTC+8 and expose the originating logger name as ``extra[logger_name]``."""
    record["time"] = record["time"].astimezone(TZ_UTC_8)
    record["extra"].setdefault("logger_name", record["name"])


def _take_over_library_loggers():
    prefixes = tuple(name + "." for name in TAKEN_OVER_LOGGERS) + TAKEN_OVER_LOGGERS
    names = [name for name in logging.Logger.manager.loggerDict if name.startswith(prefixes)]
    for name in names:
        taken = logging.getLogger(name)
        taken.handlers.clear()
        taken.propagate = True
        taken.setLevel(logging.NOTSET)


def _rotate_daily_or_full(message, file):
    """Start a new file once a record belongs to another UTC+8 day or would push the file past LOG_MAX_BYTES."""
    file.seek(0, os.SEEK_END)
    last_write = datetime.fromtimestamp(os.fstat(file.fileno()).st_mtime, TZ_UTC_8)
    day = message.record["time"].astimezone(TZ_UTC_8).date()
    return last_write.date() != day or file.tell() + len(message.encode("utf-8")) > LOG_MAX_BYTES


def console_sink() -> TextIO | None:
    """Keep IDE streams and pipes visible without duplicating app.sh file redirection."""
    stream = sys.stderr
    if stream is None or getattr(stream, "closed", False):
        return None
    try:
        mode = os.fstat(stream.fileno()).st_mode
    except (AttributeError, OSError, ValueError):
        return stream
    return None if stat.S_ISREG(mode) else stream


def _is_terminal(stream):
    """True when ``stream`` is shown to a person; False when it is redirected, for example to terminal.log."""
    isatty = getattr(stream, "isatty", None)
    try:
        return callable(isatty) and bool(isatty())
    except (ValueError, OSError):
        return False


def log_operation(**fields) -> None:
    """Emit a single JSON line, escaping control characters in client input."""
    logger.bind(operation=True).warning(json.dumps(fields, ensure_ascii=False, separators=(",", ":")))


def setup_logging(level="INFO", sink=None, log_dir=None, operation_log_dir=None, *, enqueue=True) -> tuple:
    """Format all logging through loguru sinks; ``level`` is the ``server.log_level`` value.

    Records go to ``<log_dir>/LOG_FILE_NAME`` when ``log_dir`` is given, and the records written by
    ``log_operation`` go to ``<operation_log_dir>/OPERATION_FILE_NAME``; without ``operation_log_dir``
    the operation log shares the run log directory. The terminal receives everything through ``sink``
    when it is given, otherwise through the current ``sys.stderr`` unless the run log file replaces it
    and stderr is redirected. Returns the loguru handler ids as ``(terminal, run log, operation log)``;
    a sink that was not installed is ``None``. Calling it again replaces the previous configuration.
    """
    name = str(level).strip().upper()
    if name not in LEVELS:
        raise ValueError(f"Invalid server.log_level {level!r}; expected one of {', '.join(LEVELS)}")
    logger.remove()
    options = {"format": LOG_FORMAT, "level": name, "enqueue": enqueue, "backtrace": True, "diagnose": False}
    terminal_target = sink
    file_target = None if not log_dir else Path(log_dir) / LOG_FILE_NAME
    if terminal_target is None and (file_target is None or _is_terminal(sys.stderr)):
        terminal_target = sys.stderr
    terminal_id = None if terminal_target is None else logger.add(terminal_target, **options)
    file_id = operation_id = None
    # A directory that cannot be created or opened must stop the service: the log files are the output
    # the log platform collects.
    file_options = {**options, "rotation": _rotate_daily_or_full, "retention": LOG_RETENTION, "encoding": "utf-8"}
    if file_target is not None:
        file_id = logger.add(file_target, **file_options)
    if directory := operation_log_dir or log_dir:
        operation_target = Path(directory) / OPERATION_FILE_NAME
        operation_id = logger.add(
            operation_target,
            **{
                **file_options,
                "level": 0,
                "format": OPERATION_FORMAT,
                "filter": lambda record: record["extra"].get("operation") is True,
            },
        )
    logger.configure(patcher=_patch_record)
    root = logging.getLogger()
    for existing in [handler for handler in root.handlers if isinstance(handler, InterceptHandler)]:
        root.removeHandler(existing)
    root.addHandler(InterceptHandler())
    root.setLevel(logger.level(name).no)
    _take_over_library_loggers()
    return terminal_id, file_id, operation_id
