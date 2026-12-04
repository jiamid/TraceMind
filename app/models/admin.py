from datetime import datetime

from pydantic import BaseModel, Field


class SSHKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    private_key: str = Field(min_length=1)
    passphrase: str | None = None


class SSHKeyItem(BaseModel):
    id: int
    name: str
    created_at: datetime


class RepositoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    git_url: str = Field(min_length=1)
    branch: str = "main"
    key_id: int | None = None
    local_path: str | None = None


class RepositoryItem(RepositoryCreate):
    id: int
    created_at: datetime
    updated_at: datetime


class ModelConfigUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model_name: str = "gpt-4o-mini"
    is_default: bool | None = None


class ModelConfigItem(BaseModel):
    id: int
    name: str
    base_url: str
    model_name: str
    has_api_key: bool
    is_default: bool


class ModelConfigCreate(ModelConfigUpdate):
    is_default: bool = False


class LogSourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    endpoint: str = "https://grafana.goshdev.com/api/ds/query"
    datasource_uid: str = "loki"
    api_key: str = ""
    tenant_id: str | None = None
    tenant_key: str | None = None


class LogSourceItem(BaseModel):
    id: int
    name: str
    endpoint: str
    datasource_uid: str
    tenant_id: str | None
    created_at: datetime
    updated_at: datetime
    has_api_key: bool = False
    has_tenant_key: bool = False
