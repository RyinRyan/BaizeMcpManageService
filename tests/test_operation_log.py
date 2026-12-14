"""Operation log: every management request including queries leaves one record with operator, action and result."""
import asyncio
import unittest
from unittest.mock import Mock, patch

import httpx
from fastapi import FastAPI, Header, HTTPException
from starlette.applications import Starlette
from starlette.routing import Mount

from src.mcp_management.schemas.base_response import http_exception_handler
from src.utils.operation_log import OperationLog

# Isolated settings for management tests.
SETTINGS = {
    "server": {"host": "127.0.0.1", "port": 8000, "log_level": "INFO"},
    "database": {"url": "postgresql+psycopg://user:password@127.0.0.1:1/none",
                 "pool_size": 20, "max_overflow": 20, "pool_timeout": 5},
    "mcp": {"baizeagent": {"url": "http://127.0.0.1:1/v1", "subscribed": "http://127.0.0.1:1/subscribed",
                           "apiKey": "http://127.0.0.1:1/apiKey"}},
    "textwise": {"url": ""},
}


def build_app():
    """A host app with the handlers of the management API but no database behind the routes."""
    app = FastAPI()
    app.add_middleware(OperationLog)

    @app.delete("/bz_router/tool/{app_id}")
    def remove_tool(app_id: str):
        with patch("src.config.settings.settings", return_value=SETTINGS):
            from src.mcp_management.services.baizeagents_service import BaizeagentsService
        db = Mock()
        db.query.return_value.filter_by.return_value.delete.return_value = 1
        if app_id == "rollback":
            db.commit.side_effect = RuntimeError("private database error")
        BaizeagentsService(db).remove_tool(app_id)
        return {}

    @app.post("/api_mkt/tool", status_code=201)
    async def import_tools_from_spec(x_user_id: str = Header(...)):
        return {"ok": True}

    @app.delete("/api_mkt/tool/{tool_id}")
    async def delete_tool(tool_id: str):
        raise HTTPException(status_code=404, detail="MCP工具不存在")

    @app.put("/api_mkt/servers/{server_id}", status_code=201)
    async def update_server(server_id: str):
        raise RuntimeError("simulated failure")

    @app.get("/api_mkt/tool")
    async def list_tools(x_user_id: str = Header(...)):
        return []

    app.add_exception_handler(HTTPException, http_exception_handler)
    return app


class OperationLogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        patcher = patch("src.utils.operation_log.log_operation")
        self.log = patcher.start()
        self.addCleanup(patcher.stop)
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=build_app(), raise_app_exceptions=False),
            base_url="http://test", trust_env=False))

    def record(self):
        self.log.assert_called_once()
        record = self.log.call_args.kwargs
        self.assertEqual(record["operator_ip"], "127.0.0.1")
        self.assertEqual(len(record["log_ID"]), 32)
        self.assertLessEqual(record["operation_time"], record["operation_end_time"])
        self.assertLessEqual(record["operation_end_time"], record["log_print_time"])
        return record

    async def test_sync_service_isolation(self):
        ids = {f"app{i}" for i in range(12)}
        responses = await asyncio.gather(*(self.client.delete(
            f"/bz_router/tool/{key}", headers={"x-user-id": key}) for key in ids))
        self.assertTrue(all(response.status_code == 200 for response in responses))
        self.assertEqual(self.log.call_count, len(ids))
        events = [call.kwargs for call in self.log.call_args_list]
        self.assertEqual({event["object_id"] for event in events}, ids)
        for event in events:
            self.assertEqual(event["object_id"], event["operator"])
            self.assertEqual(event["object_type"], "白泽智能体")
            self.assertEqual(event["operation_type"], "注销")
            self.assertEqual(event["operation_result"], "成功")

    async def test_failed_commit(self):
        response = await self.client.delete("/bz_router/tool/rollback")
        self.assertEqual(response.status_code, 500)
        event = self.record()
        self.assertEqual(event["object_id"], "rollback")
        self.assertEqual(event["operation_result"], "失败")
        self.assertNotIn("private database error", str(event))

    async def test_import(self):
        await self.client.post("/api_mkt/tool", headers={"x-user-id": "u001"})
        event = self.record()
        self.assertEqual((event["operator"], event["operation_type"], event["operation_commands"],
                          event["operation_result"]), ("u001", "导入", "增", "成功"))

    async def test_failures(self):
        for method, path, status in [("DELETE", "/api_mkt/tool/7f3c", 404), ("POST", "/api_mkt/tool", 422),
                                     ("PUT", "/api_mkt/servers/1", 500)]:
            self.log.reset_mock()
            response = await self.client.request(method, path)
            self.assertEqual(response.status_code, status)
            event = self.record()
            self.assertEqual(event["operation_result"], "失败")
            self.assertIn(f"{path} HTTP {status}", event["operation_context"])
            self.assertNotIn("simulated failure", str(event))

    async def test_query_and_unknown_route(self):
        await self.client.get("/api_mkt/tool?filter=secret", headers={"x-user-id": "u001"})
        await self.client.post("/api_mkt/unknown")
        event = self.record()
        self.assertEqual(event["operation_type"], "查询")
        self.assertEqual(event["object_id"], "GET /api_mkt/tool")
        self.assertNotIn("secret", str(event))

    async def test_path_keeps_the_service_context_path(self):
        host = Starlette(routes=[Mount("/baize-mcp-manage", app=build_app())])
        transport = httpx.ASGITransport(app=host, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", trust_env=False) as client:
            response = await client.post("/baize-mcp-manage/api_mkt/tool", headers={"x-user-id": "u001"})
        self.assertEqual(response.status_code, 201)
        self.assertIn("/baize-mcp-manage/api_mkt/tool", self.record()["operation_context"])

    async def test_install_management_adds_the_middleware(self):
        app = FastAPI()
        with patch("src.config.settings.settings", return_value=SETTINGS):
            from src.mcp_management.host import install_management
            install_management(app)
        from src.database.conn import get_db
        app.dependency_overrides[get_db] = lambda: None
        self.assertIn(OperationLog, [middleware.cls for middleware in app.user_middleware])
        async def check_router():
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://test", trust_env=False) as client:
                await client.post("/api_mkt/tool")
            self.assertEqual(self.record()["object_id"], "POST /api_mkt/tool")

        await check_router()
