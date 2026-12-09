"""Test bootstrap and Nacos configuration loading, validation, and pool options."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import yaml

from src.config.settings import SERVICE_DIR, load_config, load_settings


def local_config():
    """config.yaml content: only the bootstrap sections, everything else is delivered by Nacos."""
    return {"server": {"host": "0.0.0.0", "port": 9000, "log_level": "debug"},
            "nacos": {"server_addresses": "n", "data_id": "service"}}


def remote_document():
    """The document Nacos delivers for a complete deployment."""
    return {
        "database": {"url": "postgresql+psycopg://remote"},
        "mcp": {"baizeagent": {"url": "https://dify.local/v1", "subscribed": "https://id.local/sub",
                               "apiKey": "https://id.local/key"}},
    }


def load(config, remote=None, fetch=None):
    """Call load_settings() with a Nacos stub that delivers `remote`."""
    stub = fetch if fetch is not None else Mock(return_value=yaml.safe_dump(
        remote_document() if remote is None else remote))
    return load_settings(config, stub)


class ConfigTests(unittest.TestCase):
    def test_sources_are_split_by_section(self):
        config = local_config()
        # Sections owned by Nacos are ignored when they also appear in config.yaml.
        config.update({"database": {"url": "postgresql+psycopg://local"},
                       "textwise": {"url": "https://local.example"},
                       "account_migration": {"url": "https://local.example/lookup", "cron": "0 3 * * *"},
                       "mcp": {"baizeagent": {"url": "u", "subscribed": "s", "apiKey": "k"}}})
        result = load(config)
        self.assertEqual(result["server"], {"host": "0.0.0.0", "port": 9000, "log_level": "debug",
                                            "context_path": "/baize-mcp-manage",
                                            "log_dir": str(SERVICE_DIR / "applog" / "logs"),
                                            "operation_log_dir": str(SERVICE_DIR / "applog" / "logs")})
        self.assertEqual(result["database"]["url"], "postgresql+psycopg://remote")
        self.assertEqual(result["textwise"], {"url": ""})
        self.assertEqual(result["account_migration"], {"cron": "0 2 * * *", "url": ""})
        self.assertEqual(result["mcp"]["baizeagent"]["apiKey"], "https://id.local/key")

    def test_context_path(self):
        config = local_config()
        for path in ("/apps/service", "apps/service", "/apps/service/"):
            config["server"]["context_path"] = path
            remote = {**remote_document(), "server": {"context_path": "/ignored"}}
            self.assertEqual(load(config, remote)["server"]["context_path"], "/apps/service")
        for path in (None, False, "", "/", "//apps", "apps//service", "../app", "/a/./b", "bad path",
                     "/a?b", "/a#b", "/a%2fb", "https://host/app"):
            config["server"]["context_path"] = path
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "server.context_path"):
                load(config)

    def test_log_dir(self):
        config = local_config()
        # A relative directory is anchored at the service directory, whatever the working directory is.
        self.assertEqual(load(config)["server"]["log_dir"], str(SERVICE_DIR / "applog" / "logs"))
        config["server"]["log_dir"] = " ./var/log/baize "
        self.assertEqual(load(config)["server"]["log_dir"], str(SERVICE_DIR / "var" / "log" / "baize"))
        absolute = Path(tempfile.gettempdir()).resolve() / "baize-logs"
        config["server"]["log_dir"] = str(absolute)
        self.assertEqual(load(config)["server"]["log_dir"], str(absolute))
        # A null value selects the default, like the other optional server fields.
        config["server"]["log_dir"] = None
        self.assertEqual(load(config)["server"]["log_dir"], str(SERVICE_DIR / "applog" / "logs"))
        self.assertEqual(load({"nacos": config["nacos"]})["server"]["log_dir"],
                         str(SERVICE_DIR / "applog" / "logs"))
        for bad in ("", "   ", 3, True, ["logs"], "{time}/logs", "logs/{app}"):
            config["server"]["log_dir"] = bad
            with self.subTest(log_dir=bad), \
                    self.assertRaisesRegex(ValueError, "server.log_dir must be a non-empty directory path"):
                load(config)

    def test_operation_log_dir(self):
        config = local_config()
        default = str(SERVICE_DIR / "applog" / "logs")
        # Without a directory of its own, the operation log follows the run log directory.
        self.assertEqual(load(config)["server"]["operation_log_dir"], default)
        absolute = str(Path(tempfile.gettempdir()).resolve() / "baize-logs")
        config["server"]["log_dir"] = absolute
        self.assertEqual(load(config)["server"]["operation_log_dir"], absolute)
        config["server"]["operation_log_dir"] = " ./audit/ops "
        server = load(config)["server"]
        self.assertEqual(server["operation_log_dir"], str(SERVICE_DIR / "audit" / "ops"))
        self.assertEqual(server["log_dir"], absolute)
        # A null value selects the run log directory again.
        config["server"]["operation_log_dir"] = None
        self.assertEqual(load(config)["server"]["operation_log_dir"], absolute)
        self.assertEqual(load({"nacos": config["nacos"]})["server"]["operation_log_dir"], default)
        for bad in ("", "   ", 3, True, ["logs"], "{time}/logs"):
            config["server"]["operation_log_dir"] = bad
            with self.subTest(operation_log_dir=bad), self.assertRaisesRegex(
                    ValueError, "server.operation_log_dir must be a non-empty directory path"):
                load(config)

    def test_nacos_is_always_consulted(self):
        fetch = Mock(return_value=yaml.safe_dump(remote_document()))
        load_settings(local_config(), fetch)
        fetch.assert_called_once_with("n", "", "service", "DEFAULT_GROUP", None, None)
        for config in ({"server": {}}, {"nacos": None}, {"nacos": "n:8848"}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                load_settings(config, Mock())

    def test_managed_header_secrets_from_nacos_and_validation(self):
        payload = """database: {url: 'postgresql+psycopg://remote'}
