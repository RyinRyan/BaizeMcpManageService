"""Unified HTTP -> PostgreSQL -> MCP smoke test for a disposable local DB."""
import asyncio
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import socket
from threading import Thread
import time
import unittest
from uuid import uuid4

DSN = os.getenv("BAIZE_TEST_DATABASE_URL")


@contextmanager
def live_service(app):
    import uvicorn
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host, port = sock.getsockname()
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not worker.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Unified service did not start")
                time.sleep(0.05)
            yield f"http://{host}:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)


@unittest.skipUnless(DSN, "requires disposable PostgreSQL and BAIZE_TEST_DATABASE_URL")
class DatabaseRoundtrip(unittest.TestCase):
    def test_publish_bind_discover_revoke(self):
        import httpx
        from fastmcp import Client
        from src.mcp_runtime.app import create_app
        from src.database.conn import engine
        from src.database.table.baize_table import Base as BaizeBase
        from src.database.table.mcp_crud import Base as MarketBase

        self.assertEqual(os.environ["DATABASE_URL"], DSN)
        MarketBase.metadata.create_all(engine)
        BaizeBase.metadata.create_all(engine)
        hits = []

        class Orders(BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                payload = b'{"orders":[]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        with ThreadingHTTPServer(("127.0.0.1", 0), Orders) as upstream, live_service(create_app()) as base:
            Thread(target=upstream.serve_forever, daemon=True).start()
            try:
                name = "orders_" + uuid4().hex[:12]
                endpoint = "/" + name
                mcp_url = base + "/market/mcp" + endpoint
                spec = {"openapi": "3.0.3", "info": {"title": name, "version": "1"},
                        "servers": [{"url": f"http://127.0.0.1:{upstream.server_port}"}],
                        "paths": {"/orders": {"get": {"operationId": name, "description": "List orders",
                                  "responses": {"200": {"description": "OK","content":{"application/json":{"schema":{"type":"object"}}}}}}}}}

                async def discover_call(visible):
                    async with Client(mcp_url) as client:
                        names = [tool.name for tool in await client.list_tools()]
                        if visible:
                            self.assertIn(name, names)
                            await client.call_tool(name, {})
                        else:
                            self.assertNotIn(name, names)
                            from fastmcp.exceptions import ToolError
                            from fastmcp.exceptions import McpError
                            with self.assertRaises((ToolError, McpError)):
                                await client.call_tool(name, {})

                with httpx.Client(base_url=base, headers={"x-user-id": "roundtrip"}) as rest:
                    res = rest.post("/api_mkt/tool", json=spec)
                    self.assertEqual(res.status_code, 201, res.text)
                    tool_id = res.json()["data"][0]["id"]
                    try:
                        res = rest.post("/api_mkt/servers", json={"name": name, "description": name,
                                        "endpoint": endpoint, "tool_list": [tool_id]})
                        self.assertEqual(res.status_code, 201, res.text)
                        server_id = res.json()["data"]["id"]
                        try:
                            asyncio.run(discover_call(True))
                            self.assertEqual(hits, ["/orders"])
                            res = rest.put("/api_mkt/servers/" + server_id, json={"tool_list": []})
                            self.assertEqual(res.status_code, 201, res.text)
                            asyncio.run(discover_call(False))
                            self.assertEqual(hits, ["/orders"])
                        finally:
                            rest.delete("/api_mkt/servers/" + server_id)
                    finally:
                        rest.delete("/api_mkt/tool/" + tool_id)
            finally:
                upstream.shutdown()
