"""Runs real FastMCP compilation, discovery and HTTP invocation when dependencies exist."""
import asyncio
import os
import socket
import sys
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from src.tool_definition.model import spec_for

LIVE = find_spec("fastmcp") and find_spec("httpx2")
# config.yaml only bootstraps the process; database and mcp sections come from Nacos.
LOCAL_SETTINGS = {"server": {"host": "127.0.0.1", "port": 8000, "log_level": "INFO", "context_path": "/apps/manager"},
                  "nacos": {"server_addresses": "nacos.invalid:8848", "data_id": "test"}}
NACOS_DOCUMENT = {
    "database": {"url": "postgresql+psycopg://user:password@127.0.0.1:1/none"},
    "mcp": {"baizeagent": {"url": "http://127.0.0.1:1/v1", "subscribed": "http://127.0.0.1:1/subscribed",
                           "apiKey": "http://127.0.0.1:1/apiKey"}},
}


def mcp_client(url, headers=None):
    """FastMCP client that ignores proxy settings, like tests/integration/market_acceptance.py."""
    import httpx2
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    def factory(headers=None, auth=None, timeout=None, **kwargs):
        kwargs.setdefault("timeout", timeout if timeout is not None else httpx2.Timeout(30.0, read=300.0))
        return httpx2.AsyncClient(headers=headers, auth=auth, trust_env=False, **kwargs)

    return Client(StreamableHttpTransport(url, headers=headers, httpx_client_factory=factory))


class QuietHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass


