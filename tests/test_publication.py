"""OpenAPI splitting, Baize schema generation, the catalog cache and the direct-call binding check."""
import unittest
from types import SimpleNamespace

from src.mcp_runtime.catalog import Catalog
from src.tool_definition.baize_schema import make_spec
from src.tool_definition.importer import operations


def specification():
    return {"openapi": "3.0.3", "info": {"title": "Orders", "version": "1"},
            "servers": [{"url": "https://orders.example"}],
            "paths": {"/orders": {"get": {"operationId": "listOrders", "responses": {"200": {"description": "OK"}}},
                                   "post": {"operationId": "addOrder",
                                           "responses": {"201": {"description": "Created"}}}}}}


class PublicationTests(unittest.IsolatedAsyncioTestCase):
    def test_split(self):
        result = list(operations(specification()))
        self.assertEqual([x[0] for x in result], ["listOrders", "addOrder"])
        self.assertEqual(set(result[0][1]["document"]["paths"]["/orders"]), {"get"})

    def test_duplicate(self):
        spec = specification()
        spec["paths"]["/orders"]["post"]["operationId"] = "listOrders"
        with self.assertRaises(ValueError):
            list(operations(spec))

    def test_baize_schema(self):
        request = SimpleNamespace(path="chat-messages", operationId="chat", summary="", description="",
                                  appId="application", properties={"x": {"type": "string", "required": "true"}})
        body = make_spec(request)["paths"]["/chat-messages"]["post"]["requestBody"]
        schema = body["content"]["application/json"]["schema"]
        self.assertIn("query", schema["required"])
        self.assertEqual(schema["properties"]["inputs"]["required"], ["x"])
        self.assertNotIn("user", schema["properties"])

    async def test_unpublish_even_with_cached_tool(self):
        async def compile_tool(name, base, route):
            return name
        catalog = Catalog(compile_tool)
        rows = [(name, "https://orders.example", definition) for name, definition in operations(specification())]
        self.assertEqual(await catalog.resolve(rows), ["listOrders", "addOrder"])
        self.assertEqual(await catalog.resolve(rows[:1]), ["listOrders"])

    def test_direct_call_requires_current_endpoint_binding(self):
        from src.mcp_runtime.access import require_binding
        first = [("same_name", "upstream-a", {})]
        second = [("same_name", "upstream-b", {})]
        self.assertEqual(require_binding(first, "same_name")[1], "upstream-a")
        self.assertEqual(require_binding(second, "same_name")[1], "upstream-b")
        for rows in [None, [], first + second]:
            with self.assertRaises(LookupError):
                require_binding(rows, "same_name")
