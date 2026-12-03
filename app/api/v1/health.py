from fastapi import APIRouter

from app.core.defaults import DEFAULT_LOKI_BASE_URL
from app.db.dao.log_sources import list_log_sources
from app.db.dao.model_configs import get_model_config
from app.models.response import BaseRespModel

router = APIRouter(tags=["health"])


@router.get("/health", response_model=BaseRespModel[dict[str, str]])
async def health():
    model = await get_model_config()
    sources = await list_log_sources()
    return BaseRespModel(data={
        "status": "ok",
        "model": model["model_name"] if model else "unconfigured",
        "loki_url": sources[0]["endpoint"] if sources else DEFAULT_LOKI_BASE_URL,
    })
