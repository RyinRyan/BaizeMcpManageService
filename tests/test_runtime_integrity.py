"""Regression checks for bounded catalog compilation, subscription scope and binding validation."""
import asyncio
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.table.baize_table import BaizeTool
from src.database.table.baize_table import Base as BaizeBase
from src.database.table.mcp_crud import Base, McpTool, McpToolReference
from src.mcp_management.schemas.server import ServerUpdateRequest
from src.mcp_management.services.server_service import ServerService
from src.mcp_runtime import repository
from src.mcp_runtime.catalog import Catalog


class CatalogTests(unittest.IsolatedAsyncioTestCase):
    async def test_warm_hit_and_same_key_cancellation(self):
        started, release = asyncio.Event(), asyncio.Event()
        calls = []

        async def compile_tool(name, url, route):
            calls.append(name)
            if name == "slow":
                started.set()
                await release.wait()
            return name

        cache = Catalog(compile_tool)
        warm = [("warm", "url", {})]
        cold = [("slow", "url", {})]
        await cache.resolve(warm)
        first = asyncio.create_task(cache.resolve(cold))
        await asyncio.wait_for(started.wait(), 1)
        second = asyncio.create_task(cache.resolve(cold))
        self.assertEqual(await asyncio.wait_for(cache.resolve(warm), 1), ["warm"])
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        release.set()
        self.assertEqual(await second, ["slow"])
        self.assertEqual(calls, ["warm", "slow"])

    async def test_failed_compilation_can_retry(self):
        calls = []

        async def compile_tool(name, url, route):
            calls.append(name)
            if len(calls) == 1:
                raise ValueError("failed")
            return name

        cache = Catalog(compile_tool)
        rows = [("x", "url", {})]
        with self.assertRaises(ValueError):
            await cache.resolve(rows)
        self.assertEqual(await cache.resolve(rows), ["x"])


class RuntimeQueries(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        BaizeBase.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)

    def test_subscription_scope_precedes_json_decode(self):
        for app, tool, spec in [("a", "ok", "{}"), ("b", "bad", "invalid"), ("a", "other", "{}")]:
            self.db.add(BaizeTool(app_id=app, tool_name=tool, agent_name=tool, author="u", tool_openapi=spec))
        self.db.commit()
        with patch("src.database.conn.get_engine", return_value=self.engine) as engine:
            self.assertEqual(repository.baize_rows(set()), [])
            engine.assert_not_called()
            self.assertEqual(repository.baize_rows({"a"}, "ok"), [("ok", "a", {})])
            self.assertEqual(len(repository.baize_rows({"a"})), 2)
            self.assertEqual(repository.baize_rows({"a"}, "bad"), [])

    def test_batch_validation_queries_once_and_rejects_duplicates(self):
        ids = [uuid4() for _ in range(50)]
        for key in ids:
            self.db.add(McpTool(id=key, name=str(key), description="d", base_url="u", path=str(key),
                                method="GET", author="u", route={}, input_schema={}, output_schema={}))
        self.db.commit()
        queries = []
        event.listen(self.engine, "before_cursor_execute", lambda *args: queries.append(args[2]))
        service = ServerService(self.db)
        service._validate_tools(ids)
        self.assertEqual(len(queries), 1)
        with self.assertRaises(HTTPException) as raised:
            service._validate_tools(ids + ids)
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(len(queries), 1)

    def test_duplicate_binding_rejected_by_database(self):
        server, tool = uuid4(), uuid4()
        self.db.add_all([McpToolReference(server_id=server, tool_id=tool) for _ in range(2)])
        with self.assertRaises(IntegrityError):
            self.db.flush()

    def test_empty_update_and_clear_are_distinct(self):
        for changes in [{}, {"tool_list": None}]:
            with self.assertRaises(HTTPException) as raised:
                ServerService._prepare_update_data(ServerUpdateRequest(**changes))
            self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(ServerService._prepare_update_data(ServerUpdateRequest(tool_list=[]))["tool_list"], [])
