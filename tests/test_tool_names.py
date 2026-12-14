"""Duplicate tool names must be rejected with one message on every write path."""
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import anyio
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

LOCAL_SETTINGS = {
    "server": {"host": "127.0.0.1", "port": 8000, "log_level": "INFO"},
    "database": {"url": "postgresql+psycopg://user:password@127.0.0.1:1/none"},
    "mcp": {"baizeagent": {"url": "http://127.0.0.1:1/v1", "subscribed": "http://127.0.0.1:1/subscribed",
                           "apiKey": "http://127.0.0.1:1/apiKey"}},
}


def specification(operation_id, path="/orders", origin="https://orders.example"):
    return {"openapi": "3.0.3", "info": {"title": "Orders", "version": "1"}, "servers": [{"url": origin}],
            "paths": {path: {"get": {"operationId": operation_id, "description": "List orders",
                                     "responses": {"200": {"description": "OK"}}}}}}


def baize_request(operation_id, app_id="app-1"):
    return SimpleNamespace(path="/workflows/run", operationId=operation_id, summary="", description="",
                           appId=app_id, properties={})


class ToolNameTests(unittest.IsolatedAsyncioTestCase):
    """The real services run against an in-memory database; only OpenAPI compilation is faked."""

    def setUp(self):
        from src.config.settings import settings
        settings.cache_clear()
        patcher = patch("src.config.settings.load_config", return_value=LOCAL_SETTINGS)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(settings.cache_clear)

        from src.database.table.baize_table import Base as BaizeBase
        from src.database.table.mcp_crud import Base as MarketBase
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        MarketBase.metadata.create_all(engine)
        BaizeBase.metadata.create_all(engine)
        self.addCleanup(engine.dispose)
        self.db = sessionmaker(bind=engine)()

        from src.mcp_management.services import tool_service
        from src.tool_definition.importer import ImportedTool

        async def compile_import(spec):
            return [ImportedTool(SimpleNamespace(name=op["operationId"], description="List orders"),
                                 {"format": "openapi-v1", "path": path, "method": "GET", "document": spec}, {}, {})
                    for path, item in spec["paths"].items() for op in item.values()]

        compiler = patch.object(tool_service, "compile_import", compile_import)
        compiler.start()
        self.addCleanup(compiler.stop)

    @contextmanager
    def assertDuplicateName(self, status_code, name, prefix=""):
        with self.assertRaises(HTTPException) as raised:
            yield
        self.assertEqual(raised.exception.status_code, status_code)
        self.assertEqual(raised.exception.detail, f"{prefix}MCP工具名称“{name}”已存在，请更换名称后重试")

    def market_names(self):
        from src.database.table.mcp_crud import McpTool
        return sorted(row.name for row in self.db.query(McpTool.name).all())

    def in_worker_thread(self, function, *args):
        """FastAPI runs sync routes in a worker thread, which from_thread.run() requires."""
        return anyio.run(anyio.to_thread.run_sync, function, *args)

    def import_tools(self, spec, user="alice"):
        from src.mcp_management.services.tool_service import ToolService
        service = ToolService(self.db)
        return self.in_worker_thread(service.import_tools_from_spec, spec, user)

    def update_tool(self, tool_id, spec, user="alice"):
        from src.mcp_management.services.tool_service import ToolService
        service = ToolService(self.db)
        return self.in_worker_thread(service.update_tools_from_spec, tool_id, spec, user)

    def test_batch_import_uses_one_lookup_and_preserves_ids(self):
        spec = specification("first")
        for n in range(20):
            spec["paths"].update(specification(f"read{n}", f"/orders/{n}")["paths"])
        queries = []

        def observe(conn, cursor, statement, params, context, many):
            if statement.startswith("SELECT"):
                queries.append(statement)

        event.listen(self.db.get_bind(), "before_cursor_execute", observe)
        first = self.import_tools(spec)
        again = self.import_tools(spec)
        self.assertEqual(len(queries), 2)
        self.assertEqual(len(first), 21)
        self.assertEqual([item.id for item in first], [item.id for item in again])

    def test_import_rejects_name_already_used_by_another_address(self):
        self.import_tools(specification("listOrders"))
        with self.assertDuplicateName(400, "listOrders"):
            self.import_tools(specification("listOrders", path="/v2/orders"))
        self.assertEqual(self.market_names(), ["listOrders"])

    def test_import_rejects_name_owned_by_another_author(self):
        self.import_tools(specification("listOrders"))
        with self.assertDuplicateName(400, "listOrders"):
            self.import_tools(specification("listOrders", path="/v2/orders"), user="bob")
        self.assertEqual(self.market_names(), ["listOrders"])

    def test_import_re_imports_same_tool_by_address(self):
        first = self.import_tools(specification("listOrders"))[0]
        again = self.import_tools(specification("listOrders"))[0]
        self.assertEqual((again.id, again.name), (first.id, "listOrders"))
        self.assertEqual(self.market_names(), ["listOrders"])

    def test_import_rejects_rename_onto_existing_name(self):
        self.import_tools(specification("listOrders"))
        self.import_tools(specification("addOrder", path="/orders/add"))
        with self.assertDuplicateName(400, "listOrders"):
            self.import_tools(specification("listOrders", path="/orders/add"))
        self.assertEqual(self.market_names(), ["addOrder", "listOrders"])

    def test_update_rejects_rename_onto_existing_name(self):
        self.import_tools(specification("listOrders"))
        second = self.import_tools(specification("addOrder", path="/orders/add"))[0]
        with self.assertDuplicateName(409, "listOrders"):
            self.update_tool(second.id, specification("listOrders", path="/orders/add"))
        self.assertEqual(self.market_names(), ["addOrder", "listOrders"])
        renamed = self.update_tool(second.id, specification("createOrder", path="/orders/add"))
        self.assertEqual((renamed.id, renamed.name), (second.id, "createOrder"))
        self.assertEqual(self.market_names(), ["createOrder", "listOrders"])

    async def test_http_response_carries_duplicate_name_message(self):
        import httpx
        from fastapi import FastAPI

        from src.database.conn import get_db
        from src.mcp_management.host import install_management

        app = FastAPI()
        install_management(app)

        def override_db():
            return self.db

        app.dependency_overrides[get_db] = override_db
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", trust_env=False) as client:
            headers = {"x-user-id": "alice"}
            first = await client.post("/api_mkt/tool", json=specification("listOrders"), headers=headers)
            again = await client.post("/api_mkt/tool", json=specification("listOrders", path="/v2/orders"),
                                      headers=headers)
            baize = {"path": "/workflows/run", "operationId": "chat", "appId": "app-1", "properties": {}}
            registered = await client.post("/bz_router/tool", json=baize, headers=headers)
            duplicate = await client.post("/bz_router/tool", json=baize, headers=headers)
        self.assertEqual((first.status_code, registered.status_code), (201, 200))
        self.assertEqual(again.json(),
                         {"code": 400, "message": "MCP工具名称“listOrders”已存在，请更换名称后重试", "data": None})
        self.assertEqual(duplicate.json(),
                         {"code": 409, "data": None,
                          "message": "[duplicate name] MCP工具名称“chat”已存在，请更换名称后重试"})

    def test_baize_registration_rejects_name_already_registered(self):
        from src.database.table.baize_table import BaizeTool
        from src.mcp_management.services.baizeagents_service import BaizeAgentService
        service = BaizeAgentService(self.db)
        self.assertEqual(service.add_tool(baize_request("chat"), "alice"), ["chat"])
        with self.assertDuplicateName(409, "chat", prefix="[duplicate name] "):
            service.add_tool(baize_request("chat", app_id="app-2"), "alice")
        self.assertEqual(self.db.query(BaizeTool.tool_name).count(), 1)


if __name__ == "__main__":
    unittest.main()
