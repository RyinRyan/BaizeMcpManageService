"""Generic page model and an in-memory pagination helper."""
from math import ceil
from typing import Generic, List, TypeVar, Dict, Any

from pydantic import BaseModel, Field
from pydantic.generics import GenericModel

T = TypeVar('T')


class Page(GenericModel, Generic[T]):
    """通用分页模型"""
    items: List[T] = Field(..., description="当前页数据列表")
    total: int = Field(..., description="数据总条数")
    page: int = Field(..., description="当前页码，从1开始")
    size: int = Field(..., description="每页数据条数")
    pages: int = Field(..., description="总页数")



class PageParams(BaseModel):
    """分页请求参数"""
    page: int = Field(1, ge=1, description="页码，从1开始")
    size: int = Field(10, ge=1, le=100, description="每页条数")

    def to_dict(self) -> Dict[str, int]:
        return {"page": self.page, "size": self.size}


def paginate(data: List[T], page_params: PageParams) -> Page[T]:
    """
    内存分页实现
    :param data: 原始数据列表
    :param page_params: 分页参数
    :return: 分页结果
    """
    total = len(data)
    start = (page_params.page - 1) * page_params.size
    end = start + page_params.size
    paginated_data = data[start:end]

    return Page[T](
        items=paginated_data,
        total=total,
        page=page_params.page,
        size=page_params.size
    )
