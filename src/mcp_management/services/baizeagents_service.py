"""Business logic for registering and removing Baize agent tools."""
import json
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from src.database.table.baize_table import BaizeTool
from src.mcp_management.schemas.tool import duplicate_tool_name_message
from src.tool_definition.baize_schema import make_spec
from src.utils.decorators import transactional
from src.utils.operation_log import set_operation_context


class BaizeagentsService:
    def __init__(self, db):
        self.db = db

    @transactional
    def add_tool(self, app_info, author):
        set_operation_context("白泽智能体", app_info.appId, "注册", f"注册白泽智能体：{app_info.operationId}")
        try:
            spec = make_spec(app_info)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        name = app_info.operationId
        if self.db.query(BaizeTool).filter_by(tool_name=name).first():
            # AM matches this marker to select its frontend error.
            raise HTTPException(409, f"[duplicate name] {duplicate_tool_name_message(name)}")
        self.db.add(BaizeTool(agent_name=name, tool_name=name, app_id=app_info.appId,
                              author=author, tool_openapi=json.dumps(spec, ensure_ascii=False),
                              pv=0, uv=0))
        try:
            self.db.flush()
        except IntegrityError as exc:
            if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "uq_baize_tool_name":
                raise HTTPException(409, f"[duplicate name] {duplicate_tool_name_message(name)}") from exc
            raise HTTPException(409, "Application or tool already registered") from exc
        return [name]

    @transactional
    def remove_tool(self, app_id):
        set_operation_context("白泽智能体", app_id, "注销", "注销白泽智能体")
        count = self.db.query(BaizeTool).filter_by(app_id=app_id).delete(synchronize_session=False)
        if not count:
            raise HTTPException(404, "工具未找到")