mcp:
  baizeagent: {url: u, subscribed: s, apiKey: k}
  tool_secrets:
    hw.key:
      value: secret
      allowed_authors: [alice]
      allowed_targets: ['https://example.com/users']
"""
        result = load_settings(local_config(), Mock(return_value=payload))
        self.assertEqual(result["mcp"]["tool_secrets"]["hw.key"]["value"], "secret")
        with self.assertRaisesRegex(ValueError, "allowed_authors"):
            load_settings(local_config(), Mock(return_value=payload.replace("[alice]", "alice")))

    def test_textwise_url_comes_from_nacos(self):
        self.assertEqual(load(local_config())["textwise"], {"url": ""})
        remote = {**remote_document(), "textwise": {"url": "https://directory.example"}}
        self.assertEqual(load(local_config(), remote)["textwise"], {"url": "https://directory.example"})
        remote["textwise"] = {"url": "relative"}
        with self.assertRaisesRegex(ValueError, "textwise.url"):
            load(local_config(), remote)

    def test_account_migration_config(self):
        remote = remote_document()
        self.assertEqual(load(local_config(), remote)["account_migration"], {"cron": "0 2 * * *", "url": ""})
        remote["account_migration"] = {"url": "invalid"}
        with self.assertRaisesRegex(ValueError, "account_migration.url"):
            load(local_config(), remote)
        remote["account_migration"] = {"url": "https://example.invalid/lookup"}
        self.assertEqual(load(local_config(), remote)["account_migration"]["cron"], "0 2 * * *")
        remote["account_migration"]["cron"] = "  30   4  *  *  1-5 "
        self.assertEqual(load(local_config(), remote)["account_migration"]["cron"], "30 4 * * 1-5")
        remote["account_migration"]["cron"] = "0 2 * * SUN"  # weekday names are case-insensitive
        self.assertEqual(load(local_config(), remote)["account_migration"]["cron"], "0 2 * * SUN")
        for bad in ("* * *", "0 2 * * * *", "60 2 * * *", "0 25 * * *", "0 2 * * 8", "x 2 * * *",
                    "@daily", "", 2, None):
            remote["account_migration"]["cron"] = bad
            with self.subTest(cron=bad), self.assertRaisesRegex(ValueError, "account_migration.cron must be"):
                load(local_config(), remote)
        remote["account_migration"] = ["not", "a", "mapping"]
        with self.assertRaisesRegex(ValueError, "account_migration must be a mapping"):
            load(local_config(), remote)

    def test_database_fields_from_nacos(self):
        remote = remote_document()
        remote["database"] = {"host": "db", "port": 5432, "user": "svc", "password": "a@b",
                              "database": "baize"}
        result = load(local_config(), remote)["database"]
        self.assertEqual(result["password"], "a@b")
        self.assertEqual(result["port"], 5432)
        self.assertEqual(result["host"], "db")

    def test_pool_defaults_and_overrides(self):
        result = load(local_config())["database"]
        self.assertEqual({field: result[field] for field in ("pool_size", "max_overflow", "pool_timeout")},
                         {"pool_size": 20, "max_overflow": 20, "pool_timeout": 5})
        remote = remote_document()
        remote["database"].update(pool_size=5, max_overflow=0, pool_timeout=2.5)
        result = load(local_config(), remote)["database"]
        self.assertEqual((result["pool_size"], result["max_overflow"], result["pool_timeout"]), (5, 0, 2.5))
        remote["database"] = {"host": "db", "port": 5432, "user": "svc", "password": "a", "database": "b",
                              "pool_size": None, "max_overflow": 8}
        result = load(local_config(), remote)["database"]
        self.assertEqual((result["pool_size"], result["max_overflow"], result["pool_timeout"]), (20, 8, 5))

    def test_pool_values_are_validated(self):
        for field, bad in (("pool_size", 0), ("pool_size", "10"), ("pool_size", True),
                           ("max_overflow", -1), ("max_overflow", 2.5),
                           ("pool_timeout", 0), ("pool_timeout", "5"), ("pool_timeout", True)):
            remote = remote_document()
            remote["database"][field] = bad
            with self.subTest(field=field, bad=bad), \
                    self.assertRaisesRegex(ValueError, f"database.{field} must be"):
                load(local_config(), remote)

    def test_pool_options_in_url_are_rejected(self):
        remote = remote_document()
        remote["database"]["url"] = "postgresql+psycopg://local?pool_size=50&pool_timeout=1"
        with self.assertRaisesRegex(ValueError, "must not contain pool options pool_size, pool_timeout"):
            load(local_config(), remote)
        remote["database"]["url"] = "not a url"
        with self.assertRaisesRegex(ValueError, "database.url must be a valid SQLAlchemy URL"):
            load(local_config(), remote)

    def test_nacos_delivers_pool_options(self):
        fetch = Mock(return_value="database: {url: 'postgresql+psycopg://remote', pool_size: 30, max_overflow: 5, "
                                  "pool_timeout: 10}\nmcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}\n")
        database = load_settings(local_config(), fetch)["database"]
        self.assertEqual((database["pool_size"], database["max_overflow"], database["pool_timeout"]), (30, 5, 10))

    def test_engine_uses_configured_pool(self):
        import importlib
        remote = remote_document()
        remote["database"].update(pool_size=7, max_overflow=3, pool_timeout=1.5)
        with patch("src.config.settings.database_url", return_value=remote["database"]["url"]), \
                patch("src.config.settings.settings", return_value=load(local_config(), remote)):
            conn = importlib.reload(importlib.import_module("src.database.conn"))
        conn.engine.dispose()
        pool = conn.engine.pool
        # SQLAlchemy 2.0 exposes no public getter for max_overflow.
        self.assertEqual((pool.size(), pool._max_overflow, pool.timeout()), (7, 3, 1.5))

    def test_nacos_maps_remote_sections(self):
        fetch = Mock(return_value="""
