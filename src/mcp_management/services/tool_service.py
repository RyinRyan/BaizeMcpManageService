#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
"""Business logic for market tools: import from OpenAPI, update, listing and deletion."""
from datetime import datetime
from typing import List, Dict
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from sqlalchemy.orm import Session

from src.database.mapper import tool_mapper, tool_reference_mapper
from src.database.table.mcp_crud import McpTool
from src.mcp_management.schemas.base_response import HttpStatusCode
from src.mcp_management.schemas.spec import OpenApiSpecBase
from src.mcp_management.schemas.tool import duplicate_tool_name_message, ToolResponse, ToolCreate
from anyio import from_thread
from src.utils.common_logger import logger
from src.utils.constants import TZ_UTC_8
from src.utils.decorators import transactional
from src.utils.operation_log import set_operation_context
from src.tool_definition.importer import compile_import, ImportedTool
from src.utils.time_util import date_format


class ToolService:
    def __init__(self, db: Session):
        self.db = db

    @transactional
    def import_tools_from_spec(self, openapi_spec: Dict, user_id: str) -> List[ToolResponse]:
        """
        因spec文件更新而更新tools

        :param openapi_spec: openapi文件
        :param user_id: 用户ID
        :return: 更新后的tools
        """
        set_operation_context("MCP工具", "-", "导入", "导入MCP工具")
        try:
            tool_integrations = from_thread.run(compile_import, openapi_spec)
            base_url = openapi_spec['servers'][0]['url']
            title = openapi_spec['info']['title']
            logger.info('Spec {} parse success.', title)

            tools_create = self._create_tools(tool_integrations, user_id, base_url)
            self._update_or_insert_tools(tools_create, user_id)

            sample = tools_create[:20]
            ids = ",".join(str(item.id) for item in sample) or "-"
            names = "、".join(item.name for item in sample)
            suffix = "（仅列前20项）" if len(tools_create) > 20 else ""
            set_operation_context("MCP工具", ids, "导入", f"导入{len(tools_create)}个MCP工具{suffix}：{names}")
            return [ToolResponse.model_validate(t) for t in tools_create]

        except ValueError as e:
            logger.error(f'Invalid OpenAPI file, {e}')
            raise HTTPException(HttpStatusCode.VALIDATION_ERROR, detail='OpenApi文档格式不正确')

    @transactional
    def update_tools_from_spec(self, tool_id, openapi_spec, user_id):
        set_operation_context("MCP工具", tool_id, "修改", "修改MCP工具")
        old = self._get_tool(tool_id)
        if old.author != user_id:
            raise HTTPException(403, "只有工具作者可以更新")
        try:
            items = from_thread.run(compile_import, openapi_spec)
            if len(items) != 1:
                raise ValueError("单个工具更新要求恰好一个 operation")
            create, = self._create_tools(items, user_id, openapi_spec["servers"][0]["url"])
            if create.name != old.name:
                self._require_free_name(create.name, old.id, status_code=409)
            for key in ("name", "description", "base_url", "path", "method", "route",
                        "input_schema", "output_schema"):
                setattr(old, key, getattr(create, key))
            old.updated_at = datetime.now(TZ_UTC_8)
            self.db.flush()
            set_operation_context("MCP工具", tool_id, "修改", f"修改MCP工具：{old.name}")
            return ToolResponse.model_validate(old)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except IntegrityError as exc:
            raise HTTPException(409, "工具名称或地址冲突") from exc

    @transactional
    def delete_tool(self, tool_id: UUID, user_id: str):
        set_operation_context("MCP工具", tool_id, "删除", "删除MCP工具")
        try:
            # 查询工具
            tool = self._get_tool(tool_id)

            if user_id != tool.author:
                raise HTTPException(status_code=403, detail=f"当前用户没有权限删除MCP工具: {tool.name}")

            # 删除工具

            # 检查工具是否在服务器中
            self._check_tool_reference(tool, tool_id)
            set_operation_context("MCP工具", tool_id, "删除", f"删除MCP工具：{tool.name}")
            tool_mapper.delete_tool_by_id(self.db, tool_id)

            # 从服务器管理器中移除工具


        except (ValidationError, SQLAlchemyError) as e:
            logger.exception(f'Failed to delete tool: {e}')
            raise HTTPException(HttpStatusCode.SERVER_ERROR, detail='删除MCP工具失败')

    def get_tool(self, tool_id: UUID):
        set_operation_context("MCP工具", tool_id, "查询", "查询MCP工具")
        try:
            tool = self._get_tool(tool_id)
            set_operation_context("MCP工具", tool_id, "查询", f"查询MCP工具：{tool.name}")
            return ToolResponse.model_validate(tool)
        except (ValidationError, SQLAlchemyError) as e:
            logger.exception(f'Failed to get tool: {e}')
            raise HTTPException(HttpStatusCode.SERVER_ERROR, detail='获取MCP工具失败')

    def filter_tools(self, tool_filter: str = None, sort_by: str = None, sort_order: str = "asc", author: str = None):
        set_operation_context("MCP工具", "tools", "查询", "查询MCP工具列表")
        try:
            return tool_mapper.search_tools_with_pagination(
                self.db,
                tool_filter,
                sort_by,
                sort_order,
                author
            )
        except tool_mapper.InvalidSort as exc:
            raise HTTPException(422, "Invalid sort") from exc
        except SQLAlchemyError as e:
            logger.exception(f'Failed to get filtered tool: {e}')
            raise HTTPException(HttpStatusCode.SERVER_ERROR, detail='获取MCP工具失败')

    def _create_tools(self, tool_integrations: List[ImportedTool], user_id: str, base_url: str) -> List[ToolCreate]:
        tools_create = []
        for tool_integration in tool_integrations:
            tool = tool_integration.tool
            route = tool_integration.route
            tool_create = ToolCreate(
                id=uuid4(),
                name=tool.name,
                description=tool.description or tool.name,
                base_url=base_url,
                path=route['path'],
                method=route['method'],
                author=user_id,
                created_at=datetime.now(TZ_UTC_8).replace(tzinfo=None),
                updated_at=datetime.now(TZ_UTC_8).replace(tzinfo=None),
                route=route,
                input_schema=tool_integration.input_schema,
                output_schema=tool_integration.output_schema
            )
            tools_create.append(tool_create)
        return tools_create

    def _update_or_insert_tools(self, tools: List[ToolCreate], user_id: str) -> None:
        addresses = [(item.base_url, item.path, item.method) for item in tools]
        candidates = tool_mapper.import_candidates(self.db, addresses, [item.name for item in tools])
        by_address = {(item.base_url, item.path, item.method): item for item in candidates}
        owners: dict[str, set[UUID]] = {}
        for item in candidates:
            owners.setdefault(item.name, set()).add(item.id)

        for tool, address in zip(tools, addresses, strict=True):
            old_tool = by_address.get(address)
            if old_tool and user_id != old_tool.author:
                raise HTTPException(403, f"MCP工具 {tool.name} 基础url和路径与他人MCP工具 {old_tool.name} 重复，请修改后重试；")
            if (not old_tool or old_tool.name != tool.name) and owners.get(tool.name):
                raise HTTPException(400, duplicate_tool_name_message(tool.name))
            try:
                if old_tool:
                    owners[old_tool.name].discard(old_tool.id)
                    tool.id = old_tool.id
                    tool_mapper.update_tool(self.db, old_tool, tool)
                else:
                    created = McpTool(**tool.model_dump())
                    tool_mapper.insert_tool(self.db, created)
                    by_address[address] = created
                owners.setdefault(tool.name, set()).add(tool.id)
            except IntegrityError as e:
                constraint = getattr(getattr(e.orig, "diag", None), "constraint_name", None)
                if constraint == "uq_base_url_path_method":
                    raise HTTPException(409, "工具地址冲突") from e
                if constraint != "uq_market_tool_name":
                    raise
                raise HTTPException(status_code=400, detail=duplicate_tool_name_message(tool.name)) from e

    def _require_free_name(self, name: str, tool_id: UUID | None = None, status_code: int = 400):
        """Reject ``name`` when a tool other than ``tool_id`` already uses it."""
        if tool_mapper.search_other_tool_by_name(self.db, name, tool_id):
            raise HTTPException(status_code=status_code, detail=duplicate_tool_name_message(name))

    def _check_tool_reference(self, tool, tool_id):
        server_id = tool_reference_mapper.is_tool_in_server(db=self.db, tool_id=tool_id)
        if server_id:
            logger.warning(f'{tool.name} still in server {server_id}')
            tool_reference_mapper.delete_tool_reference_by_tool_id(db=self.db, tool_id=tool_id)


    def _get_tool(self, tool_id):
        tool = tool_mapper.search_tool_by_id(tool_id, self.db)
        if tool is None:
            raise HTTPException(status_code=404, detail=f"MCP工具不存在")
        return tool
