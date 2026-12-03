import logging

from fastapi import APIRouter, HTTPException, Response

from app.core.config import settings
from app.db.dao.log_sources import create_log_source, delete_log_source, list_log_sources
from app.db.dao.model_configs import (
    create_model_config,
    delete_model_config,
    get_model_config,
    list_model_configs,
    save_model_config,
    set_default_model_config,
)
from app.db.dao.repositories import (
    create_repository,
    delete_repository,
    get_repository,
    list_repositories,
)
from app.db.dao.ssh_keys import create_ssh_key, delete_ssh_key, get_ssh_key, list_ssh_keys
from app.models.admin import (
    LogSourceCreate,
    LogSourceResponse,
    ModelConfigCreate,
    ModelConfigResponse,
    ModelConfigUpdate,
    RepositoryCreate,
    RepositoryResponse,
    SSHKeyCreate,
    SSHKeyResponse,
)
from app.tools.git import GitRepositoryManager

router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger(__name__)


@router.get("/ssh-keys", response_model=list[SSHKeyResponse])
async def get_ssh_keys():
    return await list_ssh_keys()


@router.post("/ssh-keys", response_model=SSHKeyResponse)
async def add_ssh_key(request: SSHKeyCreate):
    return await create_ssh_key(request.model_dump())


@router.delete("/ssh-keys/{key_id}", status_code=204)
async def remove_ssh_key(key_id: int) -> Response:
    if not await delete_ssh_key(key_id):
        raise HTTPException(status_code=404, detail="SSH Key 不存在")
    return Response(status_code=204)


@router.get("/repositories", response_model=list[RepositoryResponse])
async def get_repositories():
    return await list_repositories()


@router.post("/repositories", response_model=RepositoryResponse)
async def add_repository(request: RepositoryCreate):
    if request.key_id and not any(item["id"] == request.key_id for item in await list_ssh_keys()):
        raise HTTPException(status_code=404, detail="SSH key not found")
    repository = await create_repository(request.model_dump())
    try:
        ssh_key = await get_ssh_key(repository.get("key_id"))
        await GitRepositoryManager(settings.repository_root).prepare(repository, ssh_key)
    except (RuntimeError, OSError, TimeoutError) as exc:
        logger.exception("Repository clone failed: id=%s name=%s", repository["id"], repository["name"])
        await delete_repository(repository["id"])
        raise HTTPException(status_code=502, detail=f"仓库克隆失败，未添加仓库：{exc}") from exc
    return repository


@router.delete("/repositories/{repository_id}", status_code=204)
async def remove_repository(repository_id: int) -> Response:
    repository = await get_repository(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="仓库不存在")
    try:
        GitRepositoryManager(settings.repository_root).remove(repository)
    except OSError as exc:
        raise HTTPException(status_code=502, detail=f"仓库目录删除失败：{exc}") from exc
    if not await delete_repository(repository_id):
        raise HTTPException(status_code=404, detail="仓库不存在")
    return Response(status_code=204)


@router.post("/repositories/{repository_id}/test")
async def test_repository(repository_id: int):
    repository = await get_repository(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="仓库不存在")
    try:
        ssh_key = await get_ssh_key(repository.get("key_id"))
        path = await GitRepositoryManager(settings.repository_root).prepare(repository, ssh_key)
    except (RuntimeError, OSError, TimeoutError) as exc:
        logger.exception("Repository sync failed: id=%s name=%s", repository["id"], repository["name"])
        raise HTTPException(status_code=502, detail=f"仓库同步失败：{exc}") from exc
    return {"message": "仓库同步成功", "path": str(path)}


@router.get("/model", response_model=ModelConfigResponse)
async def get_model():
    config = await get_model_config()
    if not config:
        raise HTTPException(status_code=404, detail="未配置模型")
    return ModelConfigResponse(**config, has_api_key=bool(config["api_key"]))


@router.put("/model", response_model=ModelConfigResponse)
async def update_model(request: ModelConfigUpdate):
    config = await save_model_config(request.model_dump())
    return ModelConfigResponse(**config, has_api_key=bool(config["api_key"]))


@router.get("/models", response_model=list[ModelConfigResponse])
async def get_models():
    return [ModelConfigResponse(**item, has_api_key=bool(item["api_key"])) for item in await list_model_configs()]


@router.post("/models", response_model=ModelConfigResponse)
async def add_model(request: ModelConfigCreate):
    item = await create_model_config(request.model_dump())
    return ModelConfigResponse(**item, has_api_key=bool(item["api_key"]))


@router.delete("/models/{model_id}", status_code=204)
async def remove_model(model_id: int) -> Response:
    if not await delete_model_config(model_id):
        raise HTTPException(status_code=404, detail="模型不存在")
    return Response(status_code=204)


@router.post("/models/{model_id}/default", response_model=ModelConfigResponse)
async def make_model_default(model_id: int):
    item = await set_default_model_config(model_id)
    if not item:
        raise HTTPException(status_code=404, detail="模型不存在")
    return ModelConfigResponse(**item, has_api_key=bool(item["api_key"]))


@router.get("/log-sources", response_model=list[LogSourceResponse])
async def get_log_sources():
    sources = await list_log_sources()
    return [
        LogSourceResponse(**source, has_api_key=bool(source.get("api_key")), has_tenant_key=bool(source.get("tenant_key")))
        for source in sources
    ]


@router.post("/log-sources", response_model=LogSourceResponse)
async def add_log_source(request: LogSourceCreate):
    source = await create_log_source(request.model_dump())
    return LogSourceResponse(**source, has_api_key=bool(request.api_key), has_tenant_key=bool(request.tenant_key))


@router.delete("/log-sources/{source_id}", status_code=204)
async def remove_log_source(source_id: int) -> Response:
    if not await delete_log_source(source_id):
        raise HTTPException(status_code=404, detail="日志来源不存在")
    return Response(status_code=204)
