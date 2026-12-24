from sqlalchemy import text

from app.core.security import decrypt, encrypt
from app.db.database import database
from app.models.admin import GrafanaAccount, GrafanaCredentials


async def get_grafana_account() -> GrafanaAccount:
    async with database.connection() as connection:
        result = await connection.execute(
            text("SELECT base_url, username FROM grafana_account WHERE id = 1")
        )
        row = result.mappings().one_or_none()
    return GrafanaAccount(**row) if row else GrafanaAccount()


async def get_grafana_credentials() -> GrafanaCredentials | None:
    async with database.connection() as connection:
        result = await connection.execute(
            text("SELECT base_url, username, password FROM grafana_account WHERE id = 1")
        )
        row = result.one_or_none()
    if row is None:
        return None
    return GrafanaCredentials(
        base_url=row.base_url, username=row.username, password=decrypt(row.password)
    )


async def save_grafana_credentials(credentials: GrafanaCredentials) -> None:
    async with database.connection() as connection:
        await connection.execute(
            text("""
                INSERT INTO grafana_account (id, base_url, username, password)
                VALUES (1, :base_url, :username, :password)
                ON CONFLICT (id) DO UPDATE SET
                    base_url = EXCLUDED.base_url,
                    username = EXCLUDED.username, password = EXCLUDED.password
            """),
            {
                "base_url": credentials.base_url,
                "username": credentials.username,
                "password": encrypt(credentials.password.get_secret_value()),
            },
        )


async def delete_grafana_credentials() -> None:
    async with database.connection() as connection:
        await connection.execute(text("DELETE FROM grafana_account WHERE id = 1"))
