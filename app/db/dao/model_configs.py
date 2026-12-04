from sqlalchemy import text

from app.core.security import decrypt, encrypt
from app.db.database import database


def _decode(row) -> dict:
    item = dict(row)
    item["api_key"] = decrypt(item.get("api_key")) or ""
    return item


async def list_model_configs() -> list[dict]:
    async with database.connection() as connection:
        result = await connection.execute(text("""
            SELECT id, name, base_url, model_name, api_key, is_default, created_at, updated_at
            FROM model_profiles
            ORDER BY is_default DESC, id DESC
        """))
        return [_decode(row) for row in result.mappings().all()]


async def get_model_config(model_id: int | None = None) -> dict | None:
    query = """
        SELECT id, name, base_url, model_name, api_key, is_default, created_at, updated_at
        FROM model_profiles
    """
    params = {}
    if model_id is not None:
        query += " WHERE id = :id"
        params["id"] = model_id
    else:
        query += " ORDER BY is_default DESC, id DESC LIMIT 1"
    async with database.connection() as connection:
        result = await connection.execute(text(query), params)
        row = result.mappings().first()
    return _decode(row) if row else None


async def create_model_config(payload: dict) -> dict:
    async with database.connection() as connection:
        has_models = await connection.scalar(text("SELECT EXISTS (SELECT 1 FROM model_profiles)"))
        is_default = not has_models or payload.get("is_default", False)
        if is_default:
            await connection.execute(text("UPDATE model_profiles SET is_default = false"))
        result = await connection.execute(
            text("""
                INSERT INTO model_profiles(name, base_url, api_key, model_name, is_default, created_at, updated_at)
                VALUES (:name, :base_url, :api_key, :model_name, :is_default, :now, :now)
                RETURNING id, name, base_url, model_name, api_key, is_default, created_at, updated_at
            """),
            {
                "name": payload["name"],
                "base_url": payload["base_url"],
                "api_key": encrypt(payload.get("api_key")),
                "model_name": payload["model_name"],
                "is_default": is_default,
                "now": database.now(),
            },
        )
        item = _decode(result.mappings().one())
    return item


async def update_model_config(model_id: int, payload: dict) -> dict | None:
    current = await get_model_config(model_id)
    if not current:
        return None
    api_key = payload.get("api_key") or current["api_key"]
    async with database.connection() as connection:
        await connection.execute(
            text("""
                UPDATE model_profiles
                SET name = :name, base_url = :base_url, api_key = :api_key,
                    model_name = :model_name, updated_at = :now
                WHERE id = :id
                RETURNING id, name, base_url, model_name, api_key, is_default, created_at, updated_at
            """),
            {
                "id": model_id,
                "name": payload["name"],
                "base_url": payload["base_url"],
                "api_key": encrypt(api_key),
                "model_name": payload["model_name"],
                "now": database.now(),
            },
        )
        if payload.get("is_default"):
            await connection.execute(
                text("UPDATE model_profiles SET is_default = false WHERE id <> :id"), {"id": model_id}
            )
            await connection.execute(
                text("UPDATE model_profiles SET is_default = true WHERE id = :id"), {"id": model_id}
            )
    return await get_model_config(model_id)


async def delete_model_config(model_id: int) -> bool:
    async with database.connection() as connection:
        result = await connection.execute(
            text("DELETE FROM model_profiles WHERE id = :id RETURNING id"), {"id": model_id}
        )
        deleted = result.scalar_one_or_none()
        if deleted is None:
            return False
        remaining = await connection.execute(text("""
            SELECT id FROM model_profiles ORDER BY is_default DESC, id DESC LIMIT 1
        """))
        replacement = remaining.scalar_one_or_none()
        if replacement is not None:
            await connection.execute(
                text("UPDATE model_profiles SET is_default = true WHERE id = :id"), {"id": replacement}
            )
    return True


async def set_default_model_config(model_id: int) -> dict | None:
    async with database.connection() as connection:
        exists = await connection.scalar(
            text("SELECT EXISTS (SELECT 1 FROM model_profiles WHERE id = :id)"), {"id": model_id}
        )
        if not exists:
            return None
        await connection.execute(text("UPDATE model_profiles SET is_default = false"))
        await connection.execute(
            text("UPDATE model_profiles SET is_default = true, updated_at = :now WHERE id = :id"),
            {"id": model_id, "now": database.now()},
        )
    return await get_model_config(model_id)


async def save_model_config(payload: dict) -> dict:
    current = await get_model_config()
    if current:
        return await update_model_config(current["id"], {
            "name": current["name"],
            "base_url": payload["base_url"],
            "api_key": payload["api_key"],
            "model_name": payload["model_name"],
            "is_default": current["is_default"],
        })
    return await create_model_config({"name": payload["model_name"], **payload, "is_default": True})
