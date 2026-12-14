#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
"""Business logic for market servers: creation, listing, details, update and deletion."""

from datetime import datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from fastapi_pagination import Page
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.database.mapper import server_mapper, tool_mapper, tool_reference_mapper
from src.database.mapper.server_mapper import update_server_info
from src.database.table.mcp_crud import McpServer
from src.mcp_management.errors import server_conflict
from src.mcp_management.schemas.base_response import HttpStatusCode
from src.mcp_management.schemas.server import (
    ServerCreateRequest,
    ServerDetailsResponse,
    ServerResponse,
    ServerUpdateRequest,
)
from src.mcp_management.schemas.tool import ToolResponse
from src.mcp_management.schemas.tool_reference import ToolReferenceCreate
from src.utils.common_logger import logger
from src.utils.constants import TZ_UTC_8
from src.utils.decorators import transactional
from src.utils.operation_log import set_operation_context


class ServerService:
    def __init__(self, db: Session):
        self.db = db

    @transactional
    def create_server(self, user_id: str, server_create: ServerCreateRequest) -> ServerResponse:
        """
        Create a server.
        :param user_id: The w3 account of the creator.
        :param server_create: The create request.
        :return: The success response of the creation.
        """
        set_operation_context("MCP服务", "-", "创建", "创建MCP服务")
        try:
            self._validate_tools(server_create.tool_list)
            server_create.id = uuid4()
            server_create.author = user_id
            server_create.created_at = datetime.now(TZ_UTC_8).replace(tzinfo=None)
            server_create.updated_at = datetime.now(TZ_UTC_8).replace(tzinfo=None)
            mcp_server = server_mapper.create_server(db=self.db, server_create=server_create)

            tools_count = self._bind_tools(mcp_server.id, server_create.tool_list)
            logger.info(
                f"[ServerService] Server {server_create.id} has been created successfully. It has {tools_count} tools"
            )
            set_operation_context("MCP服务", mcp_server.id, "创建", f"创建MCP服务：{mcp_server.name}")
            server_response = ServerResponse.model_validate(mcp_server)
            server_response.tools_count = tools_count

            return server_response
        except IntegrityError as e:
            raise server_conflict(e, server_create.endpoint) from e

    @transactional
    def delete_server(self, server_id: UUID, user_id: str) -> None:
        """
        Delete a mcp_server.
        :param server_id: The ID of the mcp_server to be deleted.
        :return: The delete response.
        """
        set_operation_context("MCP服务", server_id, "删除", "删除MCP服务")
        mcp_server = self._get_server(server_id)
        self._check_permissions(mcp_server, user_id)
        set_operation_context("MCP服务", mcp_server.id, "删除", f"删除MCP服务：{mcp_server.name}")
        tool_reference_mapper.delete_tool_reference(db=self.db, server_id=server_id)
        logger.info(f"[ServerService] The tools reference of mcp_server {server_id} has been deleted successfully.")
        server_mapper.delete_server(db=self.db, server_id=server_id)
        logger.info(f"[ServerService] The mcp_server {server_id} has been deleted successfully.")

    def get_server(self, server_id: UUID) -> ServerDetailsResponse:
        """
        Get server info and tools under the server.
        :param server_id: The server ID.
        :return: The get server response.
        """
        set_operation_context("MCP服务", server_id, "查询", "查询MCP服务")
        mcp_server = self._get_server(server_id)
        mcp_tools = tool_mapper.get_tools_by_server(db=self.db, server_id=server_id)
        set_operation_context("MCP服务", mcp_server.id, "查询", f"查询MCP服务：{mcp_server.name}")
        response = ServerDetailsResponse.model_validate(mcp_server)
        response.tools = [ToolResponse.model_validate(mcp_tool) for mcp_tool in mcp_tools]
        return response

    @staticmethod
    def _server_page(rows):
        return [
            ServerResponse.model_validate(server).model_copy(update={"tools_count": total}) for server, total in rows
        ]

    def filter_server(
        self,
        server_filter: str | None = None,
        sort_by: str | None = None,
        sort_order: str = "asc",
        author: str | None = None,
    ) -> Page[ServerResponse]:
        set_operation_context("MCP服务", "servers", "查询", "查询MCP服务列表")
        try:
            page = server_mapper.search_servers_with_pagination(
                db=self.db,
                keyword=server_filter,
                transform=self._server_page,
                sort_by=sort_by,
                sort_order=sort_order,
                author=author,
            )
            if not isinstance(page, Page):
                raise RuntimeError("Expected the configured page model")
            return page
        except tool_mapper.InvalidSort as exc:
            raise HTTPException(422, "Invalid sort") from exc

    @transactional
    def update_server(self, server_update: ServerUpdateRequest, server_id: UUID, user_id: str) -> ServerResponse:
        """
        Update server info and tools under the server.
        :param server_update: The update request.
        :param server_id: The ID of the server to be updated.
        :return: The updated server response.
        """
        set_operation_context("MCP服务", server_id, "修改", "修改MCP服务")
        mcp_server = self._get_server(server_id)
        self._check_permissions(mcp_server, user_id)
        update_data = self._prepare_update_data(server_update)

        try:
            tools_count = self._update_server_tools(mcp_server.id, update_data)
            if update_data:
                logger.info(f"Updating server info for {mcp_server.id}")
                update_server_info(db=self.db, server=mcp_server, update_data=update_data)
                logger.info(f"Successfully updated server info for {mcp_server.id}")
            set_operation_context("MCP服务", mcp_server.id, "修改", f"修改MCP服务：{mcp_server.name}")
            response = ServerResponse.model_validate(mcp_server)
            response.tools_count = tools_count
            return response
        except IntegrityError as e:
            raise server_conflict(e, server_update.endpoint) from e

    def _validate_tools(self, tool_list: list[UUID]) -> None:
        if tool_list is None:
            raise HTTPException(422, "工具列表不能为 null")
        ids = set(tool_list)
        if len(ids) != len(tool_list):
            raise HTTPException(400, "不能重复绑定同一个MCP工具")
        if ids and ids != tool_mapper.existing_ids(self.db, ids):
            raise HTTPException(400, "包含无效MCP工具ID")

    @staticmethod
    def _prepare_update_data(server_update: ServerUpdateRequest) -> dict:
        changes = server_update.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(HttpStatusCode.VALIDATION_ERROR, detail="MCP服务更新信息为空，请修改后重试")
        if any(changes[key] is None for key in changes):
            raise HTTPException(422, "更新字段不能为 null")
        changes["updated_at"] = datetime.now(TZ_UTC_8).replace(tzinfo=None)
        return changes

    def _get_server(self, server_id: UUID) -> McpServer:
        mcp_server = server_mapper.get_server(db=self.db, server_id=server_id)
        if not mcp_server:
            logger.warning(f"Server {server_id} not found.")
            raise HTTPException(HttpStatusCode.NOT_FOUND, detail="MCP服务不存在")
        return mcp_server

    def _check_permissions(self, mcp_server: McpServer, user_id: str):
        if user_id != mcp_server.author:
            logger.warning(f"User {user_id} does not have permission to update server {mcp_server.name}.")
            raise HTTPException(status_code=403, detail=f"当前用户 {user_id} 没有权限操作MCP服务: {mcp_server.name}")

    def _update_server_tools(self, server_id: UUID, update_data: dict) -> int:
        if "tool_list" in update_data:
            logger.info(f"Start update server {server_id} tools.")
            tool_list = update_data.pop("tool_list")
            self._validate_tools(tool_list)
            tool_reference_mapper.delete_tool_reference(db=self.db, server_id=server_id)
            tools_count = self._bind_tools(server_id, tool_list)
            logger.info(f"Server {server_id} tools has been updated successfully. It has {tools_count} tools")
            return tools_count
        return tool_reference_mapper.count_tool_reference(db=self.db, server_id=server_id)

    def _bind_tools(self, server_id: UUID, ids: list[UUID]) -> int:
        rows = [ToolReferenceCreate(id=uuid4(), tool_id=key, server_id=server_id) for key in ids]
        return tool_reference_mapper.create_tool_reference(self.db, rows)
