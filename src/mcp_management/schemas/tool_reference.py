#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
"""Request and response models for tool-to-server bindings."""
from typing import Optional
from uuid import UUID

from pydantic import BaseModel


class ToolReferenceBase(BaseModel):
    tool_id: UUID
    server_id: UUID


class ToolReferenceCreate(ToolReferenceBase):
    id: Optional[UUID] = None

    model_config = {
        "from_attributes": True
    }


class ToolReferenceResponse(ToolReferenceBase):
    id: UUID

    model_config = {
        "from_attributes": True
    }

