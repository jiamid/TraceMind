from sqlalchemy import text

from app.db.database import database


async def list_repositories() -> list[dict]:
    async with database.connection() as connection:
        result = await connection.execute(text("SELECT id, name, git_url, branch, key_id, local_path, created_at, updated_at FROM repositories ORDER BY id DESC"))
        return [dict(row) for row in result.mappings().all()]


async def create_repository(payload: dict) -> dict:
    async with database.connection() as connection:
        result = await connection.execute(
            text("""
                INSERT INTO repositories(name, git_url, branch, key_id, local_path, created_at, updated_at)
                VALUES (:name, :git_url, :branch, :key_id, :local_path, :created_at, :updated_at)
                RETURNING id, name, git_url, branch, key_id, local_path, created_at, updated_at
            """),
            {**payload, "created_at": database.now(), "updated_at": database.now()},
        )
        return dict(result.mappings().one())


async def get_repository(repository_id: int) -> dict | None:
    async with database.connection() as connection:
        result = await connection.execute(text("SELECT * FROM repositories WHERE id = :id"), {"id": repository_id})
        row = result.mappings().first()
        return dict(row) if row else None


async def update_repository(repository_id: int, payload: dict) -> dict | None:
    async with database.connection() as connection:
        result = await connection.execute(
            text("""
                UPDATE repositories
                SET name = :name, git_url = :git_url, branch = :branch,
                    key_id = :key_id, updated_at = :updated_at
                WHERE id = :id
                RETURNING id, name, git_url, branch, key_id, local_path, created_at, updated_at
            """),
            {**payload, "id": repository_id, "updated_at": database.now()},
        )
        row = result.mappings().first()
        return dict(row) if row else None


async def delete_repository(repository_id: int) -> bool:
    async with database.connection() as connection:
        result = await connection.execute(
            text("DELETE FROM repositories WHERE id = :id RETURNING id"), {"id": repository_id}
        )
        return result.scalar_one_or_none() is not None