class FakeProxy(QuietHandler):
    """Forward proxy that cannot reach the client's loopback: answers HTTP 502 to everything."""

    hits = []

    def do_ANY(self):
        FakeProxy.hits.append(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        body = b"<html><body><h1>502 Bad Gateway</h1></body></html>"
        self.send_response(502)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_ANY


def serve(handler, test):
    """Start ``handler`` on a free loopback port; ``test`` stops and closes it on teardown."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)

    def close():
        server.shutdown()
        server.server_close()

    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(close)
    return server


@contextmanager
def live_service(app):
    """Run ``app`` under uvicorn on a free loopback port until the context exits."""
    import uvicorn

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            if not worker.is_alive() or time.monotonic() >= deadline:
                raise RuntimeError("Unified service did not start")
            time.sleep(0.05)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        worker.join(timeout=10)


@unittest.skipUnless(LIVE, "requires FastMCP 4.2.6 + httpx2")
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
            "responses": {"200": {"description": "OK",
                    "content": {"application/json": {"schema": {"type": "object"}}}}}}
        async with httpx2.AsyncClient(base_url="https://example.test",
                transport=httpx2.MockTransport(upstream)) as http:
            server = FastMCP.from_openapi(openapi_spec=spec_for("get_order", route), client=http)
            async with Client(server) as client:
                self.assertEqual([tool.name for tool in await client.list_tools()], ["get_order"])
                await client.call_tool("get_order", {"id": "A17"})
            self.assertEqual(requests, [("GET", "/orders/A17")])


@unittest.skipUnless(LIVE, "requires FastMCP 4.2.6 + httpx2")
class RequestScopedProviderTests(unittest.IsolatedAsyncioTestCase):
    def capture_errors(self):
        from loguru import logger

        def restore():
            logger.remove()
            logger.add(sys.stderr)  # the default sink that was removed for the capture

        lines = []
        logger.remove()
        logger.add(lines.append, format="{message}", level="ERROR", enqueue=False)
        self.addCleanup(restore)
        return lines

    async def test_startup_does_not_list_request_scoped_tools(self):
        from fastmcp.server.providers import AggregateProvider

        from src.mcp_runtime.providers import RequestScopedProvider

        class Probe(RequestScopedProvider):
            listed = 0

            async def _list_tools(self):
                Probe.listed += 1
                raise LookupError("request context required")

        probe = Probe()
        with self.assertNoLogs("fastmcp.server.providers.aggregate", level="WARNING"):
            self.assertEqual(await AggregateProvider([probe]).get_tasks(), [])
        self.assertEqual(probe.listed, 0)

    async def test_listing_failure_is_logged_with_its_leaf_traceback(self):
        from fastmcp.server.providers import AggregateProvider

        from src.mcp_runtime.providers import RequestScopedProvider

        class Probe(RequestScopedProvider):
            async def _list_tools(self):
                raise LookupError("database unavailable")

        lines = self.capture_errors()
        self.assertEqual(await AggregateProvider([Probe()]).list_tools(), [])
        line, = lines
        self.assertIn("Probe: listing tools failed", line)
        self.assertIn("LookupError: database unavailable", line)

    async def test_loopback_upstream_client_ignores_environment_proxy(self):
        from src.mcp_runtime.upstream import upstream_client

        proxy = {"HTTP_PROXY": "http://proxy.invalid:3128", "HTTPS_PROXY": "http://proxy.invalid:3128",
                 "NO_PROXY": "nothing.invalid", "no_proxy": "nothing.invalid"}
        with patch.dict(os.environ, proxy):
            local = upstream_client("http://127.0.0.1:8000/api", 30)
            remote = upstream_client("https://orders.example/api", 30)
        self.assertEqual(local._mounts, {})
        self.assertTrue({"http://", "https://"} <= {pattern.pattern for pattern in remote._mounts})


@unittest.skipUnless(LIVE, "requires FastMCP 4.2.6 + httpx2")
class LiveHttpTests(unittest.TestCase):
    """The two MCP apps of create_app() must be reachable while a proxy intercepts loopback traffic."""

    def setUp(self):
        from src.config.settings import settings

        settings.cache_clear()
        patcher = patch("src.config.settings.load_config", return_value=LOCAL_SETTINGS)
        patcher.start()
        self.addCleanup(patcher.stop)
        fetcher = patch("src.config.settings.fetch_config", return_value=yaml.safe_dump(NACOS_DOCUMENT))
        fetcher.start()
        self.addCleanup(fetcher.stop)
        self.addCleanup(settings.cache_clear)
        FakeProxy.hits = []
        self.upstream_hits = []
        self.bindings = {}
        self.baize = []

        test = self

        class Upstream(QuietHandler):
            def do_GET(self):
                test.upstream_hits.append(self.path)
                body = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.upstream = serve(Upstream, self)

    def test_mcp_apps_initialize_while_a_proxy_intercepts_loopback(self):
        import httpx

        from src.mcp_runtime import app as app_module
        from src.mcp_runtime import repository
        from src.tool_definition.baize_schema import make_spec
        from src.tool_definition.importer import operations

        origin = f"http://127.0.0.1:{self.upstream.server_port}"
        name = "it_live_proxy"
        path = "/" + name
        response = {"description": "OK", "content": {"application/json": {"schema": {"type": "object"}}}}
        spec = {"openapi": "3.0.3", "info": {"title": name, "version": "1"}, "servers": [{"url": origin}],
                "paths": {path: {"get": {"operationId": name, "description": "Read live fixture",
                                         "responses": {"200": response}}}}}
        tool_name, route = next(iter(operations(spec)))
        self.bindings[path] = [(tool_name, origin, route)]
        self.baize.append((name, "app-1", make_spec(SimpleNamespace(
            path="/workflows/run", operationId=name, summary="", description="", appId="app-1",
            properties={"city": {"type": "string", "required": True}}))))

        for patcher in [
            patch.object(repository, "endpoint_id", lambda ep: ep if ep in self.bindings else None),
            patch.object(repository, "market_rows", lambda ep, sid, name=None: self.bindings.get(ep)),
            patch.object(repository, "baize_rows", lambda ids, name: list(self.baize)),
            patch("src.mcp_runtime.usage.record_usage", lambda *args: None),
            patch("src.mcp_runtime.baize.query_subscribe_list", return_value=["app-1"]),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)

        proxy = serve(FakeProxy, self)
        environment = patch.dict(os.environ, {"HTTP_PROXY": f"http://127.0.0.1:{proxy.server_port}",
                                              "HTTPS_PROXY": f"http://127.0.0.1:{proxy.server_port}",
                                              "NO_PROXY": "nothing.invalid", "no_proxy": "nothing.invalid"})
        environment.start()
        self.addCleanup(environment.stop)

        async def anonymous_catalog():
            async with mcp_client(base + "/baize/mcp") as client:
                return [tool.name for tool in await client.list_tools()]

        async def subscribed_catalog():
            async with mcp_client(base + "/baize/mcp", {"x-user-id": "u1", "x-app-id": "a1"}) as client:
                return [(tool.name, sorted(tool.input_schema["properties"]["inputs"]["properties"]))
                        for tool in await client.list_tools()]

        async def discover():
            async with mcp_client(base + "/market/mcp" + path) as client:
                listed = [tool.name for tool in await client.list_tools()]
                result = await client.call_tool(name, {})
            return listed, result.is_error

        with self.assertNoLogs("fastmcp.server.providers.aggregate", level="WARNING"), \
                live_service(app_module.create_app()) as base:
            prefix = LOCAL_SETTINGS["server"]["context_path"]
            with httpx.Client(base_url=base, trust_env=False) as http:
                for old_path in ("/docs", "/redoc", "/openapi.json", "/api_mkt/tool", "/bz_router/tool",
                             "/baize/mcp", "/market/mcp" + path, prefix + "-other/docs"):
                    self.assertEqual(http.get(old_path).status_code, 404, old_path)
                self.assertIn(prefix + "/openapi.json", http.get(prefix + "/docs").text)
                self.assertIn(prefix + "/openapi.json", http.get(prefix + "/redoc").text)
                schema = http.get(prefix + "/openapi.json").json()
                self.assertIn({"url": prefix}, schema["servers"])
                self.assertIn("/api_mkt/tool", schema["paths"])
            base += prefix
            self.assertEqual(asyncio.run(anonymous_catalog()), [])
            self.assertEqual(asyncio.run(subscribed_catalog()), [(name, ["city"])])
            self.assertEqual(asyncio.run(discover()), ([name], False))
            self.assertEqual(httpx.get(base + "/market/mcp/not-configured", trust_env=False).status_code, 404)
        self.assertEqual(self.upstream_hits, [path])
        self.assertEqual(FakeProxy.hits, [])

    def test_managed_header_through_market_endpoint(self):
        import httpx2

        from src.mcp_runtime import app as app_module
        from src.mcp_runtime import repository
        from src.tool_definition.importer import operations

        origin = "https://upstream.example"
        spec = {"openapi": "3.0.3", "info": {"title": "fixture", "version": "1"},
                "servers": [{"url": origin}], "paths": {"/users": {"get": {
                    "operationId": "managed_users", "parameters": [
                        {"name": "x-hw-key", "in": "header", "required": True,
                         "schema": {"type": "string"}, "x-baize-managed-value": "${secret:hw.key}"},
                        {"name": "q", "in": "query", "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "OK"}}}}}}
        name, route = next(iter(operations(spec)))
        self.bindings["/managed"] = [(name, origin, route, "alice")]
        hits = []

        async def upstream(request):
            hits.append(request)
            return httpx2.Response(200, text="ok")

        def upstream_client(base, timeout):
            return httpx2.AsyncClient(base_url=base, transport=httpx2.MockTransport(upstream))

        secrets = {"server": LOCAL_SETTINGS["server"], "mcp": {"tool_secrets": {"hw.key": {"value": "private",
                            "allowed_authors": ["alice"],
                            "allowed_targets": [origin + "/users"]}}}}
        with patch.object(repository, "endpoint_id", lambda ep: ep if ep in self.bindings else None), \
                patch.object(repository, "market_rows", lambda ep, sid, name=None: self.bindings.get(ep)), \
                patch("src.mcp_runtime.usage.record_usage", lambda *args: None), \
                patch.object(app_module, "upstream_client", upstream_client), \
                patch("src.mcp_runtime.market_tool.settings", return_value=secrets), \
                patch.object(app_module, "settings", return_value=secrets), \
                live_service(app_module.create_app()) as base:
            async def exercise():
                url = base + LOCAL_SETTINGS["server"]["context_path"] + "/market/mcp/managed"
                async with mcp_client(url) as client:
                    tools = await client.list_tools()
                    self.assertEqual(set(tools[0].input_schema["properties"]), {"q"})
                    await client.call_tool(name, {"q": "hello"})
                    with self.assertRaises(Exception):
                        await client.call_tool(name, {"x-hw-key": "forged"})
            asyncio.run(exercise())
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].headers["x-hw-key"], "private")


if __name__ == "__main__":
    unittest.main()
