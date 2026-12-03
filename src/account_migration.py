"""Scheduled migration of resource authors and historical usage identities."""
import httpx

from src.utils.outbound import outbound_options
from sqlalchemy import case, select, text, union, update

from src.database.table.baize_table import BaizeServerUsage, BaizeTool
from src.database.table.mcp_crud import McpMarketUsage, McpServer, McpTool
from src.utils.common_logger import logger
from src.utils.constants import TZ_UTC_8, TZ_SHANGHAI
from src.utils.time_util import date_format

COLUMNS = (McpTool.author, McpServer.author, BaizeTool.author,
           McpMarketUsage.user_id, BaizeServerUsage.user_id)


# Stable bigint shared by every instance using this database.
ACCOUNT_MIGRATION_LOCK = 0x4241495A454D4350


def lookup(client, url, accounts):
    response = client.post(url, json={"accountList": accounts})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or type(payload.get("code")) is not int or payload["code"] < 0:
        raise ValueError("Account lookup failed")
    if not isinstance(payload.get("data"), list):
        raise ValueError("Invalid account lookup data")
    requested = {value.lower() for value in accounts}
    changes = {}
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        old = item.get("old_w3account", item.get("oldW3Account"))
        new = item.get("new_w3account", item.get("newW3Account"))
        if not isinstance(old, str) or not isinstance(new, str) or not new.strip():
            continue
        key = old.lower()
        if key in requested and key != new.lower():
            if key in changes and changes[key] != new:
                raise ValueError("Conflicting account mappings")
            changes[key] = new
    return {value: changes[value.lower()] for value in accounts if value.lower() in changes}


def migrate(conn, client, url):
    with conn.begin():
        accounts = conn.scalars(union(*(select(col).where(col.is_not(None)) for col in COLUMNS))).all()
    accounts = sorted(account for account in accounts if account.strip())
    updated = 0
    for offset in range(0, len(accounts), 1000):
        mapping = lookup(client, url, accounts[offset:offset + 1000])
        if mapping:
            with conn.begin():
                for col in COLUMNS:
                    stmt = update(col.class_).where(col.in_(mapping)).values(
                        {col: case(mapping, value=col, else_=col)})
                    updated += conn.execute(stmt).rowcount
    return updated


def run_migration(url):
    from src.database.conn import engine

    with engine.connect() as conn:
        return migrate_if_available(conn, url)


def migrate_if_available(conn, url):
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
        with httpx.Client(timeout=30, **outbound_options(url)) as client:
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


def start_scheduler(config):
    """Register the migration job and report its schedule in the startup log."""
    if not config.get("url"):
        logger.warning("Account migration scheduler disabled: account_migration.url is empty")
        return None
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger

    scheduler = BackgroundScheduler(timezone=TZ_SHANGHAI)
    trigger = CronTrigger.from_crontab(config["cron"], timezone=TZ_SHANGHAI)
    scheduler.add_job(run_migration, trigger, id=JOB_ID, args=[config["url"]],
                      max_instances=1, coalesce=True, misfire_grace_time=3600)
    scheduler.start()
    next_run = scheduler.get_job(JOB_ID).next_run_time.astimezone(TZ_UTC_8)
    # The lookup URL is an internal address and is deliberately left out of the log.
    logger.info("Account migration scheduler started: job={} cron='{}' timezone={} next_run={}",
                JOB_ID, config["cron"], TZ_SHANGHAI, next_run.strftime(date_format))
    return scheduler
