from sqlalchemy import text

from app.core.security import decrypt, encrypt
from app.db.database import database


async def get_loki_config() -> dict | None:
    async with database.connection() as connection:
        result = await connection.execute(text("SELECT * FROM loki_configs WHERE id = 1"))
        row = result.mappings().first()
    if not row:
        return None
    item = dict(row)
    item["api_key"] = decrypt(item.get("api_key")) or ""
    item["tenant_id"] = decrypt(item.get("tenant_id"))
    item["tenant_key"] = decrypt(item.get("tenant_key"))
    return item


async def save_loki_config(payload: dict) -> dict:
    current = await get_loki_config() or {}
    api_key = payload.get("api_key") or current.get("api_key", "")
    tenant_key = payload.get("tenant_key") or current.get("tenant_key")
    async with database.connection() as connection:
        await connection.execute(
            text("""
                INSERT INTO loki_configs(id, base_url, datasource_uid, api_key, tenant_id, tenant_key, updated_at)
                VALUES (1, :base_url, :datasource_uid, :api_key, :tenant_id, :tenant_key, :updated_at)
                ON CONFLICT (id) DO UPDATE SET base_url = EXCLUDED.base_url,
                    datasource_uid = EXCLUDED.datasource_uid, api_key = EXCLUDED.api_key,
                    tenant_id = EXCLUDED.tenant_id, tenant_key = EXCLUDED.tenant_key,
                    updated_at = EXCLUDED.updated_at
            """),
            {
                "base_url": payload["base_url"],
                "datasource_uid": payload["datasource_uid"],
                "api_key": encrypt(api_key),
                "tenant_id": encrypt(payload.get("tenant_id")),
                "tenant_key": encrypt(tenant_key),
                "updated_at": database.now(),
            },
        )
    return await get_loki_config() or {}
