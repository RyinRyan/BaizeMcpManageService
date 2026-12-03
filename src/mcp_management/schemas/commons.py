"""Common request filter model carrying the keyword and pagination fields."""
from pydantic import BaseModel, Field, PositiveInt

class Filter(BaseModel):
    filter: str = None
    # 页码
    page_num: PositiveInt = Field(..., description="页码", ge=1, title="页码")
    # 每页数量
    page_size: PositiveInt = Field(..., description="每页数量", ge=1, title="每页数量")


