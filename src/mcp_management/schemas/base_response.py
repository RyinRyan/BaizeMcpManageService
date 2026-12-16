#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright (c) Huawei Technologies Co., Ltd. 2025-2025. All rights reserved.
"""Shared BaseResponse envelope, status codes and the global exception handlers of the management API."""

from enum import IntEnum, unique
from typing import Generic, Optional, TypeVar

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from src.database.diagnostics import database_diagnostics
from src.utils.common_logger import logger

T = TypeVar("T")


@unique
class HttpStatusCode(IntEnum):
    SUCCESS = 200
    MULTIPLE_CHOICES = 300
    ACCESS_DENIED = 401
    NOT_WHITELIST = 403
    NOT_FOUND = 404
    VALIDATION_ERROR = 422
    LIMITED_REQUEST = 429
    SERVER_ERROR = 500
    OTHER_ERROR = 999


class BaseResponse(BaseModel, Generic[T]):
    code: int = HttpStatusCode.SUCCESS
    message: str = "success"
    data: Optional[T] = None


# Catch HTTPException (proactively raised by the business logic)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code, content=BaseResponse(code=exc.status_code, message=exc.detail).model_dump()
    )


# Catch request parameter errors (automatically raised by FastAPI)
async def request_validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """
    全局请求体验证错误处理器。
    将 Pydantic 的验证错误转换为更友好的业务异常。
    """

    message = "请求体验证失败"

    # 检查错误是否是由 'bytes' 类型引起的
    for error in exc.errors():
        # error['input'] 是导致验证失败的原始值
        if isinstance(error.get("input"), bytes):
            # 如果是 bytes 类型，认为这是文件格式错误
            message = "请求体应为 JSON 格式，但收到了二进制数据。"

    # 如果不是 bytes 引起的错误，返回一个更通用的验证错误信息
    return JSONResponse(
        status_code=HttpStatusCode.VALIDATION_ERROR,
        content=BaseResponse(
            code=HttpStatusCode.VALIDATION_ERROR, message=message, data=str(exc.errors())
        ).model_dump(),
    )


# Catch Pydantic validation errors (when manually creating a model fails)
async def pydantic_validation_error_handler(request: Request, exc: ValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=HttpStatusCode.VALIDATION_ERROR,
        content=BaseResponse(code=422, message="Pydantic validation errors", data=exc.errors()).model_dump(),
    )


# Catch database errors
async def sqlalchemy_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error(
        "Database operation failed: {} request_id={} method={} route={} {}",
        type(exc).__name__,
        request.scope.get("db_request_id", "-"),
        request.method,
        getattr(request.scope.get("route"), "path", "-"),
        database_diagnostics(exc),
    )
    return JSONResponse(
        status_code=HttpStatusCode.SERVER_ERROR,
        content=BaseResponse(code=500, message="Database operation failed").model_dump(),
    )


# Catch all unhandled exceptions (fallback)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=HttpStatusCode.SERVER_ERROR,
        content=BaseResponse(code=500, message="Internal server error").model_dump(),
    )
