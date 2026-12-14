"""Load the process-wide configuration snapshot from config.yaml, optionally through Nacos."""

import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import nacos
import yaml
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from src.utils.constants import TZ_SHANGHAI

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.yaml"
SERVICE_DIR = CONFIG_PATH.parent

DEFAULT_LOG_DIR = str(SERVICE_DIR / "applog" / "logs")
DEFAULT_SERVER = {
    "host": "127.0.0.1",
    "port": 8000,
    "log_level": "INFO",
    "context_path": "/baize-mcp-manage",
    "log_dir": DEFAULT_LOG_DIR,
    "operation_log_dir": DEFAULT_LOG_DIR,
}
DATABASE_FIELDS = ("host", "port", "user", "password", "database")
BAIZE_FIELDS = ("url", "subscribed", "apiKey")
POOL_FIELDS = ("pool_size", "max_overflow", "pool_timeout")
DEFAULT_POOL = {"pool_size": 20, "max_overflow": 20, "pool_timeout": 5}
DEFAULT_ACCOUNT_MIGRATION_CRON = "0 2 * * *"


def fetch_config(addresses, namespace, data_id, group, username, password) -> str | None:
    auth = {"username": username, "password": password} if username else {}
    client = nacos.NacosClient(addresses, namespace=namespace, **auth)
    return client.get_config(data_id, group)


def load_config(path=CONFIG_PATH) -> Mapping:
    """Read config.yaml from disk and return its mapping."""
    path = Path(path)
    if not path.is_file():
        raise RuntimeError(f"Missing configuration file: {path}")
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in {path.name}: {exc}") from None
    if not isinstance(document, Mapping):
        raise ValueError(f"Configuration file {path.name} must contain a YAML mapping")
    return document


def load_settings(config, fetch=None) -> dict:
    """Split settings by source: config.yaml holds the bootstrap sections, Nacos delivers the rest."""
    if not isinstance(config, Mapping):
        raise ValueError("Configuration must be a YAML mapping")
    nacos_section = config.get("nacos") or {}
    if not isinstance(nacos_section, Mapping):
        raise ValueError("Configuration section nacos must be a mapping")
    document = _remote_document(nacos_section, fetch_config if fetch is None else fetch)
    return {
        "server": _server(config.get("server")),
        "database": _database(document),
        "textwise": _textwise(document),
        "account_migration": _account_migration(document),
        "mcp": {"baizeagent": _baizeagent(document), "tool_secrets": _tool_secrets(document)},
    }


