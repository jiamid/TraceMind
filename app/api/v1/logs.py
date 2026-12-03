from fastapi import APIRouter, HTTPException

from app.core.defaults import DEFAULT_LOKI_BASE_URL, DEFAULT_LOKI_DATASOURCE_UID
from app.db.dao.log_sources import get_log_source
from app.models.response import BaseRespModel
from app.models.schemas import LokiQuery
from app.tools.loki import LokiClient

router = APIRouter(prefix="/logs", tags=["logs"])


@router.post("/query", response_model=BaseRespModel[dict[str, list]])
async def query_logs(request: LokiQuery):
    try:
        if request.source_id is None:
            source = {"endpoint": DEFAULT_LOKI_BASE_URL, "datasource_uid": DEFAULT_LOKI_DATASOURCE_UID, "api_key": "", "tenant_id": None, "tenant_key": None}
        else:
            source = await get_log_source(request.source_id)
            if source is None:
                raise HTTPException(status_code=404, detail="日志来源不存在")
        client = LokiClient(source["endpoint"], source["datasource_uid"], source.get("api_key"), source.get("tenant_id"), source.get("tenant_key"))
        return BaseRespModel(data={"logs": await client.query_range(request)})
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Loki request failed: {exc}") from exc
