"""Load the process-wide configuration snapshot from config.yaml, optionally through Nacos."""
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

import yaml

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.yaml"

DEFAULT_SERVER = {"host": "127.0.0.1", "port": 8000, "log_level": "INFO"}
DATABASE_FIELDS = ("host", "port", "user", "password", "database")
BAIZE_FIELDS = ("url", "subscribed", "apiKey")


def fetch_config(addresses, namespace, data_id, group, username, password):
    import nacos
    auth = {"username": username, "password": password} if username else {}
    client = nacos.NacosClient(addresses, namespace=namespace, **auth)
    return client.get_config(data_id, group)


def load_config(path=CONFIG_PATH):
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


def load_settings(config, fetch=fetch_config):
    """Normalize a config.yaml mapping into server, database and mcp sections."""
    if not isinstance(config, Mapping):
        raise ValueError("Configuration must be a YAML mapping")
    nacos = config.get("nacos") or {}
    if not isinstance(nacos, Mapping):
        raise ValueError("Configuration section nacos must be a mapping")
    document = _remote_document(nacos, fetch) if _nacos_enabled(nacos) else config
    return {"server": _server(config.get("server")),
            "database": _database(document),
            "mcp": {"baizeagent": _baizeagent(document), "tool_secrets": _tool_secrets(document)}}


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
        if not isinstance(value, str) or not value or "\r" in value or "\n" in value:
            raise ValueError(f"{label}.value must be a non-empty header value")
        for key in ("allowed_authors", "allowed_targets"):
            if not isinstance(entry.get(key), list) or not all(isinstance(v, str) and v for v in entry[key]):
                raise ValueError(f"{label}.{key} must be a list of strings")
        result[name] = {"value": value, "allowed_authors": list(entry["allowed_authors"]),
                        "allowed_targets": list(entry["allowed_targets"])}
    return result


def _nacos_enabled(nacos):
    enabled = nacos.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("nacos.enabled must be true or false")
    return enabled


def _remote_document(nacos, fetch):
    addresses = _required_text(nacos, "server_addresses", "nacos.server_addresses")
    data_id = _optional_text(nacos, "data_id", None)
    if not data_id:
        environment = _optional_text(nacos, "environment", None)
        if not environment:
            raise ValueError("Set nacos.data_id or nacos.environment")
        data_id = f"MCPMagenementService-{environment}.yaml"
    namespace = _optional_text(nacos, "namespace", "")
    group = _optional_text(nacos, "group", "DEFAULT_GROUP") or "DEFAULT_GROUP"
    username = _optional_text(nacos, "username", None)
    password = _optional_text(nacos, "password", None)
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
    return {"host": host.strip(), "port": port, "log_level": log_level.strip()}


def _database(document):
    section = document.get("database")
    if not isinstance(section, Mapping):
        raise ValueError("Missing configuration section database")
    url = section.get("url")
    if url is not None:
        if not isinstance(url, str) or not url.strip():
            raise ValueError("database.url must be a non-empty string")
        return {"url": url.strip()}
    values = {}
    for field in DATABASE_FIELDS:
        value = section.get(field)
        if value is None or value == "" or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"Missing configuration field database.{field}")
        if field == "port":
            if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 65536:
                raise ValueError("database.port must be an integer between 1 and 65535")
            values[field] = value
        elif not isinstance(value, str):
            raise ValueError(f"database.{field} must be a string")
        else:
            values[field] = value if field == "password" else value.strip()
    return values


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
def settings():
    return load_settings(load_config())


def required(*path):
    value = settings()
    for part in path:
        value = value.get(part) if isinstance(value, Mapping) else None
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("Missing configuration: " + ".".join(path))
    return value


def database_url():
    database = settings()["database"]
    if "url" in database:
        return database["url"]
    from sqlalchemy.engine import URL
    return URL.create("postgresql+psycopg", username=database["user"], password=database["password"],
                      host=database["host"], port=database["port"], database=database["database"])
