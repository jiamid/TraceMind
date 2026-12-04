import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text

from app.db.database import database


async def create_anomaly(
    title: str,
    description: str,
    logs: list[dict],
    repository_ids: list[int],
    repositories: list[str],
    conversation_id: UUID | None = None,
) -> dict:
    anomaly_id = uuid4()
    async with database.connection() as connection:
        await connection.execute(
            text("""
                INSERT INTO historical_anomalies
                    (id, conversation_id, title, description, logs, repository_ids, repositories)
                VALUES (:id, :conversation_id, :title, :description,
                    CAST(:logs AS jsonb), CAST(:repository_ids AS jsonb), CAST(:repositories AS jsonb))
            """),
            {
                "id": anomaly_id,
                "conversation_id": conversation_id,
                "title": title,
                "description": description,
                "logs": json.dumps(logs, ensure_ascii=False),
                "repository_ids": json.dumps(repository_ids),
                "repositories": json.dumps(repositories, ensure_ascii=False),
            },
        )
    return {"id": str(anomaly_id), "status": "unfixed"}


async def list_anomalies() -> list[dict]:
    async with database.connection() as connection:
        result = await connection.execute(text("""
            SELECT id, title, description, logs, repository_ids, repositories, status,
                   last_checked_at, check_summary, created_at, updated_at
            FROM historical_anomalies
            ORDER BY CASE status WHEN 'unfixed' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END,
                     updated_at DESC
        """))
        return [dict(row) for row in result.mappings()]


async def get_anomaly(anomaly_id: UUID) -> dict | None:
    async with database.connection() as connection:
        result = await connection.execute(
            text("SELECT * FROM historical_anomalies WHERE id = :id"), {"id": anomaly_id}
        )
        row = result.mappings().first()
        return dict(row) if row else None


async def update_anomaly_check(anomaly_id: UUID, status: str, summary: str) -> bool:
    async with database.connection() as connection:
        result = await connection.execute(
            text("""
                UPDATE historical_anomalies
                SET status = :status, check_summary = :summary,
                    last_checked_at = :checked_at, updated_at = :checked_at
                WHERE id = :id
            """),
            {"id": anomaly_id, "status": status, "summary": summary, "checked_at": datetime.now(UTC)},
        )
    return result.rowcount > 0


async def ignore_anomaly(anomaly_id: UUID) -> bool:
    async with database.connection() as connection:
        result = await connection.execute(
            text("""
                UPDATE historical_anomalies
                SET status = 'ignored', updated_at = :updated_at
                WHERE id = :id
            """),
            {"id": anomaly_id, "updated_at": datetime.now(UTC)},
        )
    return result.rowcount > 0
