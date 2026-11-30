import unittest
from unittest.mock import Mock
from src.config.settings import load_settings


class ConfigTests(unittest.TestCase):
    def test_nacos_maps_original_keys(self):
        fetch = Mock(return_value="""
database: {host: db, port: 5432, user: svc, password: 'a@b', database: baize}
mcp:
  baizeagent: {url: 'https://dify.example/v1', subscribed: 'https://id.example/sub', apiKey: 'https://id.example/key'}
""")
        result = load_settings({"NACOS_SERVER_ADDRESSES": "n:8848", "env": "test",
                                "NACOS_NAMESPACE": "ns"}, fetch)
        fetch.assert_called_once_with("n:8848", "ns", "MCPMagenementService-test.yaml", "DEFAULT_GROUP", None, None)
        self.assertEqual(result["BAIZE_APPKEY_URL"], "https://id.example/key")
        self.assertEqual(result["database"]["password"], "a@b")
        self.assertEqual(result["BAIZE_SUBSCRIPTIONS_URL"], "https://id.example/sub")
        self.assertEqual(result["BAIZE_DIFY_URL"], "https://dify.example/v1")

    def test_bad_document_does_not_fall_back(self):
        for payload in ("", "database: [", "mcp: {}"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                load_settings({"NACOS_SERVER_ADDRESSES": "n", "NACOS_DATA_ID": "service",
                               "DATABASE_URL": "unused"}, Mock(return_value=payload))

    def test_explicit_local(self):
        fetch = Mock()
        self.assertEqual(load_settings({"BAIZE_CONFIG_SOURCE": "env", "DATABASE_URL": "local",
                                        "NACOS_SERVER_ADDRESSES": "n"}, fetch)["DATABASE_URL"], "local")
        fetch.assert_not_called()
