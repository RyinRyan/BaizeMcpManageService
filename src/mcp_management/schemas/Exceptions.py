"""Management API exceptions that carry an error code beside the HTTP status."""
from fastapi import HTTPException, status


class BaseAPIException(HTTPException):
    """自定义 API 异常的基类"""
    def __init__(self, status_code: int, detail: str, error_code: str = "INTERNAL_ERROR"):
        super().__init__(status_code=status_code, detail={"error_code": error_code, "message": detail})
        self.error_code = error_code


class SpecFormatError(BaseAPIException):
    """当 OpenAPI 规格文件格式不正确时抛出"""
    def __init__(self, detail: str = "上传的 OpenAPI 规格文件格式不正确。请确保是有效的 JSON 或 YAML 格式。"):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=detail,
            error_code="SPEC_FORMAT_ERROR"
        )
