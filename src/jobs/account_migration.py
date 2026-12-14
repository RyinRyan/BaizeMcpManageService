"""Scheduled migration of resource authors and historical usage identities."""

from contextlib import closing

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.pool import NullPool

from src.config.settings import database_url
from src.database.mapper.account_mapper import account_pages, apply_changes
from src.jobs.account_lookup import lookup
from src.utils.common_logger import logger
from src.utils.constants import TZ_SHANGHAI, TZ_UTC_8
from src.utils.outbound import sync_client
from src.utils.telemetry import JOB_SUCCESS, stage
from src.utils.time_util import date_format

# Stable bigint shared by every instance using this database.
ACCOUNT_MIGRATION_LOCK = 0x4241495A454D4350


def migrate(conn: Connection, client: httpx.Client, url: str) -> int:
    updated = 0
    with closing(account_pages(conn)) as pages:
        for page in pages:
            accounts = [item for item in page if item.strip()]
            if accounts and (mapping := lookup(client, url, accounts)):
                updated += apply_changes(conn, mapping)
    return updated


def run_migration(url: str) -> int | None:
    engine = create_engine(database_url(), poolclass=NullPool, hide_parameters=True)
    try:
        with stage("account.migrate"), engine.connect() as conn:
            count = migrate_if_available(conn, url)
            if count is not None:
                JOB_SUCCESS.set_to_current_time()
            return count
    finally:
        engine.dispose()


def migrate_if_available(conn, url) -> int | None:
    params = {"key": ACCOUNT_MIGRATION_LOCK}
    try:
        with conn.begin():
            acquired = conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), params)
    except BaseException:
        # The server may have granted the lock before a transport/commit failure.
        conn.invalidate()
        raise
    if not acquired:
        logger.info("Account migration already running on another instance")
        return None
    try:
        with sync_client(url, timeout=30) as client:
            count = migrate(conn, client, url)
        logger.info("Account migration updated {} rows", count)
        return count
    finally:
        if not conn.invalidated:
            try:
                with conn.begin():
                    if not conn.scalar(text("SELECT pg_advisory_unlock(:key)"), params):
                        raise RuntimeError("Account migration session lost its lock")
            except BaseException:
                conn.invalidate()
                raise


JOB_ID = "account_migration"


def start_scheduler(config) -> BackgroundScheduler | None:
    """Register the migration job and report its schedule in the startup log."""
    if not config.get("url"):
        logger.warning("Account migration scheduler disabled: account_migration.url is empty")
        return None
    scheduler = BackgroundScheduler(timezone=TZ_SHANGHAI)
    trigger = CronTrigger.from_crontab(config["cron"], timezone=TZ_SHANGHAI)
    scheduler.add_job(
        run_migration, trigger, id=JOB_ID, args=[config["url"]], max_instances=1, coalesce=True, misfire_grace_time=3600
    )
    scheduler.start()
    job = scheduler.get_job(JOB_ID)
    if job is None or job.next_run_time is None:
        scheduler.shutdown()
        raise RuntimeError("Missing migration schedule")
    next_run = job.next_run_time.astimezone(TZ_UTC_8)
    # The lookup URL is an internal address and is deliberately left out of the log.
    logger.info(
        "Account migration scheduler started: job={} cron='{}' timezone={} next_run={}",
        JOB_ID,
        config["cron"],
        TZ_SHANGHAI,
        next_run.strftime(date_format),
    )
    return scheduler
