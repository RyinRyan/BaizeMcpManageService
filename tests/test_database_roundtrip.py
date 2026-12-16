"""Unified HTTP -> PostgreSQL -> MCP smoke test for the database in config.yaml."""
import asyncio
import socket
import time
import unittest
from collections.abc import Mapping
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

from src.config.settings import database_url, load_config, settings
from src.utils.constants import HTTP_KEEP_ALIVE_SECONDS


def roundtrip_ready():
    testing = load_config().get("testing")
    if not isinstance(testing, Mapping) or testing.get("database_roundtrip") is not True:
        return False
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.engine import make_url
        engine = create_engine(make_url(database_url()), connect_args={"connect_timeout": 3})
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        finally:
            engine.dispose()
        return True
    except Exception:
        return False


@contextmanager
def live_service(app):
    import uvicorn
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host, port = sock.getsockname()
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_keep_alive=HTTP_KEEP_ALIVE_SECONDS))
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


def mcp_client(url):
    """FastMCP client that ignores proxy settings, like tests/integration/market_acceptance.py."""
    import httpx2
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    def factory(headers=None, auth=None, timeout=None, **kwargs):
        kwargs.setdefault("timeout", timeout if timeout is not None else httpx2.Timeout(30.0, read=300.0))
        return httpx2.AsyncClient(headers=headers, auth=auth, trust_env=False, **kwargs)

    return Client(StreamableHttpTransport(url, httpx_client_factory=factory))


@unittest.skipUnless(roundtrip_ready(),
                     "requires testing.database_roundtrip: true in config.yaml and a reachable disposable database")
class DatabaseRoundtrip(unittest.TestCase):
    async def discover_call(self, mcp_url, name, visible):
        async with mcp_client(mcp_url) as client:
            names = [tool.name for tool in await client.list_tools()]
            if visible:
                self.assertIn(name, names)
                await client.call_tool(name, {})
            else:
                self.assertNotIn(name, names)
                from fastmcp.exceptions import McpError, ToolError
                with self.assertRaises((ToolError, McpError)):
                    await client.call_tool(name, {})

    def test_migration_cursor_crosses_commit(self):
        from sqlalchemy import insert

        from src.database.conn import get_engine
        from src.database.mapper.account_mapper import account_pages
        from src.database.table.baize_table import Base as BaizeBase
        from src.database.table.mcp_crud import Base as MarketBase
        from src.database.table.mcp_crud import McpMarketUsage
        engine = get_engine()
        MarketBase.metadata.create_all(engine)
        BaizeBase.metadata.create_all(engine)
        prefix = uuid4().hex
        with engine.begin() as conn:
            conn.execute(insert(McpMarketUsage), [dict(user_id=prefix + str(n), type="tool") for n in range(1002)])
        try:
            with engine.connect() as conn:
                found = set()
                for page in account_pages(conn):
                    self.assertFalse(conn.in_transaction())
                    self.assertLessEqual(len(page), 1000)
                    found.update(item for item in page if item.startswith(prefix))
                self.assertEqual(len(found), 1002)
        finally:
            with engine.begin() as conn:
                table = McpMarketUsage.__table__
                conn.execute(table.delete().where(table.c.user_id.startswith(prefix)))

    def test_named_unique_constraints(self):
        from sqlalchemy import inspect

        from src.database.conn import get_engine
        from src.database.table.baize_table import Base as BaizeBase
        from src.database.table.mcp_crud import Base as MarketBase

        engine = get_engine()
        MarketBase.metadata.create_all(engine)
        BaizeBase.metadata.create_all(engine)
        inspector = inspect(engine)
        for table, name in [("t_mcp_tool", "uq_market_tool_name"),
                            ("t_mcp_tool_reference", "uq_market_binding"),
                            ("t_mcp_baize_tool", "uq_baize_tool_name")]:
            self.assertIn(name, {item["name"] for item in inspector.get_unique_constraints(table)})

    def test_publish_bind_discover_revoke(self):
        import httpx

        from src.database.conn import get_engine
        from src.mcp_runtime.app import create_app
        engine = get_engine()
        from src.database.table.baize_table import Base as BaizeBase
        from src.database.table.mcp_crud import Base as MarketBase

        MarketBase.metadata.create_all(engine)
        BaizeBase.metadata.create_all(engine)
        hits = []

        with (ThreadingHTTPServer(("127.0.0.1", 0), orders_handler(hits)) as upstream,
              live_service(create_app()) as base):
            base += settings()["server"]["context_path"]
            Thread(target=upstream.serve_forever, daemon=True).start()
            try:
                name = "orders_" + uuid4().hex[:12]
                endpoint = "/" + name
                mcp_url = base + "/market/mcp" + endpoint
                spec = {"openapi": "3.0.3", "info": {"title": name, "version": "1"},
                        "servers": [{"url": f"http://127.0.0.1:{upstream.server_port}"}],
                        "paths": {"/orders": {"get": {"operationId": name, "description": "List orders",
                                  "responses": {"200": {"description": "OK",
                                                "content": {"application/json": {"schema": {"type": "object"}}}}}}}}}

                with httpx.Client(base_url=base, headers={"x-user-id": "roundtrip"}, trust_env=False) as rest:
                    res = rest.post("/api_mkt/tool", json=spec)
                    self.assertEqual(res.status_code, 201, res.text)
                    tool_id = res.json()["data"][0]["id"]
                    try:
                        res = rest.post("/api_mkt/servers", json={"name": name, "description": name,
                                        "endpoint": endpoint, "tool_list": [tool_id]})
                        self.assertEqual(res.status_code, 201, res.text)
                        server_id = res.json()["data"]["id"]
                        from sqlalchemy import text
                        with engine.connect() as connection:
                            value = connection.scalar(text("SELECT normalized_endpoint FROM t_mcp_server WHERE id=:id"),
                                                      {"id": server_id})
                            self.assertEqual(value, endpoint)
                        try:
                            asyncio.run(self.discover_call(mcp_url, name, True))
                            self.assertEqual(hits, ["/orders"])
                            res = rest.put("/api_mkt/servers/" + server_id, json={"tool_list": []})
                            self.assertEqual(res.status_code, 201, res.text)
                            asyncio.run(self.discover_call(mcp_url, name, False))
                            self.assertEqual(hits, ["/orders"])
                        finally:
                            rest.delete("/api_mkt/servers/" + server_id)
                    finally:
                        rest.delete("/api_mkt/tool/" + tool_id)
            finally:
                upstream.shutdown()


def orders_handler(hits):
    class Orders(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            payload = b'{"orders":[]}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return Orders