database: {host: db, port: 5432, user: svc, password: 'a@b', database: baize}
mcp:
  baizeagent: {url: 'https://dify.example/v1', subscribed: 'https://id.example/sub', apiKey: 'https://id.example/key'}
""")
        config = local_config()
        config["nacos"] = {"server_addresses": "n:8848", "namespace": "ns",
                           "data_id": "MCPMagenementService-test.yaml"}
        result = load_settings(config, fetch)
        fetch.assert_called_once_with("n:8848", "ns", "MCPMagenementService-test.yaml", "DEFAULT_GROUP", None, None)
        self.assertEqual(result["mcp"]["baizeagent"]["apiKey"], "https://id.example/key")
        self.assertEqual(result["mcp"]["baizeagent"]["subscribed"], "https://id.example/sub")
        self.assertEqual(result["database"]["password"], "a@b")
        self.assertEqual(result["server"]["port"], 9000)

    def test_data_id_from_environment(self):
        config = local_config()
        config["nacos"] = {"server_addresses": "n", "environment": "prod"}
        fetch = Mock(return_value="database: {url: 'postgresql+psycopg://remote'}\n"
                                  "mcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}\n")
        load_settings(config, fetch)
        fetch.assert_called_once_with("n", "", "MCPMagenementService-prod.yaml", "DEFAULT_GROUP", None, None)

    def test_bad_remote_document_does_not_fall_back(self):
        for payload in ("", "database: [", "mcp: {}"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                load_settings(local_config(), Mock(return_value=payload))
        # config.yaml cannot stand in for a section that Nacos fails to deliver.
        config = local_config()
        config["database"] = {"url": "postgresql+psycopg://local"}
        with self.assertRaisesRegex(ValueError, "Missing configuration section database"):
            load_settings(config, Mock(return_value="mcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}\n"))

    def test_missing_values_fail(self):
        remote = remote_document()
        del remote["mcp"]["baizeagent"]["apiKey"]
        with self.assertRaisesRegex(ValueError, "mcp.baizeagent.apiKey"):
            load(local_config(), remote)
        remote = remote_document()
        remote["database"] = {"host": "db"}
        with self.assertRaisesRegex(ValueError, "database.port"):
            load(local_config(), remote)
        with self.assertRaisesRegex(ValueError, "nacos.data_id"):
            load_settings({"nacos": {"server_addresses": "n"}}, Mock())

    def test_config_file_is_loaded(self):
        payload = "server: {host: 127.0.0.1}\nnacos: {server_addresses: n, data_id: service}\n"
        with patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "read_text", return_value=payload):
            result = load_settings(load_config(), Mock(return_value=yaml.safe_dump(remote_document())))
        self.assertEqual(result["database"]["url"], "postgresql+psycopg://remote")
        self.assertEqual(result["server"]["host"], "127.0.0.1")

    def test_invalid_yaml_file_fails(self):
        with patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "read_text", return_value="database: ["):
            with self.assertRaisesRegex(ValueError, "Invalid YAML"):
                load_config()

    def test_repository_config_keeps_secrets_in_nacos(self):
        config = load_config()
        # Sections owned by Nacos are not declared in the repository file at all.
        for section in ("database", "mcp", "textwise", "account_migration"):
            self.assertNotIn(section, config)
        nacos = config["nacos"]
        self.assertNotIn("enabled", nacos)
        self.assertNotIn("username", nacos)
        self.assertNotIn("password", nacos)

    def test_missing_file_fails(self):
        with self.assertRaisesRegex(RuntimeError, "Missing configuration file"):
            load_config(Path(tempfile.gettempdir()) / "baize-missing-config.yaml")
