"""Operation log: every management request that changes state leaves one record with operator, action and result."""
import unittest
from unittest.mock import patch

import httpx
from fastapi import FastAPI, Header, HTTPException
from starlette.applications import Starlette
from starlette.routing import Mount

from src.mcp_management.schemas.base_response import http_exception_handler
from src.utils.operation_log import OperationLog

# Importing the management routers creates the database engine, which reads settings().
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
        return self.log.call_args.kwargs

    async def test_write_request_is_logged_with_operator_action_and_result(self):
        response = await self.client.post("/api_mkt/tool", headers={"x-user-id": "u001"})
        self.assertEqual(response.status_code, 201)
        record = self.record()
        self.assertEqual((record["operator"], record["action"], record["method"], record["path"],
                          record["status"], record["error"]),
                         ("u001", "import_tools_from_spec", "POST", "/api_mkt/tool", 201, None))
        self.assertIsInstance(record["duration_ms"], float)

    async def test_failed_request_keeps_the_operator_default_and_the_error_message(self):
        response = await self.client.delete("/api_mkt/tool/7f3c")
        self.assertEqual(response.status_code, 404)
        record = self.record()
        self.assertEqual((record["operator"], record["action"], record["path"], record["status"],
                          record["error"]),
                         ("-", "delete_tool", "/api_mkt/tool/7f3c", 404, "MCP工具不存在"))

    async def test_validation_failure_is_logged(self):
        response = await self.client.post("/api_mkt/tool")  # x-user-id is required
        self.assertEqual(response.status_code, 422)
        record = self.record()
        self.assertEqual((record["operator"], record["action"], record["status"]), ("-", "import_tools_from_spec", 422))

    async def test_unhandled_exception_is_logged_as_500(self):
        response = await self.client.put("/api_mkt/servers/1", headers={"x-user-id": "u001"})
        self.assertEqual(response.status_code, 500)
        record = self.record()
        self.assertEqual((record["action"], record["status"], record["error"]), ("update_server", 500, "RuntimeError"))

    async def test_read_requests_and_unknown_routes_are_not_logged(self):
        response = await self.client.get("/api_mkt/tool", headers={"x-user-id": "u001"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((await self.client.post("/api_mkt/unknown")).status_code, 404)
        self.log.assert_not_called()

    async def test_path_keeps_the_service_context_path(self):
        host = Starlette(routes=[Mount("/baize-mcp-manage", app=build_app())])
        transport = httpx.ASGITransport(app=host, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", trust_env=False) as client:
            response = await client.post("/baize-mcp-manage/api_mkt/tool", headers={"x-user-id": "u001"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.record()["path"], "/baize-mcp-manage/api_mkt/tool")

    def test_install_management_adds_the_middleware(self):
        app = FastAPI()
        with patch("src.config.settings.settings", return_value=SETTINGS):
            from src.mcp_management.host import install_management
            install_management(app)
        self.assertIn(OperationLog, [middleware.cls for middleware in app.user_middleware])
