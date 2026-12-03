from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.models.schemas import LogEntry, LokiQuery


class LokiClient:
    def __init__(
        self,
        endpoint: str,
        datasource_uid: str,
        api_key: str | None = None,
        tenant_id: str | None = None,
        tenant_key: str | None = None,
    ):
        self.endpoint = endpoint
        self.datasource_uid = datasource_uid
        self.api_key = api_key
        self.tenant_id = tenant_id
        self.tenant_key = tenant_key

    async def query_range(self, request: LokiQuery) -> list[LogEntry]:
        end = datetime.now(UTC)
        start = end - timedelta(minutes=request.since_minutes)
        headers: dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.tenant_id:
            headers["X-Scope-OrgID"] = self.tenant_id
        if self.tenant_key:
            headers["X-Scope-OrgID-Key"] = self.tenant_key
        payload = {
            "queries": [
                {
                    "refId": "A",
                    "datasource": {"uid": self.datasource_uid, "type": "loki"},
                    "expr": request.query,
                    "queryType": "range",
                    "format": "logs",
                    "maxLines": request.limit,
                    "intervalMs": 1000,
                    "interval": "1s",
                }
            ],
            "from": str(int(start.timestamp() * 1000)),
            "to": str(int(end.timestamp() * 1000)),
        }
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(self.endpoint, json=payload, headers=headers)
            response.raise_for_status()
            return self._parse_grafana_response(response.json(), request.limit)

    @staticmethod
    def _parse_grafana_response(payload: dict[str, Any], limit: int) -> list[LogEntry]:
        result = payload.get("results", {}).get("A", {})
        entries: list[LogEntry] = []
        for frame in result.get("frames", []):
            schema_fields = frame.get("schema", {}).get("fields", [])
            values = frame.get("data", {}).get("values", [])
            if not values:
                continue
            field_names = [field.get("name", "").lower() for field in schema_fields]
            time_index = LokiClient._field_index(field_names, {"time", "timestamp", "ts"}, 0)
            line_index = LokiClient._field_index(field_names, {"line", "message", "body", "log"}, 1)
            label_index = LokiClient._field_index(field_names, {"labels", "label"}, None)
            for index, line in enumerate(values[line_index] if line_index < len(values) else []):
                timestamp = LokiClient._parse_timestamp(values[time_index][index] if time_index < len(values) and index < len(values[time_index]) else None)
                labels = values[label_index][index] if label_index is not None and index < len(values[label_index]) else {}
                entries.append(LogEntry(timestamp=timestamp, line=str(line), labels=labels or {}, source="grafana"))
        return entries[:limit]

    @staticmethod
    def _field_index(names: list[str], candidates: set[str], fallback: int | None) -> int | None:
        for index, name in enumerate(names):
            if name in candidates:
                return index
        return fallback

    @staticmethod
    def _parse_timestamp(value: Any) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, (int, float)):
            seconds = value / 1000 if value > 10_000_000_000 else value
            return datetime.fromtimestamp(seconds, tz=UTC)
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None
