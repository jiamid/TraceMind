from collections.abc import AsyncIterator

from app.core.defaults import DEFAULT_LOKI_BASE_URL, DEFAULT_LOKI_DATASOURCE_UID
from app.db.dao.log_sources import get_log_source
from app.tools.loki import LokiClient


async def get_loki_client(source_id: int | None = None) -> AsyncIterator[LokiClient]:
    source = await get_log_source(source_id) if source_id else None
    if not source:
        source = {
            "endpoint": DEFAULT_LOKI_BASE_URL,
            "datasource_uid": DEFAULT_LOKI_DATASOURCE_UID,
            "api_key": "",
            "tenant_id": None,
            "tenant_key": None,
        }
    yield LokiClient(
        endpoint=source["endpoint"],
        datasource_uid=source["datasource_uid"],
        api_key=source.get("api_key"),
        tenant_id=source.get("tenant_id"),
        tenant_key=source.get("tenant_key"),
    )
