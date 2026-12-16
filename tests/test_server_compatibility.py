"""Regression checks for legacy endpoint writes and safe PostgreSQL diagnostics."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.table.mcp_crud import Base, McpServer
from src.mcp_management.errors import server_conflict
from src.mcp_management.schemas.base_response import sqlalchemy_error_handler
from src.mcp_management.schemas.server import ServerCreateRequest, ServerUpdateRequest
from src.mcp_management.services.server_service import ServerService


class ServerCompatibility(unittest.TestCase):
    def test_endpoint_writes(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            service = ServerService(db)
            request = ServerCreateRequest(name="test", description="sample", endpoint="/A//b", tool_list=[])
            key = service.create_server("owner", request).id
            row = db.get(McpServer, key)
            self.assertEqual(row.normalized_endpoint, "/A//b")
            row.normalized_endpoint = "/legacy"
            db.commit()
            service.update_server(ServerUpdateRequest(name="changed"), key, "owner")
            self.assertEqual(row.normalized_endpoint, "/legacy")
            service.update_server(ServerUpdateRequest(endpoint="/B//c"), key, "owner")
            self.assertEqual(row.normalized_endpoint, "/B//c")

    def test_conflicts(self):
        for name in (
            "uq_market_binding",
            "fk_tool_ref_tool",
            "uq_tool_ref_server_tool",
            "t_mcp_server_endpoint_key",
            "uq_server_endpoint",
            "uq_server_copy_normalized_endpoint",
            "t_mcp_server_normalized_endpoint_key",
        ):
            driver = Exception()
            driver.diag = SimpleNamespace(constraint_name=name)
            conflict = server_conflict(IntegrityError("", {}, driver), "/A")
            self.assertEqual(conflict.status_code, 400)
            self.assertIn("端点" if "endpoint" in name else "工具", conflict.detail)

    def test_unknown_constraint_is_logged_without_payload(self):
        driver = Exception("secret row")
        driver.sqlstate = "23502"
        driver.diag = SimpleNamespace(
            schema_name="market", table_name="t_mcp_server", column_name="normalized_endpoint", constraint_name=None
        )
        error = IntegrityError("secret query", {"secret": 1}, driver)
        with self.assertRaises(IntegrityError):
            server_conflict(error, "/A")
        request = Request({"type": "http", "method": "POST", "db_request_id": "sample"})
        with patch("src.mcp_management.schemas.base_response.logger") as log:
            response = asyncio.run(sqlalchemy_error_handler(request, error))
        self.assertEqual(response.status_code, 500)
        fmt, *args = log.error.call_args.args
        line = fmt.format(*args)
        self.assertNotIn("secret", line)
        self.assertNotIn(b"normalized_endpoint", response.body)
        for field in ("request_id=sample", "sqlstate=23502", "table=t_mcp_server", "column=normalized_endpoint"):
            self.assertIn(field, line)
