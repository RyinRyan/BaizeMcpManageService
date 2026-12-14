#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
"""Request models for registering and removing Baize agent tools."""

from typing import Dict

from pydantic import BaseModel


class BaizeAgentAddToolRequest(BaseModel):
    path: str
    summary: str = ""
    operationId: str
    description: str = ""
    appId: str
    properties: Dict[str, Dict[str, object]]


class BaizeAgentRemoveToolRequest(BaseModel):
    appId: str
