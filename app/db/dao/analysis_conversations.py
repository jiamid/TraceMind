import json
from uuid import UUID, uuid4

from sqlalchemy import text

from app.db.database import database
from app.db.encoding import pg_jsonb, pg_text
from app.models.schemas import AnalyzeRequest


async def create_conversation(request: AnalyzeRequest) -> UUID:
    conversation_id = uuid4()
    async with database.connection() as connection:
        await connection.execute(
            text("INSERT INTO analysis_conversations (id, request) VALUES (:id, CAST(:request AS jsonb))"),
            {"id": conversation_id, "request": pg_jsonb(request.model_dump_json())},
        )
    return conversation_id


async def list_conversations() -> list[dict]:
    async with database.connection() as connection:
        result = await connection.execute(
            text("""
                SELECT id, title, request
                FROM analysis_conversations
                ORDER BY created_at DESC
            """)
        )
        conversations = []
        for row in result.mappings():
            request = row["request"]
            logs = request.get("logs") or []
            fallback_title = request.get("question") or (logs[0].get("line") if logs else "未命名会话")
            conversations.append({"id": str(row["id"]), "title": (row["title"] or fallback_title)[:100]})
        return conversations


async def get_conversation(conversation_id: UUID) -> dict | None:
    async with database.connection() as connection:
        result = await connection.execute(
            text("""
                SELECT request, events, model_history,
                       EXISTS (
                           SELECT 1 FROM historical_anomalies WHERE conversation_id = c.id
                       ) AS anomaly_reported
                FROM analysis_conversations c WHERE c.id = :id
            """),
            {"id": conversation_id},
        )
        row = result.mappings().first()
        return dict(row) if row else None


async def delete_conversation(conversation_id: UUID) -> bool:
    async with database.connection() as connection:
        result = await connection.execute(
            text("DELETE FROM analysis_conversations WHERE id = :id"),
            {"id": conversation_id},
        )
    return result.rowcount > 0


async def set_conversation_title(conversation_id: UUID, title: str) -> None:
    async with database.connection() as connection:
        await connection.execute(
            text("UPDATE analysis_conversations SET title = COALESCE(title, :title) WHERE id = :id"),
            {"id": conversation_id, "title": pg_text(title[:80])},
        )


async def append_event(conversation_id: UUID, event: dict, model_history: str | None = None) -> None:
    async with database.connection() as connection:
        await connection.execute(
            text("""
                UPDATE analysis_conversations
                SET events = events || CAST(:event AS jsonb),
                    model_history = COALESCE(CAST(:history AS jsonb), model_history)
                WHERE id = :id
            """),
            {
                "id": conversation_id,
                "event": pg_jsonb(json.dumps([event], ensure_ascii=False)),
                "history": pg_jsonb(model_history) if model_history is not None else None,
            },
        )
