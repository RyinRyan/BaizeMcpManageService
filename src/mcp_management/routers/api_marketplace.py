#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
"""Market management REST API under /api_mkt: tools, servers and the bindings between them."""
from typing import Dict
from uuid import UUID

from src.mcp_management.services.author_display import display_response
from fastapi import Request, APIRouter, Header, Depends
from fastapi_pagination import Page
from fastapi_pagination.api import pagination_ctx

from src.mcp_management.schemas.base_response import BaseResponse
from src.mcp_management.schemas.server import ServerCreateRequest, ServerResponse, ServerDetailsResponse, \
    ServerUpdateRequest
from src.mcp_management.schemas.tool import ToolResponse
from src.mcp_management.services import get_service
from src.mcp_management.services.server_service import ServerService
from src.mcp_management.services.tool_service import ToolService
from src.utils.common_logger import logger

router = APIRouter()


@router.post("/tool", response_model=BaseResponse[list[ToolResponse]], status_code=201)
def import_tools_from_spec(
        request: Request,
        spec: Dict,
        x_user_id: str = Header(...),
        tool_service: ToolService = Depends(get_service(ToolService))
) -> BaseResponse[list[ToolResponse]]:
    """
    Import and parse the spec, then insert into tools
    :param tool_service:  ToolService
    :param spec: spec file
    :param x_user_id: user id
    :return: list of inserted tools
    """
    data = tool_service.import_tools_from_spec(openapi_spec=spec, user_id=x_user_id)
    return BaseResponse(data=display_response(request, data, data))


@router.delete("/tool/{tool_id}", status_code=200)
def delete_tool(
        tool_id: UUID,
        x_user_id: str = Header(...),
        tool_service: ToolService = Depends(get_service(ToolService))
):
    """
    Import and parse the spec, then insert into tools
    :param tool_service:  ToolService
    :param spec: spec file
    :param x_user_id: user id
    :return: list of inserted tools
    """
    tool_service.delete_tool(tool_id, x_user_id)
    return BaseResponse()


@router.put("/tool/{tool_id}", response_model=BaseResponse[ToolResponse], status_code=201)
def update_tool(
        request: Request,
        spec: dict,
        tool_id: UUID,
        x_user_id: str = Header(...),
        tool_service: ToolService = Depends(get_service(ToolService))
) -> BaseResponse[ToolResponse]:
    """
    Import and parse the spec, then insert into tools
    :param tool_service:  ToolService
    :param tool_id: ID
    :param spec: spec file
    :param x_user_id: user id
    :return: list of inserted tools
    """

    data = tool_service.update_tools_from_spec(tool_id=tool_id, openapi_spec=spec, user_id=x_user_id)
    return BaseResponse(data=display_response(request, data, [data]))


@router.get("/tool/{tool_id}", status_code=200, response_model=BaseResponse[ToolResponse])
def get_tool(
        request: Request,
        tool_id: UUID,
        x_user_id: str = Header(...),
        tool_service: ToolService = Depends(get_service(ToolService)),
) -> BaseResponse[ToolResponse]:
    """
    Import and parse the spec, then insert into tools
    :param tool_service:  ToolService
    :param spec: spec file
    :param x_user_id: user id
    :return: list of inserted tools
    """
    data = tool_service.get_tool(tool_id=tool_id)
    tool_service.db.close()
    return BaseResponse(data=display_response(request, data, [data]))


@router.get("/tool",
            response_model=BaseResponse[Page[ToolResponse]],
            status_code=200,
            dependencies=[Depends(pagination_ctx(Page[ToolResponse]))]
            )
def list_tools(
        request: Request,
        filter: str = None,
        sort_by: str = "updated_at",
        sort_order: str = "asc",
        author: str = None,
        x_user_id: str = Header(...),
        tool_service: ToolService = Depends(get_service(ToolService)),
):
    page_result = tool_service.filter_tools(
        tool_filter=filter,
        sort_by=sort_by,
        sort_order=sort_order,
        author=author
    )
    tool_service.db.close()
    return BaseResponse(data=display_response(request, page_result, page_result.items))


@router.post("/servers", status_code=201, response_model=BaseResponse[ServerResponse])
def create_server(
        request: Request,
        server_create: ServerCreateRequest,
        x_user_id: str = Header(...),
        server_service: ServerService = Depends(get_service(ServerService))
) -> BaseResponse[ServerResponse]:
    """
    Create a server
    :param server_service: ServerService
    :param server_create: Request body for creating a server
    :param x_user_id: User w3 account
    :return: Information of the created server and the number of included tools
    """
    data = server_service.create_server(user_id=x_user_id, server_create=server_create)
    return BaseResponse(data=display_response(request, data, [data]))


@router.delete("/servers/{server_id}", status_code=200)
def delete_server(
        server_id: UUID,
        x_user_id: str = Header(...),
        server_service: ServerService = Depends(get_service(ServerService))
):
    """
    Delete a server
    :param server_service: ServerService
    :param server_id: ID of the server to delete
    :param x_user_id: User w3 account
    :return: delete response
    """
    server_service.delete_server(server_id=server_id, user_id=x_user_id)
    return BaseResponse()


@router.get("/servers/{server_id}", status_code=200, response_model=BaseResponse[ServerDetailsResponse])
def get_server(
        request: Request,
        server_id: UUID,
        x_user_id: str = Header(...),
        server_service: ServerService = Depends(get_service(ServerService))
) -> BaseResponse[ServerDetailsResponse]:
    """
    Get server information by ID
    :param server_service: ServerService
    :param server_id: Server ID
    :param x_user_id: User w3 account
    :return: Server information
    """
    data = server_service.get_server(server_id=server_id)
    server_service.db.close()
    return BaseResponse(data=display_response(request, data, [data, *(data.tools or [])]))


@router.get("/servers", status_code=200,
            response_model=BaseResponse[Page[ServerResponse]],
            dependencies=[Depends(pagination_ctx(Page[ServerResponse]))]
            )
def list_server(
        request: Request,
        filter: str = None,  # 添加默认值
        sort_by: str = "updated_at",  # 新增:排序字段
        sort_order: str = "asc",  # 新增:排序方向,默认升序
        author: str = None,
        x_user_id: str = Header(...),
        server_service: ServerService = Depends(get_service(ServerService))
) -> BaseResponse[dict]:
    """
    Get server information by ID
    :param server_service: ServerService
    :param filter: Filter string
    :param sort_by: Sort field name
    :param sort_order: Sort order (asc/desc)
    :param x_user_id: User w3 account
    :return: Server information
    """
    servers = server_service.filter_server(
        server_filter=filter,
        sort_by=sort_by,
        sort_order=sort_order,
        author=author
    )
    server_service.db.close()
    return BaseResponse(data=display_response(request, servers, servers.items))


@router.put("/servers/{server_id}", status_code=201, response_model=BaseResponse[ServerResponse])
def update_server(
        request: Request,
        server_update: ServerUpdateRequest,
        server_id: UUID,
        x_user_id: str = Header(...),
        server_service: ServerService = Depends(get_service(ServerService))
) -> BaseResponse[ServerResponse]:
    """
    Update Server
    :param server_id: ID
    :param server_update: Information to update for the server
    :param server_service: ServerService
    :param x_user_id: User w3 account
    :return: Server information
    """
    data = server_service.update_server(server_update=server_update, server_id=server_id, user_id=x_user_id)
    return BaseResponse(data=display_response(request, data, [data]))
