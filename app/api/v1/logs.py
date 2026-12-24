from fastapi import APIRouter, HTTPException

from app.db.dao.grafana import get_grafana_credentials
from app.models.response import BaseRespModel
from app.models.schemas import LogEntry, LokiQuery
from app.tools.grafana import query_grafana

router = APIRouter(prefix="/logs", tags=["logs"])


@router.post("/query", response_model=BaseRespModel[dict[str, list[LogEntry]]])
async def query_logs(request: LokiQuery):
    credentials = await get_grafana_credentials()
    if credentials is None:
        raise HTTPException(status_code=400, detail="请先在基础设置中添加 Grafana 账号。")
    return BaseRespModel(data={"logs": await query_grafana(credentials, request)})
