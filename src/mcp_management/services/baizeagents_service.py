"""Business logic for registering and removing Baize agent tools."""

import json

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.mapper import baize_mapper
from src.database.table.baize_table import BaizeTool
from src.mcp_management.errors import DuplicateTool, constraint_name
from src.mcp_management.schemas.baize_agent import BaizeAgentAddToolRequest
from src.tool_definition.baize_schema import make_spec
from src.utils.decorators import transactional
from src.utils.operation_log import set_operation_context


class BaizeAgentService:
    def __init__(self, db: Session):
        self.db = db

    @transactional
    def add_tool(self, app_info: BaizeAgentAddToolRequest, author: str) -> list[str]:
        set_operation_context("白泽智能体", app_info.appId, "注册", f"注册白泽智能体：{app_info.operationId}")
        try:
            spec = make_spec(app_info)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        name = app_info.operationId
        if baize_mapper.name_exists(self.db, name):
            # AM matches this marker to select its frontend error.
            raise DuplicateTool(name, 409, baize=True)
        self.db.add(
            BaizeTool(
                agent_name=name,
                tool_name=name,
                app_id=app_info.appId,
                author=author,
                tool_openapi=json.dumps(spec, ensure_ascii=False),
                pv=0,
                uv=0,
            )
        )
        try:
            self.db.flush()
        except IntegrityError as exc:
            if constraint_name(exc) == "uq_baize_tool_name":
                raise DuplicateTool(name, 409, baize=True) from exc
            raise HTTPException(409, "Application or tool already registered") from exc
        return [name]

    @transactional
    def remove_tool(self, app_id: str) -> None:
        set_operation_context("白泽智能体", app_id, "注销", "注销白泽智能体")
        count = baize_mapper.delete_application(self.db, app_id)
        if not count:
            raise HTTPException(404, "工具未找到")
