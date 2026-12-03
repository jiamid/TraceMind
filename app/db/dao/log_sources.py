from sqlalchemy import text

from app.core.security import decrypt, encrypt
from app.db.database import database


async def list_log_sources() -> list[dict]:
    async with database.connection() as connection:
        result = await connection.execute(text("SELECT id, name, endpoint, datasource_uid, tenant_id, created_at, updated_at FROM log_sources ORDER BY id DESC"))
        return [dict(row) for row in result.mappings().all()]


async def get_log_source(source_id: int) -> dict | None:
    async with database.connection() as connection:
        result = await connection.execute(text("SELECT * FROM log_sources WHERE id = :id"), {"id": source_id})
        row = result.mappings().first()
    if not row:
        return None
    item = dict(row)
    item["api_key"] = decrypt(item.get("api_key")) or ""
    item["tenant_id"] = decrypt(item.get("tenant_id"))
    item["tenant_key"] = decrypt(item.get("tenant_key"))
    return item


async def create_log_source(payload: dict) -> dict:
    async with database.connection() as connection:
        result = await connection.execute(
            text("""
                INSERT INTO log_sources(name, endpoint, datasource_uid, api_key, tenant_id, tenant_key, created_at, updated_at)
                VALUES (:name, :endpoint, :datasource_uid, :api_key, :tenant_id, :tenant_key, :created_at, :updated_at)
                RETURNING id, name, endpoint, datasource_uid, tenant_id, created_at, updated_at
            """),
            {
                "name": payload["name"],
                "endpoint": payload["endpoint"],
                "datasource_uid": payload["datasource_uid"],
                "api_key": encrypt(payload.get("api_key")),
                "tenant_id": encrypt(payload.get("tenant_id")),
                "tenant_key": encrypt(payload.get("tenant_key")),
                "created_at": database.now(),
                "updated_at": database.now(),
            },
        )
        return dict(result.mappings().one())


async def delete_log_source(source_id: int) -> bool:
    async with database.connection() as connection:
        result = await connection.execute(
            text("DELETE FROM log_sources WHERE id = :id RETURNING id"), {"id": source_id}
        )
        return result.scalar_one_or_none() is not None
