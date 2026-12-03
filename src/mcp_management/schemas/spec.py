#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2012-2020. All rights reserved.
"""Models of the OpenAPI specifications submitted for import and of the stored spec response."""

import uuid
from typing import List, Dict

from pydantic import BaseModel


class Info(BaseModel):
    title: str
    description: str
    version: str

    class Config:
        extra = "ignore"


class Server(BaseModel):
    url: str

    class Config:
        extra = "ignore"


class OpenApiSpecBase(BaseModel):
    openapi: str
    info: Info
    servers: List[Server]
    paths: Dict[str, Dict[str, Dict]]
    components: Dict[str, Dict[str, Dict]]

    class Config:
        extra = "ignore"


class SpecBase(BaseModel):
    spec: str
    base_url: str
    title: str


class SpecResponse(SpecBase):
    id: uuid.UUID

    model_config = {"from_attributes": True}
