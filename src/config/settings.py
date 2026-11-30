"""Load a process-wide configuration snapshot from Nacos, or local environment."""
import os
from functools import lru_cache
from collections.abc import Mapping
import yaml


def fetch_config(addresses, namespace, data_id, group, username, password):
    import nacos
    auth = {"username": username, "password": password} if username else {}
    client = nacos.NacosClient(addresses, namespace=namespace, **auth)
    return client.get_config(data_id, group)


def load_settings(env, fetch=fetch_config):
    addresses = env.get("NACOS_SERVER_ADDRESSES")
    mode = env.get("BAIZE_CONFIG_SOURCE", "nacos" if addresses else "env")
    if mode == "env":
        return {key: env.get(key) for key in (
            "DATABASE_URL", "BAIZE_DIFY_URL", "BAIZE_SUBSCRIPTIONS_URL", "BAIZE_APPKEY_URL")}
    if mode != "nacos":
        raise ValueError("BAIZE_CONFIG_SOURCE must be nacos or env")
    data_id = env.get("NACOS_DATA_ID")
    if not data_id and env.get("env"):
        data_id = f"MCPMagenementService-{env['env']}.yaml"
    if not addresses or not data_id:
        raise ValueError("Nacos requires NACOS_SERVER_ADDRESSES and NACOS_DATA_ID or env")
    username, password = env.get("NACOS_USERNAME"), env.get("NACOS_PASSWORD")
    if bool(username) != bool(password):
        raise ValueError("Set both NACOS_USERNAME and NACOS_PASSWORD")
    payload = fetch(addresses, env.get("NACOS_NAMESPACE", ""), data_id,
                    env.get("NACOS_GROUP", "DEFAULT_GROUP"), username, password)
    try:
        config = yaml.safe_load(payload) if payload else None
    except yaml.YAMLError:
        raise ValueError("Invalid YAML in Nacos configuration") from None
    if not isinstance(config, Mapping):
        raise ValueError("Empty or invalid Nacos configuration")
    required_paths = {
        "BAIZE_DIFY_URL": ("mcp", "baizeagent", "url"),
        "BAIZE_SUBSCRIPTIONS_URL": ("mcp", "baizeagent", "subscribed"),
        "BAIZE_APPKEY_URL": ("mcp", "baizeagent", "apiKey"),
    }
    values = {}
    for key, path in required_paths.items():
        value = config
        for part in path:
            value = value.get(part) if isinstance(value, Mapping) else None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Missing Nacos field " + ".".join(path))
        values[key] = value
    database = config.get("database")
    for field in ("host", "port", "user", "password", "database"):
        if not isinstance(database, Mapping) or database.get(field) in (None, ""):
            raise ValueError(f"Missing Nacos field database.{field}")
    values["database"] = dict(database)
    return values


@lru_cache(maxsize=1)
def settings():
    return load_settings(os.environ)


def required(name):
    value = settings().get(name)
    if not value:
        raise RuntimeError(f"Missing configuration: {name}")
    return value


def database_url():
    config = settings()
    if "database" not in config:
        return required("DATABASE_URL")
    from sqlalchemy.engine import URL
    db = config["database"]
    return URL.create("postgresql+psycopg", username=db["user"], password=db["password"],
                      host=db["host"], port=int(db["port"]), database=db["database"])
