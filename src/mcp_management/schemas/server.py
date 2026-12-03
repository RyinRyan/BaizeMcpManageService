#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
from datetime import datetime
from typing import Optional, List
from uuid import UUID

from pydantic import BaseModel, Field

from src.mcp_management.schemas.tool import ToolResponse


class ServerBase(BaseModel):
    """服务器基础模型"""
    name: str = Field(..., min_length=1, description="服务器名称")
    description: str = Field(..., min_length=1, description="服务器描述")
    endpoint: str = Field(..., min_length=1, description="服务器端点")
    author: Optional[str] = Field(None, description="作者")
    created_at: Optional[datetime] = Field(None, description="创建时间")
    updated_at: Optional[datetime] = Field(None, description="更新时间")
    pv: Optional[int] = Field(default=0, ge=0, description="页面浏览量")
    uv: Optional[int] = Field(default=0, ge=0, description="独立访客数")

    model_config = {
        "json_encoders": {
            datetime: lambda v: v.isoformat() if v else None
        }
    }


class ServerCreateRequest(ServerBase):
    """服务器创建请求模型"""
    id: Optional[UUID] = Field(None, description="服务器ID")
    tool_list: List[UUID] = Field(..., description="工具列表")

    model_config = {
        "from_attributes": True
    }


class ServerUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    endpoint: Optional[str] = None
    tool_list: Optional[list[UUID]] = None


class ServerResponse(ServerBase):
    author_display: str = ""
    id: UUID
    tools_count: Optional[int] = None

    model_config = {
        "from_attributes": True
    }


class ServerDetailsResponse(ServerBase):
    author_display: str = ""
    id: UUID
    tools: Optional[list[ToolResponse]] = None

    model_config = {
        "from_attributes": True
    }
