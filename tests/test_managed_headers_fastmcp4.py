"""Managed upstream headers through real FastMCP 4 compilation and client calls, plus public tool names."""
import unittest
from unittest.mock import patch

import httpx2
from fastmcp import Client, FastMCP

from src.tool_definition.importer import compile_import
from src.tool_definition.managed_headers import public_spec


def sample():
    return {"openapi": "3.0.3", "info": {"title": "sample", "version": "1"},
            "servers": [{"url": "https://example.com"}], "paths": {"/users": {"get": {
                "operationId": "users", "parameters": [
                    {"name": "x-hw-key", "in": "header", "required": True, "schema": {"type": "string"},
                     "x-baize-managed-value": "${secret:hw.key}"},
                    {"name": "q", "in": "query", "schema": {"type": "string"}}],
                "responses": {"200": {"description": "OK"}}}}}}


def configuration_for_header():
    return {"database": {"url": "postgresql+psycopg://u:p@localhost/test"},
                     "mcp": {"tool_secrets": {"hw.key": {"value": "private", "allowed_authors": ["alice"],
                                 "allowed_targets": ["https://example.com/users"]}}}}


def mock_client_factory(calls):
    async def handler(request):
        calls.append(request)
        return httpx2.Response(200, text="ok")

    def client(base, timeout):
        return httpx2.AsyncClient(base_url=base, transport=httpx2.MockTransport(handler))

    return client


class ManagedHeadersTests(unittest.IsolatedAsyncioTestCase):
    async def test_import_hides_header(self):
        tool, = await compile_import(sample())
        self.assertEqual(set(tool.input_schema["properties"]), {"q"})
        self.assertNotIn("x-hw-key", tool.input_schema.get("required", []))
        self.assertEqual(public_spec(tool.route["document"])[1], {"x-hw-key": "hw.key"})

    def test_invalid_reference(self):
        doc = sample()
        doc["paths"]["/users"]["get"]["parameters"][0]["x-baize-managed-value"] = "Bearer ${secret:hw.key}"
        with self.assertRaises(ValueError):
            public_spec(doc)

    async def test_actual_fastmcp_injection_and_denial(self):
        configuration = configuration_for_header()
        with patch("src.config.settings.database_url", return_value=configuration["database"]["url"]), \
                patch("src.config.settings.pool_options", return_value={}):
            from src.mcp_runtime.market_tool import MarketTool
        calls = []
        client = mock_client_factory(calls)
        public, references = public_spec(sample())
        async with client("https://example.com", 30) as temp:
            native, = await FastMCP.from_openapi(openapi_spec=public,
                    client=temp, mcp_names={"users": "users"}).list_tools()
        tool = MarketTool(name="users", description="test", parameters=native.parameters,
                                base_url="https://example.com", upstream_path="/users", author="alice",
                                spec=public, references=references)
        with (patch("src.mcp_runtime.market_tool.settings", return_value=configuration),
              patch("src.mcp_runtime.market_tool.upstream_client", side_effect=client)):
            await tool.run({"q": "test"})
            self.assertEqual(calls[0].headers["x-hw-key"], "private")
            with self.assertRaises(Exception):
                await tool.run({"X-HW-KEY": "forged"})
            tool.author = "bob"
            with self.assertRaises(Exception):
                await tool.run({})
            entry = configuration["mcp"]["tool_secrets"]["hw.key"]
            entry["allowed_authors"] = ["*"]
            await tool.run({})
            self.assertEqual(calls[-1].headers["x-hw-key"], "private")
            tool.author = ""
            with self.assertRaises(Exception):
                await tool.run({})
            tool.author = "bob"
            entry["allowed_targets"] = ["https://example.com/other"]
            with self.assertRaises(Exception):
                await tool.run({})
            entry["allowed_targets"] = ["https://example.com/users"]
            entry["allowed_authors"] = ["b*"]
            with self.assertRaises(Exception):
                await tool.run({})
            entry["allowed_authors"] = ["bob"]
            entry["allowed_targets"] = ["*"]
            await tool.run({})
            entry["allowed_authors"] = ["alice"]
            with self.assertRaises(Exception):
                await tool.run({})
            entry["allowed_authors"] = ["bob"]
            entry["allowed_targets"] = ["https://example.com/*"]
            with self.assertRaises(Exception):
                await tool.run({})
        self.assertEqual(len(calls), 3)

    async def test_mcp_client_lists_and_calls_managed_tool(self):
        configuration = configuration_for_header()
        with patch("src.config.settings.database_url", return_value=configuration["database"]["url"]), \
                patch("src.config.settings.pool_options", return_value={}):
            from src.mcp_runtime.market_tool import MarketTool
        requests = []

        async def handler(request):
            requests.append(request)
            return httpx2.Response(200, text="success")

        def client(base, timeout):
            return httpx2.AsyncClient(base_url=base, transport=httpx2.MockTransport(handler))
        public, references = public_spec(sample())
        async with client("https://example.com", 30) as upstream:
            native, = await FastMCP.from_openapi(openapi_spec=public,
                    client=upstream, mcp_names={"users": "users"}).list_tools()
        wrapper = MarketTool(name="list-users", parameters=native.parameters, base_url="https://example.com",
                                    upstream_path="/users", author="alice", spec=public, references=references)
        server = FastMCP("test")
        server.add_tool(wrapper)
        with (patch("src.mcp_runtime.market_tool.settings", return_value=configuration),
              patch("src.mcp_runtime.market_tool.upstream_client", side_effect=client)):
            async with Client(server) as mcp:
                tools = await mcp.list_tools()
                self.assertEqual(set(tools[0].input_schema["properties"]), {"q"})
                await mcp.call_tool("list-users", {"q": "hello"})
                with self.assertRaises(Exception):
                    await mcp.call_tool("list-users", {"x-hw-key": "forged"})
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].headers["x-hw-key"], "private")


class PublicNameTests(unittest.IsolatedAsyncioTestCase):
    async def test_distinct_public_names_route_to_distinct_paths(self):
        from src.tool_definition.importer import compile_public_tool

        doc = sample()
        doc["paths"] = {
            path: {"get": {"operationId": name, "responses": {"200": {"description": "OK"}}}}
            for path, name in [("/first", "a-b"), ("/second", "a_b")]
        }
        items = await compile_import(doc)
        self.assertEqual([item.tool.name for item in items], ["a-b", "a_b"])
        paths = []

        def respond(request):
            paths.append(request.url.path)
            return httpx2.Response(200, text="ok")

        server = FastMCP("market")
        async with httpx2.AsyncClient(base_url="https://example.com",
                transport=httpx2.MockTransport(respond)) as upstream:
            for item in items:
                tool = await compile_public_tool(item.route["document"], upstream, item.tool.name)
                server.add_tool(tool)
            async with Client(server) as client:
                self.assertEqual({tool.name for tool in await client.list_tools()}, {"a-b", "a_b"})
                await client.call_tool("a_b", {})
                await client.call_tool("a-b", {})
        self.assertEqual(paths, ["/second", "/first"])
