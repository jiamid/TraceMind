from datetime import datetime

from pydantic import AnyHttpUrl, BaseModel, Field, SecretStr, field_validator

from app.core.config import settings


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


class GrafanaAccount(BaseModel):
    base_url: str = Field(default_factory=lambda: settings.grafana_url, validate_default=True)
    username: str | None = None

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        url = AnyHttpUrl(value.strip())
        if any(part is not None for part in (url.username, url.password, url.query, url.fragment)):
            raise ValueError("Grafana 地址不能包含凭据、查询参数或片段")
        return str(url).rstrip("/")


class GrafanaCredentials(GrafanaAccount):
    username: str = Field(min_length=1, max_length=255)
    password: SecretStr = Field(min_length=1)

    @field_validator("username")
    @classmethod
    def validate_username(cls, username: str) -> str:
        username = username.strip()
        if not username or ":" in username or "\0" in username:
            raise ValueError("Grafana 账号无效")
        return username
