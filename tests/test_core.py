"""Runtime units: route compilation, loopback and outbound policy, the catalog cache and Dify stream parsing."""
import ssl
import unittest

from src.mcp_runtime.catalog import Catalog
from src.mcp_runtime.dify import consume
from src.tool_definition.model import spec_for
from src.utils.outbound import is_loopback, outbound_options


def route():
    return dict(path="/orders/{id}", method="GET",
                parameters=[{"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}],
                responses={"200": {"description": "OK"}})


async def lines(*values):
    for value in values:
        yield value


async def ignore(item):
    pass


class CoreTests(unittest.IsolatedAsyncioTestCase):
    def test_route(self):
        doc = spec_for("get_order", route())
        self.assertEqual(doc["paths"]["/orders/{id}"]["get"]["parameters"][0]["in"], "path")

    def test_ref_rejected(self):
        value = route()
        value["parameters"][0]["schema"] = {"$ref": "#/components/schemas/Missing"}
        with self.assertRaisesRegex(ValueError, "unresolved"):
            spec_for("get_order", value)

    def test_legacy_route(self):
        legacy = {
            "path": "/orders", "method": "POST", "operation_id": "create_order",
            "summary": "Create", "description": None, "tags": [],
            "parameters": [{"name": "q", "location": "query", "required": False,
                            "schema": {"type": "string"}, "explode": None, "style": None}],
            "request_body": {"required": True, "description": None,
                             "content_schema": {"application/json": {"type": "object"}}},
            "responses": {"200": {"description": "OK", "content_schema": {
                "application/json": {"type": "object", "properties": {"id": {"type": "string"}}}}}},
            "schema_definitions": {}, "extensions": {}, "openapi_version": "3.0.3",
        }
        op = spec_for("create_order", legacy)["paths"]["/orders"]["post"]
        self.assertEqual(op["parameters"][0]["in"], "query")
        self.assertEqual(op["requestBody"]["content"]["application/json"]["schema"], {"type": "object"})
        self.assertEqual(op["responses"]["200"]["content"]["application/json"]["schema"]["properties"],
                         {"id": {"type": "string"}})
        self.assertNotIn("content_schema", op["responses"]["200"])

    def test_body(self):
        value = dict(route(), method="POST", request_body={"content_schema": {"type": "object"},
                "mime_type": "application/json"})
        result = spec_for("create", value)["paths"]["/orders/{id}"]["post"]
        self.assertIn("application/json", result["requestBody"]["content"])

    def test_loopback_detection(self):
        for url in ["http://127.0.0.1:8000", "http://127.0.0.2", "http://[::1]:8000/api",
                    "https://localhost", "http://LocalHost:8000", "http://api.localhost/v1"]:
            with self.subTest(url=url):
                self.assertTrue(is_loopback(url))
        for url in ["https://orders.example", "http://10.0.0.1:8000", "http://localhost.example.com",
                    "http://127.0.0.1.example.com", "http://[::ffff:10.0.0.1]", "http://192.168.1.1",
                    "orders.example", ""]:
            with self.subTest(url=url):
                self.assertFalse(is_loopback(url))

    def test_outbound_policy(self):
        for host in ("rnd.huawei.com", "Service.RND.HUAWEI.COM.:443", "localhost"):
            with self.subTest(host=host):
                options = outbound_options(f"https://{host}/v1")
                self.assertFalse(options["trust_env"])
                self.assertEqual(options["verify"].verify_mode, ssl.CERT_REQUIRED)
                self.assertTrue(options["verify"].check_hostname)
        for host in ("notrnd.huawei.com", "rnd.huawei.com.example", "external.example"):
            self.assertEqual(outbound_options(f"https://{host}/rnd.huawei.com"), {})

    async def test_reload(self):
        async def compile_tool(name, base, definition):
            return object()
        catalog = Catalog(compile_tool)
        row = ("get", "https://example.org", route())
        a, = await catalog.resolve([row])
        self.assertIs(a, (await catalog.resolve([row]))[0])
        self.assertIsNot(a, (await catalog.resolve([("get", "https://example.net", route())]))[0])
        self.assertEqual(await catalog.resolve([]), [])
        with self.assertRaises(ValueError):
            await catalog.resolve([row, row])

    async def test_chat(self):
        result = await consume(lines("data: {\"event\":\"message_end\"}", ""), True, ignore)
        self.assertEqual(result, '[{"from": "dify"}]')

    async def test_workflow(self):
        result = await consume(lines(": ping", "", 'data: {"event":"workflow_finished",',
                                     'data: "data":{"status":"succeeded","outputs":{"n":3}}}', ""), False, ignore)
        self.assertIn('"n": 3', result)

    async def test_failures(self):
        for sample in [[], ['data: {"event":"error"}', ""], ['data: {"event":"message"}']]:
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                await consume(lines(*sample), True, ignore)
