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
