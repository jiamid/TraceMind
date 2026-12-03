from fastapi import APIRouter

from app.api.v1 import admin, analysis, health, logs

router = APIRouter(prefix="/v1")
router.include_router(health.router)
router.include_router(logs.router)
router.include_router(analysis.router)
router.include_router(admin.router)
