"""Business logic for registering and removing Baize agent tools."""
import json
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from src.database.table.baize_table import BaizeTool
from src.mcp_management.schemas.tool import duplicate_tool_name_message
from src.mcp_runtime.baize_schema import make_spec
from src.utils.decorators import transactional


class BaizeagentsService:
    def __init__(self, db):
        self.db = db

    @transactional
    def add_tool(self, app_info, author):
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
            raise HTTPException(409, "Application or tool already registered") from exc
        return [name]

    @transactional
    def remove_tool(self, app_id):
        count = self.db.query(BaizeTool).filter_by(app_id=app_id).delete(synchronize_session=False)
        if not count:
            raise HTTPException(404, "工具未找到")