def _valid_optional_url(url):
    if not isinstance(url, str):
        return False
    if not url:
        return True
    parsed = urlsplit(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def _textwise(document):
    section = document.get("textwise", {})
    if not isinstance(section, Mapping):
        raise ValueError("textwise must be a mapping")
    url = section.get("url", "")
    if not _valid_optional_url(url):
        raise ValueError("textwise.url must be an HTTP service URL")
    return {"url": url}


def _account_migration(document):
    """Read the whole account_migration section from the active document, so url and cron share one source."""
    section = document.get("account_migration", {})
    if not isinstance(section, Mapping):
        raise ValueError("account_migration must be a mapping")
    cron = _account_migration_cron(section.get("cron", DEFAULT_ACCOUNT_MIGRATION_CRON))
    url = section.get("url", "")
    if not _valid_optional_url(url):
        raise ValueError("account_migration.url must be a full HTTP endpoint")
    return {"cron": cron, "url": url}


def _account_migration_cron(value):
    """Validate the 5-field crontab expression that schedules account migration."""
    label = "account_migration.cron must be a 5-field cron expression such as 0 2 * * *"
    if not isinstance(value, str) or len(value.split()) != 5:
        raise ValueError(label)
    try:
        CronTrigger.from_crontab(value, timezone=TZ_SHANGHAI)
    except ValueError as exc:
        raise ValueError(f"{label} ({exc})") from None
    return " ".join(value.split())


def _tool_secrets(document):
    mcp = document.get("mcp")
    section = mcp.get("tool_secrets", {}) if isinstance(mcp, Mapping) else {}
    if not isinstance(section, Mapping):
        raise ValueError("mcp.tool_secrets must be a mapping")
    result = {}
    for name, entry in section.items():
        label = f"mcp.tool_secrets.{name}"
        if not isinstance(name, str) or not isinstance(entry, Mapping):
            raise ValueError("mcp.tool_secrets entries must be named mappings")
        value = entry.get("value")
        if not isinstance(value, str) or not value or any(c in value for c in "\r\n"):
            raise ValueError(f"{label}.value must be a non-empty header value")
        for key in ("allowed_authors", "allowed_targets"):
            if not isinstance(entry.get(key), list) or not all(isinstance(v, str) and v for v in entry[key]):
                raise ValueError(f"{label}.{key} must be a list of strings")
        result[name] = {
            "value": value,
            "allowed_authors": list(entry["allowed_authors"]),
            "allowed_targets": list(entry["allowed_targets"]),
        }
    return result


def _remote_document(nacos_config, fetch):
    addresses = _required_text(nacos_config, "server_addresses", "nacos.server_addresses")
    data_id = _optional_text(nacos_config, "data_id", None)
    if not data_id:
        environment = _optional_text(nacos_config, "environment", None)
        if not environment:
            raise ValueError("Set nacos.data_id or nacos.environment")
        data_id = f"MCPMagenementService-{environment}.yaml"
    namespace = _optional_text(nacos_config, "namespace", "")
    group = _optional_text(nacos_config, "group", "DEFAULT_GROUP") or "DEFAULT_GROUP"
    username = _optional_text(nacos_config, "username", None)
    password = _optional_text(nacos_config, "password", None)
    if bool(username) != bool(password):
        raise ValueError("Set both nacos.username and nacos.password")
    payload = fetch(addresses, namespace, data_id, group, username, password)
    try:
        document = yaml.safe_load(payload) if payload else None
    except yaml.YAMLError:
        raise ValueError("Invalid YAML in Nacos configuration") from None
    if not isinstance(document, Mapping):
        raise ValueError("Empty or invalid Nacos configuration")
    return document


def _server(section):
    if section is None:
        return dict(DEFAULT_SERVER)
    if not isinstance(section, Mapping):
        raise ValueError("Configuration section server must be a mapping")
    host = section.get("host", DEFAULT_SERVER["host"])
    if not isinstance(host, str) or not host.strip():
        raise ValueError("Missing configuration field server.host")
    port = section.get("port", DEFAULT_SERVER["port"])
    if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
        raise ValueError("server.port must be an integer between 1 and 65535")
    log_level = section.get("log_level", DEFAULT_SERVER["log_level"])
    if not isinstance(log_level, str) or not log_level.strip():
        raise ValueError("server.log_level must be a non-empty string")
    path = section.get("context_path", DEFAULT_SERVER["context_path"])
    if (
        not isinstance(path, str)
        or not re.fullmatch(r"/?[A-Za-z0-9._~-]+(?:/[A-Za-z0-9._~-]+)*/?", path)
        or any(segment in {".", ".."} for segment in path.split("/"))
    ):
        raise ValueError("server.context_path must contain non-empty URL path segments without dot segments")
    log_dir = _log_dir(section.get("log_dir"), "server.log_dir")
    # The operation log shares the run log directory unless its own directory is configured.
    operation_log_dir = _log_dir(section.get("operation_log_dir"), "server.operation_log_dir", log_dir)
    return {
        "host": host.strip(),
        "port": port,
        "log_level": log_level.strip(),
        "context_path": "/" + path.strip("/"),
        "log_dir": log_dir,
        "operation_log_dir": operation_log_dir,
    }


def _log_dir(value, label, default=DEFAULT_LOG_DIR):
    """Resolve a log directory: an absolute path is kept, a relative one sits under the service directory."""
    if value is None:
        return default
    # Braces would be expanded by loguru as time placeholders in the file path.
    if not isinstance(value, str) or not value.strip() or any(char in value for char in "{}"):
        raise ValueError(f"{label} must be a non-empty directory path without braces")
    directory = Path(value.strip())
    return str(directory if directory.is_absolute() else SERVICE_DIR / directory)


def _database(document):
    section = document.get("database")
    if not isinstance(section, Mapping):
        raise ValueError("Missing configuration section database")
    pool = _pool(section)
    url = section.get("url")
    if url is not None:
        if not isinstance(url, str) or not url.strip():
            raise ValueError("database.url must be a non-empty string")
        url = url.strip()
        _reject_pool_in_url(url)
        return {"url": url, **pool}
    values = {}
    for field in DATABASE_FIELDS:
        value = section.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"Missing configuration field database.{field}")
        if field == "port":
            if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 65536:
                raise ValueError("database.port must be an integer between 1 and 65535")
            values[field] = value
        elif not isinstance(value, str):
            raise ValueError(f"database.{field} must be a string")
        else:
            values[field] = value if field == "password" else value.strip()
    values.update(pool)
    return values


def _pool(section):
    """Validate the optional database.pool_* fields, filling in defaults."""
    result = {}
    for field in POOL_FIELDS:
        value = section.get(field)
        result[field] = _pool_value(field, DEFAULT_POOL[field] if value is None else value)
    return result


def _pool_value(field, value):
    label = f"database.{field}"
    if field == "pool_timeout":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 300:
            raise ValueError(f"{label} must be a number greater than 0 and at most 300")
        return value
    minimum = 1 if field == "pool_size" else 0
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= 1000:
        raise ValueError(f"{label} must be an integer between {minimum} and 1000")
    return value


def _reject_pool_in_url(url):
    """Refuse pool options in database.url; they must go through database.pool_* instead."""
    try:
        query = make_url(url).query
    except ArgumentError as exc:
        raise ValueError("database.url must be a valid SQLAlchemy URL") from exc
    duplicated = sorted(set(query) & set(POOL_FIELDS))
    if duplicated:
        raise ValueError(
            "database.url must not contain pool options " + ", ".join(duplicated) + "; set database.<option> instead"
        )


def _baizeagent(document):
    section = document.get("mcp")
    baize = section.get("baizeagent") if isinstance(section, Mapping) else None
    if not isinstance(baize, Mapping):
        raise ValueError("Missing configuration section mcp.baizeagent")
    values = {}
    for field in BAIZE_FIELDS:
        value = baize.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Missing configuration field mcp.baizeagent.{field}")
        values[field] = value.strip()
    return values


def _required_text(section, key, label):
    value = section.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing configuration field {label}")
    return value.strip()


def _optional_text(section, key, default):
    value = section.get(key)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError(f"Configuration field {key} must be a string")
    return value


@lru_cache(maxsize=1)
def settings() -> dict:
    return load_settings(load_config())


def required(*path) -> str:
    value = settings()
    for part in path:
        value = value.get(part) if isinstance(value, Mapping) else None
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("Missing configuration: " + ".".join(path))
    return value


def database_url() -> URL | str:
    database = settings()["database"]
    if "url" in database:
        return database["url"]
    return URL.create(
        "postgresql+psycopg",
        username=database["user"],
        password=database["password"],
        host=database["host"],
        port=database["port"],
        database=database["database"],
    )


def pool_options() -> dict:
    """Return the create_engine() keyword arguments for the database connection pool."""
    database = settings()["database"]
    return {field: database[field] for field in POOL_FIELDS}
