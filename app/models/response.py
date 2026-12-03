from typing import Any

from pydantic import BaseModel, Field


class BaseRespModel[ResponseData](BaseModel):
    code: int = Field(default=0)
    message: str = Field(default="success")
    data: ResponseData | None = Field(default=None)


class ErrorData(BaseModel):
    detail: Any
