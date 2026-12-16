"""Replay reviewed PostgreSQL changes before starting the HTTP server."""

from pathlib import Path

from src.database.conn import get_engine
from src.database.diagnostics import database_diagnostics
from src.utils.common_logger import logger

SQL_DIR = Path(__file__).resolve().parents[2] / "resouces" / "sql"


def run_startup_sql() -> None:
    current = SQL_DIR
    try:
        scripts = sorted(
            (p for p in SQL_DIR.iterdir() if p.suffix.lower() == ".sql" and p.is_file()), key=lambda p: p.name
        )
        if not scripts:
            return
        with get_engine().begin() as conn:
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(742183610521)")
            for current in scripts:
                sql = current.read_text(encoding="utf-8-sig").strip()
                if sql:
                    logger.info("Running startup SQL file {}", current.name)
                    conn.exec_driver_sql(sql, execution_options={"no_parameters": True})
        logger.info("Startup SQL committed.")
    except Exception as exc:
        # Driver exception messages can include complete SQL statements and row values.
        error = f"Startup SQL failed at {current.name} ({type(exc).__name__})"
        logger.error("{} {}", error, database_diagnostics(exc))
        raise RuntimeError(error) from None
