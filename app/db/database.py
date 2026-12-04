from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.core.config import settings
from app.core.defaults import (
    DEFAULT_LOKI_BASE_URL,
    DEFAULT_LOKI_DATASOURCE_UID,
    DEFAULT_MODEL_BASE_URL,
    DEFAULT_MODEL_NAME,
)
from app.db.schema import ANALYSIS_CONVERSATIONS, HISTORICAL_ANOMALIES


class Database:
    def __init__(self, url: str):
        self.engine: AsyncEngine = create_async_engine(url, pool_pre_ping=True)

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[AsyncConnection]:
        async with self.engine.begin() as connection:
            yield connection

    async def initialize(self) -> None:
        async with self.connection() as connection:
            await connection.execute(text(ANALYSIS_CONVERSATIONS))
            await connection.execute(text(HISTORICAL_ANOMALIES))
            await connection.execute(text(
                "ALTER TABLE analysis_conversations ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()"
            ))
            await connection.execute(text(
                "ALTER TABLE analysis_conversations ADD COLUMN IF NOT EXISTS title TEXT"
            ))
            await connection.execute(text("""
                CREATE TABLE IF NOT EXISTS ssh_keys (
                    id BIGSERIAL PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    private_key TEXT NOT NULL,
                    passphrase TEXT,
                    created_at TIMESTAMPTZ NOT NULL
                )
            """))
            await connection.execute(text("""
                CREATE TABLE IF NOT EXISTS repositories (
                    id BIGSERIAL PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    git_url TEXT NOT NULL,
                    branch VARCHAR(255) NOT NULL DEFAULT 'main',
                    key_id BIGINT REFERENCES ssh_keys(id) ON DELETE SET NULL,
                    local_path TEXT,
                    created_at TIMESTAMPTZ NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL
                )
            """))
            await connection.execute(text("""
                CREATE TABLE IF NOT EXISTS model_configs (
                    id SMALLINT PRIMARY KEY CHECK (id = 1),
                    base_url TEXT NOT NULL,
                    api_key TEXT NOT NULL,
                    model_name VARCHAR(255) NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL
                )
            """))
            await connection.execute(text("""
                CREATE TABLE IF NOT EXISTS model_profiles (
                    id BIGSERIAL PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    base_url TEXT NOT NULL,
                    api_key TEXT NOT NULL,
                    model_name VARCHAR(255) NOT NULL,
                    is_default BOOLEAN NOT NULL DEFAULT false,
                    created_at TIMESTAMPTZ NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL
                )
            """))
            await connection.execute(text("""
                UPDATE model_profiles
                SET is_default = false
                WHERE is_default AND id <> (
                    SELECT id FROM model_profiles WHERE is_default ORDER BY id LIMIT 1
                )
            """))
            await connection.execute(text("""
                CREATE UNIQUE INDEX IF NOT EXISTS model_profiles_one_default
                ON model_profiles (is_default)
                WHERE is_default
            """))
            create_log_sources = await connection.scalar(text("SELECT to_regclass('log_sources') IS NULL"))
            await connection.execute(text("""
                CREATE TABLE IF NOT EXISTS log_sources (
                    id BIGSERIAL PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    endpoint TEXT NOT NULL,
                    datasource_uid VARCHAR(255) NOT NULL DEFAULT 'loki',
                    api_key TEXT,
                    tenant_id TEXT,
                    tenant_key TEXT,
                    created_at TIMESTAMPTZ NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL
                )
            """))
            await connection.execute(text("""
                CREATE TABLE IF NOT EXISTS loki_configs (
                    id SMALLINT PRIMARY KEY CHECK (id = 1),
                    base_url TEXT NOT NULL,
                    datasource_uid VARCHAR(255) NOT NULL DEFAULT 'loki',
                    api_key TEXT,
                    tenant_id TEXT,
                    tenant_key TEXT,
                    updated_at TIMESTAMPTZ NOT NULL
                )
            """))
            await connection.execute(text("ALTER TABLE loki_configs ADD COLUMN IF NOT EXISTS datasource_uid VARCHAR(255) NOT NULL DEFAULT 'loki'"))
            await connection.execute(text("ALTER TABLE loki_configs ADD COLUMN IF NOT EXISTS api_key TEXT"))
            now = datetime.now(UTC)
            await connection.execute(
                text("""
                    INSERT INTO model_configs(id, base_url, api_key, model_name, updated_at)
                    VALUES (1, :base_url, '', :model_name, :now)
                    ON CONFLICT (id) DO NOTHING
                """),
                {"base_url": DEFAULT_MODEL_BASE_URL, "model_name": DEFAULT_MODEL_NAME, "now": now},
            )
            await connection.execute(text("""
                INSERT INTO model_profiles(name, base_url, api_key, model_name, is_default, created_at, updated_at)
                SELECT '默认模型', base_url, api_key, model_name, true, updated_at, updated_at
                FROM model_configs
                WHERE id = 1 AND NOT EXISTS (SELECT 1 FROM model_profiles)
            """))
            await connection.execute(
                text("""
                    INSERT INTO loki_configs(id, base_url, datasource_uid, api_key, tenant_id, tenant_key, updated_at)
                    VALUES (1, :base_url, :datasource_uid, NULL, NULL, NULL, :now)
                    ON CONFLICT (id) DO NOTHING
                """),
                {"base_url": DEFAULT_LOKI_BASE_URL, "datasource_uid": DEFAULT_LOKI_DATASOURCE_UID, "now": now},
            )
            if create_log_sources:
                await connection.execute(
                    text("""
                        INSERT INTO log_sources(name, endpoint, datasource_uid, api_key, tenant_id, tenant_key, created_at, updated_at)
                        SELECT '默认 Grafana Loki', base_url, datasource_uid, api_key, tenant_id, tenant_key, :now, :now
                        FROM loki_configs
                        WHERE id = 1 AND NOT EXISTS (SELECT 1 FROM log_sources)
                    """),
                    {"now": now},
                )

    @staticmethod
    def now() -> datetime:
        return datetime.now(UTC)


# The application uses PostgreSQL in every environment. Docker Compose provides the local instance.
database = Database(settings.database_url)
