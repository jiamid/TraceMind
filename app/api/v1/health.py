from fastapi import APIRouter

from app.db.dao.model_configs import get_model_config
from app.models.response import BaseRespModel

router = APIRouter(tags=["health"])


@router.get("/health", response_model=BaseRespModel[dict[str, str]])
async def health():
    model = await get_model_config()
    return BaseRespModel(data={
        "status": "ok",
        "model": model["model_name"] if model else "unconfigured",
    })
