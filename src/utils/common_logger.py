"""Process-wide logging based on loguru.

``setup_logging`` is the single place that configures logging. It installs one loguru sink and
routes every record of the standard ``logging`` module (uvicorn, FastMCP, SQLAlchemy, httpx, ...)
into it, so the whole process prints one format with a UTC+8 timestamp.
"""
import inspect
import logging
import sys

from loguru import logger

from src.utils.constants import TZ_UTC_8

# Libraries that install their own handlers without a timestamp. setup_logging() removes those
# handlers so their records propagate to the root logger like every other library.
TAKEN_OVER_LOGGERS = ("uvicorn", "fastmcp")
LEVELS = ("TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL")
# Do not add {exception}: loguru appends the traceback itself, adding it here would print it twice.
LOG_FORMAT = ("<green>{time:YYYY-MM-DD HH:mm:ss.SSS Z}</green> | <level>{level: <8}</level> | "
              "<cyan>{extra[logger_name]}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
              "<level>{message}</level>")


class InterceptHandler(logging.Handler):
    """Forward standard logging records to loguru, keeping the real caller and the logger name."""

    def emit(self, record):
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


def setup_logging(level="INFO", sink=None, *, enqueue=True):
    """Format all logging through one loguru sink; ``level`` is the ``server.log_level`` value.

    Records go to the current ``sys.stderr`` unless ``sink`` is given. Returns the loguru handler id.
    Calling it again replaces the previous configuration.
    """
    name = str(level).strip().upper()
    if name not in LEVELS:
        raise ValueError(f"Invalid server.log_level {level!r}; expected one of {', '.join(LEVELS)}")
    logger.remove()
    handler_id = logger.add(sys.stderr if sink is None else sink, format=LOG_FORMAT, level=name,
                            enqueue=enqueue, backtrace=True, diagnose=False)
    logger.configure(patcher=_patch_record)
    root = logging.getLogger()
    for existing in [handler for handler in root.handlers if isinstance(handler, InterceptHandler)]:
        root.removeHandler(existing)
    root.addHandler(InterceptHandler())
    root.setLevel(logger.level(name).no)
    _take_over_library_loggers()
    return handler_id
