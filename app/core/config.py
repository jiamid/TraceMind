from functools import lru_cache

from pydantic import PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="TRACEMIND_", extra="ignore")

    grafana_url: str = "https://grafana.goshdev.com"
    repository_root: str = ".tracemind/repositories"
    git_timeout_seconds: PositiveInt = 600
    database_url: str = "postgresql+asyncpg://tracemind:tracemind@localhost:5432/tracemind"
    max_code_context_chars: int = 2_000_000
    secret_key: str = "change-this-secret-key-in-production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
