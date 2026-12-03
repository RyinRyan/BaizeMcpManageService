#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
"""Baize agent REST API under /bz_router: register and remove Dify applications as tools."""

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from src.database.conn import get_db
from src.mcp_management.schemas.baize_agent import BaizeAgentAddToolRequest
from src.mcp_management.schemas.base_response import BaseResponse
from src.mcp_management.services.baizeagents_service import BaizeagentsService

router = APIRouter()


def get_baizegaents_service(db: Session = Depends(get_db)) -> BaizeagentsService:
    return BaizeagentsService(db)


@router.post("/tool", operation_id="add_tool")
def add_tool(app_info: BaizeAgentAddToolRequest,
             x_user_id: str = Header(...),
             baizeagents_service: BaizeagentsService = Depends(get_baizegaents_service)
             ) -> BaseResponse[list[str]]:
    tools_name = baizeagents_service.add_tool(app_info, x_user_id)
    return BaseResponse[list](
        data=tools_name
    )


@router.delete("/tool/{app_id}", operation_id="remove_tool")
def remove_tool(app_id: str,
                baizeagents_service: BaizeagentsService = Depends(get_baizegaents_service)
                ):
    baizeagents_service.remove_tool(app_id)
    return BaseResponse()

