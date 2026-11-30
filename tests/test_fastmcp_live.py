"""Runs real FastMCP compilation, discovery and HTTP invocation when dependencies exist."""
import unittest
from importlib.util import find_spec

from src.mcp_runtime.model import spec_for


@unittest.skipUnless(find_spec("fastmcp") and find_spec("httpx2"), "requires FastMCP 4.2.6 + httpx2")
class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_generated_tool_calls_upstream(self):
        import httpx2
        from fastmcp import Client, FastMCP

        requests = []
        def upstream(request):
            requests.append((request.method, request.url.path))
            return httpx2.Response(200, json={"id": "A17"})

        route = {"path": "/orders/{id}", "method": "GET", "parameters": [
            {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}],
            "responses": {"200": {"description": "OK", "content": {"application/json": {"schema": {"type": "object"}}}}}}
        async with httpx2.AsyncClient(base_url="https://example.test", transport=httpx2.MockTransport(upstream)) as http:
            server = FastMCP.from_openapi(openapi_spec=spec_for("get_order", route), client=http)
            async with Client(server) as client:
                self.assertEqual([tool.name for tool in await client.list_tools()], ["get_order"])
                await client.call_tool("get_order", {"id": "A17"})
            self.assertEqual(requests, [("GET", "/orders/A17")])
