"""Verify isolation, compatibility, bounded queues and local observability."""

import ast
import asyncio
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import httpx2
from fastapi import FastAPI
from fastmcp.exceptions import ToolError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.database.table.baize_table import BaizeServerUsage
from src.database.table.baize_table import Base as BaizeBase
from src.database.table.mcp_crud import Base, McpMarketUsage
from src.mcp_management.probes import router
from src.mcp_management.services.author_display import AuthorDirectory
from src.mcp_runtime.clients import ClientPools
from src.mcp_runtime.identity import app_key, subscribed
from src.mcp_runtime.native import invoke_native
from src.mcp_runtime.usage import UsageEvent, UsageWriter
from src.tool_definition.importer import compile_public_tool, operations
from src.utils.request_diagnostics import RequestDiagnostics
from src.utils.telemetry import REGISTRY


def specification():
    return {
        "openapi": "3.0.3",
        "info": {"title": "test", "version": "1"},
        "servers": [{"url": "https://local.invalid"}],
        "paths": {"/demo": {"get": {"operationId": "demo", "responses": {"200": {"description": "OK"}}}}},
    }


class RuntimeIsolation(unittest.IsolatedAsyncioTestCase):
    async def test_compiled_client_rebinding_headers_and_cookies(self):
        seen = []

        async def upstream(request):
            await asyncio.sleep(0)
            seen.append((request.headers.get("x-managed"), request.headers.get("cookie")))
            return httpx2.Response(200, json={}, headers={"Set-Cookie": "session=test; Path=/"})

        def factory(url, timeout):
            return httpx2.AsyncClient(base_url=url, transport=httpx2.MockTransport(upstream))

        pool = ClientPools(factory, capacity=1)
        self.addAsyncCleanup(pool.close)
        async with pool.borrow("market", "https://local.invalid", 5) as first:
            tool = await compile_public_tool(specification(), first, "demo")
            with self.assertRaises(ToolError):
                async with pool.borrow("market", "https://other.invalid", 5):
                    self.fail("Leased client was evicted")
        async with pool.borrow("market", "https://other.invalid", 5):
            self.assertTrue(first.is_closed)
        async with pool.borrow("market", "https://local.invalid", 5) as client:
            await asyncio.gather(*(invoke_native(tool, client, {"x-managed": str(i)}, {}) for i in range(8)))
            await invoke_native(tool, client, {}, {})
            self.assertNotIn("x-managed", client.headers)
        self.assertCountEqual(seen, [(str(i), None) for i in range(8)] + [(None, None)])

    async def test_fixed_clients_reuse_transport_without_caching_identity(self):
        calls = []

        def handle(request):
            calls.append(request)
            return httpx.Response(
                200,
                json={"data": ["app"] if request.url.path == "/subscribed" else "value"},
                headers={"Set-Cookie": "session=private; Path=/"},
            )

        pool = ClientPools(None)

        def factory(url, timeout):
            return httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(handle))

        with (
            patch("src.mcp_runtime.identity.pools", return_value=pool),
            patch("src.mcp_runtime.identity.required", side_effect=lambda *keys: "https://am.invalid/" + keys[-1]),
            patch("src.mcp_runtime.clients.async_client", side_effect=factory) as make,
        ):
            for user in ["u1", "u2"]:
                self.assertEqual(await subscribed(user, "test"), ["app"])
                self.assertEqual(await app_key("app", user, "test"), "value")
            self.assertEqual(make.call_count, 2)
            self.assertEqual([r.url.params["userId"] for r in calls], ["u1", "u1", "u2", "u2"])
            self.assertTrue(all("cookie" not in r.headers for r in calls))
            with self.assertRaises(ToolError):
                async with pool.borrow("am.apiKey", "https://am.invalid/apiKey", 0.001):
                    await asyncio.sleep(0.1)
            clients = [entry.client for entry in pool.fixed.values()]
            await pool.close()
            self.assertTrue(all(client.is_closed for client in clients))

    async def test_author_singleflight(self):
        calls = []

        async def lookup(request):
            calls.append(request)
            await asyncio.sleep(0.01)
            return httpx.Response(200, json={"code": 200, "data": {"fullName": "Test"}})

        async with httpx.AsyncClient(base_url="https://test.invalid", transport=httpx.MockTransport(lookup)) as client:
            directory = AuthorDirectory(client)
            self.assertEqual(await asyncio.gather(*(directory.resolve("u") for _ in range(30))), ["Test"] * 30)
            self.assertEqual(len(calls), 1)
            await directory.close()

    async def test_usage_drain_both_tables(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        BaizeBase.metadata.create_all(engine)
        with patch("src.database.conn.get_engine", return_value=engine):
            async with UsageWriter(batch_size=5) as writer:
                for i in range(23):
                    writer.submit(UsageEvent(i % 2 == 0, "u", "demo", None))
        with Session(engine) as db:
            self.assertEqual(db.query(McpMarketUsage).count(), 12)
            self.assertEqual(db.query(BaizeServerUsage).count(), 11)

    async def test_usage_overload_and_failed_flush_are_counted(self):
        def lost(reason):
            return REGISTRY.get_sample_value("usage_events_dropped_total", {"reason": reason}) or 0

        before = [lost(key) for key in ("full", "database")]
        with patch("src.mcp_runtime.usage.record_usage", side_effect=RuntimeError):
            async with UsageWriter(capacity=1) as writer:
                for _ in range(2):
                    writer.submit(UsageEvent(True, "u", "demo", None))
        self.assertEqual([lost(key) for key in ("full", "database")], [n + 1 for n in before])

    async def test_health_trace_and_metrics(self):
        app = FastAPI()
        app.include_router(router)
        app.state.serving = True
        headers = {"traceparent": "00-" + "a" * 32 + "-" + "b" * 16 + "-01"}
        transport = httpx.ASGITransport(app=RequestDiagnostics(app, debug=False))
        async with httpx.AsyncClient(transport=transport, base_url="http://local", headers=headers) as client:
            with patch("src.mcp_management.probes.check_database", return_value=False):
                self.assertEqual((await client.get("/health/ready")).status_code, 503)
                live = await client.get("/health/live")
                self.assertEqual(live.status_code, 200)
                self.assertEqual(live.headers["x-trace-id"], "a" * 32)
            with patch("src.mcp_management.probes.check_database", return_value=True):
                self.assertEqual((await client.get("/health/ready")).status_code, 200)
            metrics = await client.get("/metrics")
            self.assertIn("http_request_duration_seconds_count", metrics.text)
            self.assertNotIn("a" * 32, metrics.text)


class DefinitionTests(unittest.TestCase):
    def test_recursive_references_and_fallback(self):
        spec = specification()
        spec["components"] = {
            "schemas": {
                "A": {"$ref": "#/components/schemas/B"},
                "B": {"$ref": "#/components/schemas/A"},
                "unused": {"type": "string"},
            }
        }
        op = spec["paths"]["/demo"]["get"]
        op["responses"]["200"]["content"] = {"application/json": {"schema": {"$ref": "#/components/schemas/A"}}}
        _, route = next(operations(spec))
        self.assertEqual(set(route["document"]["components"]["schemas"]), {"A", "B"})
        op["discriminator"] = {"propertyName": "kind"}
        self.assertEqual(next(operations(spec))[1]["document"]["components"], spec["components"])

    def test_dependency_direction(self):
        rules = {
            "database": ("src.mcp_management", "src.mcp_runtime", "fastapi.", "fastmcp"),
            "tool_definition": ("src.mcp_runtime", "src.mcp_management"),
            "mcp_management": ("src.mcp_runtime",),
        }
        for directory, forbidden in rules.items():
            for path in (Path(__file__).parents[1] / "src" / directory).rglob("*.py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
                    names = []
                    if isinstance(node, ast.ImportFrom):
                        names.append(node.module or "")
                    if isinstance(node, ast.Import):
                        names.extend(item.name for item in node.names)
                    self.assertFalse(any((name + ".").startswith(forbidden) for name in names), str(path))


class InvocationTests(unittest.IsolatedAsyncioTestCase):
    async def test_dify_streams_use_fresh_keys_for_each_user(self):
        import json
        from contextvars import ContextVar
        from unittest.mock import AsyncMock

        from src.mcp_runtime.baize import DifyTool
        from src.mcp_runtime.clients import ClientPools

        user = ContextVar("user")
        calls = []
        available = {"agent"}

        def handle(request):
            if request.url.path == "/subscribed":
                self.assertEqual(request.url.params["userId"], user.get())
                return httpx.Response(200, json={"data": list(available)})
            if request.url.path == "/apiKey":
                self.assertEqual(request.url.params["difyAppId"], "agent")
                return httpx.Response(200, json={"data": "key-" + request.url.params["userId"]})
            data = json.loads(request.content)
            self.assertEqual(data["response_mode"], "streaming")
            self.assertEqual(request.url.path, "/v1/workflows/run")
            calls.append((data["user"], request.headers["Authorization"]))
            return httpx.Response(200, text='data: {"event":"workflow_finished","data":{"status":"succeeded"}}\n\n')

        def factory(url, timeout):
            return httpx.AsyncClient(base_url=url, transport=httpx.MockTransport(handle))

        pool = ClientPools(None)
        self.addAsyncCleanup(pool.close)
        tool = DifyTool(name="agent", parameters={"type": "object"}, app_id="agent", upstream_path="/workflows/run")

        async def invoke(name):
            user.set(name)
            await tool.run({})

        with (
            patch("src.mcp_runtime.identity.pools", return_value=pool),
            patch("src.mcp_runtime.baize.pools", return_value=pool),
            patch("src.mcp_runtime.identity.required", side_effect=lambda *keys: "https://am.invalid/" + keys[-1]),
            patch("src.mcp_runtime.baize.required", return_value="https://dify.invalid/v1"),
            patch("src.mcp_runtime.clients.async_client", side_effect=factory),
            patch("src.mcp_runtime.baize.get_context", return_value=AsyncMock()),
            patch("src.mcp_runtime.baize.identity", side_effect=lambda: (user.get(), "test")),
        ):
            await asyncio.gather(invoke("first"), invoke("second"))
            available.clear()
            with self.assertRaises(ValueError):
                await invoke("first")
        self.assertCountEqual(calls, [("first", "Bearer key-first"), ("second", "Bearer key-second")])

    async def test_cached_definition_skips_json_decode_and_refreshes_on_change(self):
        from unittest.mock import AsyncMock

        from src.mcp_runtime.catalog import Catalog
        from src.mcp_runtime.repository import _definition

        compiler = AsyncMock(return_value="compiled")
        catalog = Catalog(compiler)
        row = _definition("tool", "url", '{"version":1}', "alice")
        await catalog.resolve([row])
        with patch("src.mcp_runtime.catalog.json.loads", side_effect=AssertionError("decoded cached route")):
            await catalog.resolve([row])
        await catalog.resolve([_definition("tool", "url", '{"version":2}', "alice")])
        await catalog.resolve([_definition("tool", "url", '{"version":2}', "bob")])
        self.assertEqual(compiler.await_count, 3)
        await catalog.close()
