"""Preserve the existing HTTP contract while mapping named database conflicts centrally."""

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from .schemas.tool import duplicate_tool_name_message


class DuplicateTool(HTTPException):
    def __init__(self, name: str, status: int = 400, *, baize: bool = False):
        prefix = "[duplicate name] " if baize else ""
        super().__init__(status, prefix + duplicate_tool_name_message(name))


class Forbidden(HTTPException):
    def __init__(self, detail: str):
        super().__init__(403, detail)


def constraint_name(error: IntegrityError) -> str | None:
    return getattr(getattr(error.orig, "diag", None), "constraint_name", None)


def server_conflict(error: IntegrityError, endpoint: str | None) -> HTTPException:
    constraint = constraint_name(error)
    if constraint == "fk_tool_ref_tool":
        return HTTPException(400, "包含无效MCP工具ID")
    if constraint in {"uq_market_binding", "uq_tool_ref_server_tool"}:
        return HTTPException(400, "不能重复绑定同一个MCP工具")
    if constraint in {
        "t_mcp_server_endpoint_key",
        "uq_server_endpoint",
        "uq_server_copy_normalized_endpoint",
        "t_mcp_server_normalized_endpoint_key",
    }:
        return HTTPException(400, f"端点{endpoint}与已有MCP服务重复，请修改后重试；")
    raise error
