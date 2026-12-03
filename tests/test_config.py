import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.config.settings import load_config, load_settings


def local_config():
    return {
        "server": {"host": "0.0.0.0", "port": 9000, "log_level": "debug"},
        "database": {"url": "postgresql+psycopg://local"},
        "mcp": {"baizeagent": {"url": "https://dify.local/v1", "subscribed": "https://id.local/sub",
                               "apiKey": "https://id.local/key"}},
    }


class ConfigTests(unittest.TestCase):
    def test_managed_header_secrets_from_nacos_and_validation(self):
        config = local_config()
        config["nacos"] = {"enabled": True, "server_addresses": "n", "data_id": "service"}
        payload = """database: {url: 'postgresql+psycopg://remote'}
mcp:
  baizeagent: {url: u, subscribed: s, apiKey: k}
  tool_secrets:
    hw.key:
      value: secret
      allowed_authors: [alice]
      allowed_targets: ['https://example.com/users']
"""
        result = load_settings(config, Mock(return_value=payload))
        self.assertEqual(result["mcp"]["tool_secrets"]["hw.key"]["value"], "secret")
        with self.assertRaisesRegex(ValueError, "allowed_authors"):
            load_settings(config, Mock(return_value=payload.replace("[alice]", "alice")))

    def test_textwise_service_url(self):
        config = local_config()
        self.assertEqual(load_settings(config)["textwise"]["url"], "")
        config["textwise"] = {"url": "https://directory.example"}
        self.assertEqual(load_settings(config)["textwise"], config["textwise"])
        config["textwise"]["url"] = "relative"
        with self.assertRaisesRegex(ValueError, "textwise.url"):
            load_settings(config)

    def test_textwise_local_override_and_nacos_fallback(self):
        import yaml
        config = local_config()
        remote = yaml.safe_dump({**config, "textwise": {"url": "https://remote.example"}})
        config["nacos"] = {"enabled": True, "server_addresses": "n", "data_id": "service"}
        config["textwise"] = {"url": ""}
        self.assertEqual(load_settings(config, Mock(return_value=remote))["textwise"]["url"], "https://remote.example")
        config["textwise"]["url"] = "https://local.example"
        self.assertEqual(load_settings(config, Mock(return_value=remote))["textwise"], config["textwise"])

    def test_account_migration_config(self):
        config = local_config()
        self.assertEqual(load_settings(config)["account_migration"], {"cron": "0 2 * * *", "url": ""})
        config["account_migration"] = {"url": "invalid"}
        with self.assertRaisesRegex(ValueError, "account_migration.url"):
            load_settings(config)
        config["account_migration"]["url"] = "https://example.invalid/lookup"
        self.assertEqual(load_settings(config)["account_migration"]["cron"], "0 2 * * *")
        config["account_migration"]["cron"] = "  30   4  *  *  1-5 "
        self.assertEqual(load_settings(config)["account_migration"]["cron"], "30 4 * * 1-5")
        config["account_migration"]["cron"] = "0 2 * * SUN"  # weekday names are case-insensitive
        self.assertEqual(load_settings(config)["account_migration"]["cron"], "0 2 * * SUN")
        for bad in ("* * *", "0 2 * * * *", "60 2 * * *", "0 25 * * *", "0 2 * * 8", "x 2 * * *",
                    "@daily", "", 2, None):
            config["account_migration"]["cron"] = bad
            with self.subTest(cron=bad), self.assertRaisesRegex(ValueError, "account_migration.cron must be"):
                load_settings(config)

    def test_remote_url_and_schedule(self):
        import yaml
        config = local_config()
        config["nacos"] = {"enabled": True, "server_addresses": "n", "data_id": "service"}
        remote = local_config()
        remote["account_migration"] = {"url": "https://example.invalid/lookup"}
        fetch = Mock(return_value=yaml.safe_dump(remote))
        self.assertEqual(load_settings(config, fetch)["account_migration"]["cron"], "0 2 * * *")
        config["account_migration"] = {"cron": "*/15 9-18 * * mon-fri"}
        self.assertEqual(load_settings(config, fetch)["account_migration"],
                         {"cron": "*/15 9-18 * * mon-fri", "url": "https://example.invalid/lookup"})

    def test_local_file_values(self):
        fetch = Mock()
        result = load_settings(local_config(), fetch)
        fetch.assert_not_called()
        self.assertEqual(result["server"], {"host": "0.0.0.0", "port": 9000, "log_level": "debug"})
        self.assertEqual(result["database"]["url"], "postgresql+psycopg://local")
        self.assertEqual(result["mcp"]["baizeagent"]["apiKey"], "https://id.local/key")

    def test_local_database_fields(self):
        config = local_config()
        config["database"] = {"host": "db", "port": 5432, "user": "svc", "password": "a@b",
                              "database": "baize"}
        result = load_settings(config)
        self.assertEqual(result["database"]["password"], "a@b")
        self.assertEqual(result["database"]["port"], 5432)
        self.assertEqual(result["database"]["host"], "db")

    def test_pool_defaults_and_overrides(self):
        result = load_settings(local_config())["database"]
        self.assertEqual({field: result[field] for field in ("pool_size", "max_overflow", "pool_timeout")},
                         {"pool_size": 20, "max_overflow": 20, "pool_timeout": 5})
        config = local_config()
        config["database"].update(pool_size=5, max_overflow=0, pool_timeout=2.5)
        result = load_settings(config)["database"]
        self.assertEqual((result["pool_size"], result["max_overflow"], result["pool_timeout"]), (5, 0, 2.5))
        config["database"] = {"host": "db", "port": 5432, "user": "svc", "password": "a", "database": "b",
                              "pool_size": None, "max_overflow": 8}
        result = load_settings(config)["database"]
        self.assertEqual((result["pool_size"], result["max_overflow"], result["pool_timeout"]), (20, 8, 5))

    def test_pool_values_are_validated(self):
        for field, bad in (("pool_size", 0), ("pool_size", "10"), ("pool_size", True),
                           ("max_overflow", -1), ("max_overflow", 2.5),
                           ("pool_timeout", 0), ("pool_timeout", "5"), ("pool_timeout", True)):
            config = local_config()
            config["database"][field] = bad
            with self.subTest(field=field, bad=bad), \
                    self.assertRaisesRegex(ValueError, f"database.{field} must be"):
                load_settings(config)

    def test_pool_options_in_url_are_rejected(self):
        config = local_config()
        config["database"]["url"] = "postgresql+psycopg://local?pool_size=50&pool_timeout=1"
        with self.assertRaisesRegex(ValueError, "must not contain pool options pool_size, pool_timeout"):
            load_settings(config)
        config["database"]["url"] = "not a url"
        with self.assertRaisesRegex(ValueError, "database.url must be a valid SQLAlchemy URL"):
            load_settings(config)

    def test_nacos_delivers_pool_options(self):
        fetch = Mock(return_value="database: {url: 'postgresql+psycopg://remote', pool_size: 30, max_overflow: 5, "
                                  "pool_timeout: 10}\nmcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}\n")
        config = local_config()
        config["nacos"] = {"enabled": True, "server_addresses": "n", "data_id": "service"}
        database = load_settings(config, fetch)["database"]
        self.assertEqual((database["pool_size"], database["max_overflow"], database["pool_timeout"]), (30, 5, 10))

    def test_engine_uses_configured_pool(self):
        import importlib
        configuration = local_config()
        configuration["database"].update(pool_size=7, max_overflow=3, pool_timeout=1.5)
        with patch("src.config.settings.database_url", return_value=configuration["database"]["url"]), \
                patch("src.config.settings.settings", return_value=load_settings(configuration)):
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
        config["nacos"] = {"enabled": True, "server_addresses": "n:8848", "namespace": "ns",
                           "data_id": "MCPMagenementService-test.yaml"}
        result = load_settings(config, fetch)
        fetch.assert_called_once_with("n:8848", "ns", "MCPMagenementService-test.yaml", "DEFAULT_GROUP", None, None)
        self.assertEqual(result["mcp"]["baizeagent"]["apiKey"], "https://id.example/key")
        self.assertEqual(result["mcp"]["baizeagent"]["subscribed"], "https://id.example/sub")
        self.assertEqual(result["database"]["password"], "a@b")
        self.assertEqual(result["server"]["port"], 9000)

    def test_data_id_from_environment(self):
        config = local_config()
        config["nacos"] = {"enabled": True, "server_addresses": "n", "environment": "prod"}
        fetch = Mock(return_value="database: {url: 'postgresql+psycopg://remote'}\n"
                                  "mcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}\n")
        load_settings(config, fetch)
        fetch.assert_called_once_with("n", "", "MCPMagenementService-prod.yaml", "DEFAULT_GROUP", None, None)

    def test_bad_remote_document_does_not_fall_back(self):
        config = local_config()
        config["nacos"] = {"enabled": True, "server_addresses": "n", "data_id": "service"}
        for payload in ("", "database: [", "mcp: {}"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                load_settings(config, Mock(return_value=payload))

    def test_missing_values_fail(self):
        config = local_config()
        del config["mcp"]["baizeagent"]["apiKey"]
        with self.assertRaisesRegex(ValueError, "mcp.baizeagent.apiKey"):
            load_settings(config)
        config = local_config()
        config["database"] = {"host": "db"}
        with self.assertRaisesRegex(ValueError, "database.port"):
            load_settings(config)
        config = local_config()
        config["nacos"] = {"enabled": True, "server_addresses": "n"}
        with self.assertRaisesRegex(ValueError, "nacos.data_id"):
            load_settings(config, Mock())

    def test_config_file_is_loaded(self):
        payload = ("database: {url: 'postgresql+psycopg://file'}\n"
                   "mcp: {baizeagent: {url: u, subscribed: s, apiKey: k}}\n")
        with patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "read_text", return_value=payload):
            result = load_settings(load_config())
        self.assertEqual(result["database"]["url"], "postgresql+psycopg://file")
        self.assertEqual(result["server"]["host"], "127.0.0.1")

    def test_invalid_yaml_file_fails(self):
        with patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "read_text", return_value="database: ["):
            with self.assertRaisesRegex(ValueError, "Invalid YAML"):
                load_config()

    def test_repository_config_keeps_secrets_in_nacos(self):
        config = load_config()
        self.assertNotIn("database", config)
        self.assertNotIn("mcp", config)
        nacos = config["nacos"]
        self.assertTrue(nacos["enabled"])
        self.assertNotIn("username", nacos)
        self.assertNotIn("password", nacos)

    def test_missing_file_fails(self):
        with self.assertRaisesRegex(RuntimeError, "Missing configuration file"):
            load_config(Path(tempfile.gettempdir()) / "baize-missing-config.yaml")
