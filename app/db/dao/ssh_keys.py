from sqlalchemy import text

from app.core.security import encrypt
from app.db.database import database


async def list_ssh_keys() -> list[dict]:
    async with database.connection() as connection:
        result = await connection.execute(text("SELECT id, name, created_at FROM ssh_keys ORDER BY id DESC"))
        return [dict(row) for row in result.mappings().all()]


async def create_ssh_key(payload: dict) -> dict:
    async with database.connection() as connection:
        result = await connection.execute(
            text("""
                INSERT INTO ssh_keys(name, private_key, passphrase, created_at)
                VALUES (:name, :private_key, :passphrase, :created_at)
                RETURNING id, name, created_at
            """),
            {
                "name": payload["name"],
                "private_key": encrypt(payload["private_key"]),
                "passphrase": encrypt(payload.get("passphrase")),
                "created_at": database.now(),
            },
        )
        return dict(result.mappings().one())


async def get_ssh_key(key_id: int | None) -> dict | None:
    if key_id is None:
        return None
    async with database.connection() as connection:
        result = await connection.execute(text("SELECT * FROM ssh_keys WHERE id = :id"), {"id": key_id})
        row = result.mappings().first()
        return dict(row) if row else None


async def delete_ssh_key(key_id: int) -> bool:
    async with database.connection() as connection:
        result = await connection.execute(
            text("DELETE FROM ssh_keys WHERE id = :id RETURNING id"), {"id": key_id}
        )
        return result.scalar_one_or_none() is not None
