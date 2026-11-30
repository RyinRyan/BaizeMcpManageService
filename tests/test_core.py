import unittest

from src.mcp_runtime.catalog import Catalog
from src.mcp_runtime.dify import consume
from src.mcp_runtime.model import spec_for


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

    def test_body(self):
        value = dict(route(), method="POST", request_body={"content_schema": {"type": "object"}, "mime_type": "application/json"})
        result = spec_for("create", value)["paths"]["/orders/{id}"]["post"]
        self.assertIn("application/json", result["requestBody"]["content"])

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
