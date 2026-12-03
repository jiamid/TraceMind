from fastapi import APIRouter

from app.core.defaults import DEFAULT_LOKI_BASE_URL
from app.db.dao.log_sources import list_log_sources
from app.db.dao.model_configs import get_model_config

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    model = await get_model_config()
    sources = await list_log_sources()
    return {
        "status": "ok",
        "model": model["model_name"] if model else "unconfigured",
        "loki_url": sources[0]["endpoint"] if sources else DEFAULT_LOKI_BASE_URL,
    }
