#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
import uuid
from datetime import datetime
from typing import Optional, Dict, Any

from pydantic import BaseModel

DUPLICATE_TOOL_NAME_MESSAGE = "[duplicate name] MCP工具名称已存在，请更换名称后重试"


class ToolBase(BaseModel):
    id: Optional[uuid.UUID] = None
    name: str
    description: Optional[str] = None
    base_url: str
    path: str
    method: str
    author: str
    created_at: datetime
    updated_at: datetime
    input_schema: Dict[str, Any]
    output_schema: Dict[str, Any]
    pv: int = 0
    uv: int = 0


class ToolCreate(ToolBase):
    route: dict
    model_config = {
        "from_attributes": True
    }


class ToolResponse(ToolBase):
    author_display: str = ""
    model_config = {
        "from_attributes": True
    }

