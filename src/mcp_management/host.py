"""Install the management routers, the operation log, the global exception handlers and pagination on the host app."""

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi_pagination import add_pagination
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.utils.operation_log import OperationLog

from . import probes
from .routers import api_marketplace, baize_agent, mcp_marketplace
from .schemas import base_response as responses


def install_management(app) -> None:
    app.include_router(probes.router)
    app.include_router(api_marketplace.router, prefix="/api_mkt")
    app.include_router(baize_agent.router, prefix="/bz_router")
    app.include_router(mcp_marketplace.router, prefix="/mcp_mkt")
    app.add_middleware(OperationLog)
    for kind, handler in [
        (HTTPException, responses.http_exception_handler),
        (RequestValidationError, responses.request_validation_error_handler),
        (ValidationError, responses.pydantic_validation_error_handler),
        (SQLAlchemyError, responses.sqlalchemy_error_handler),
        (Exception, responses.global_exception_handler),
    ]:
        app.add_exception_handler(kind, handler)
    add_pagination(app)
