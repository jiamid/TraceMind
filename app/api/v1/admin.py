import logging

from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.db.dao.grafana import (
    delete_grafana_credentials,
    get_grafana_account,
    save_grafana_credentials,
)
from app.db.dao.model_configs import (
    create_model_config,
    delete_model_config,
    get_model_config,
    list_model_configs,
    save_model_config,
    set_default_model_config,
    update_model_config,
)
from app.db.dao.repositories import (
    create_repository,
    delete_repository,
    get_repository,
    list_repositories,
    update_repository,
)
from app.db.dao.ssh_keys import create_ssh_key, delete_ssh_key, get_ssh_key, list_ssh_keys
from app.models.admin import (
    GrafanaAccount,
    GrafanaCredentials,
    ModelConfigCreate,
    ModelConfigItem,
    ModelConfigUpdate,
    RepositoryCreate,
    RepositoryItem,
    SSHKeyCreate,
    SSHKeyItem,
)
from app.models.response import BaseRespModel
from app.tools.git import GitRepositoryManager
from app.tools.grafana import query_grafana

router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger(__name__)


@router.get("/ssh-keys", response_model=BaseRespModel[list[SSHKeyItem]])
async def get_ssh_keys():
    return BaseRespModel(data=await list_ssh_keys())


@router.post("/ssh-keys", response_model=BaseRespModel[SSHKeyItem])
async def add_ssh_key(request: SSHKeyCreate):
    return BaseRespModel(data=await create_ssh_key(request.model_dump()))


@router.delete("/ssh-keys/{key_id}")
async def remove_ssh_key(key_id: int):
    if not await delete_ssh_key(key_id):
        raise HTTPException(status_code=404, detail="SSH Key 不存在")
    return BaseRespModel(data={"deleted": True})


@router.get("/repositories", response_model=BaseRespModel[list[RepositoryItem]])
async def get_repositories():
    return BaseRespModel(data=await list_repositories())


@router.post("/repositories", response_model=BaseRespModel[RepositoryItem])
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
    return BaseRespModel(data=repository)


@router.delete("/repositories/{repository_id}")
async def remove_repository(repository_id: int):
    repository = await get_repository(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="仓库不存在")
    try:
        GitRepositoryManager(settings.repository_root).remove(repository)
    except OSError as exc:
        raise HTTPException(status_code=502, detail=f"仓库目录删除失败：{exc}") from exc
    if not await delete_repository(repository_id):
        raise HTTPException(status_code=404, detail="仓库不存在")
    return BaseRespModel(data={"deleted": True})


@router.put("/repositories/{repository_id}", response_model=BaseRespModel[RepositoryItem])
async def edit_repository(repository_id: int, request: RepositoryCreate):
    repository = await get_repository(repository_id)
    if not repository:
        raise HTTPException(status_code=404, detail="仓库不存在")
    if request.key_id and not any(item["id"] == request.key_id for item in await list_ssh_keys()):
        raise HTTPException(status_code=404, detail="SSH key 不存在")
    updated = {**repository, **request.model_dump()}
    try:
        ssh_key = await get_ssh_key(updated.get("key_id"))
        await GitRepositoryManager(settings.repository_root).prepare(updated, ssh_key)
    except (RuntimeError, OSError, TimeoutError) as exc:
        logger.exception("Repository update failed: id=%s name=%s", repository["id"], repository["name"])
        raise HTTPException(status_code=502, detail=f"仓库同步失败，未保存修改：{exc}") from exc
    updated = await update_repository(repository_id, request.model_dump())
    return BaseRespModel(data=updated)


@router.post("/repositories/{repository_id}/test", response_model=BaseRespModel[dict[str, str]])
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
    return BaseRespModel(message="仓库同步成功", data={"path": str(path)})


@router.get("/model", response_model=BaseRespModel[ModelConfigItem])
async def get_model():
    config = await get_model_config()
    if not config:
        raise HTTPException(status_code=404, detail="未配置模型")
    return BaseRespModel(data=ModelConfigItem(**config, has_api_key=bool(config["api_key"])))


@router.put("/model", response_model=BaseRespModel[ModelConfigItem])
async def update_model(request: ModelConfigUpdate):
    config = await save_model_config(request.model_dump())
    return BaseRespModel(data=ModelConfigItem(**config, has_api_key=bool(config["api_key"])))


@router.get("/models", response_model=BaseRespModel[list[ModelConfigItem]])
async def get_models():
    return BaseRespModel(data=[ModelConfigItem(**item, has_api_key=bool(item["api_key"])) for item in await list_model_configs()])


@router.post("/models", response_model=BaseRespModel[ModelConfigItem])
async def add_model(request: ModelConfigCreate):
    item = await create_model_config(request.model_dump())
    return BaseRespModel(data=ModelConfigItem(**item, has_api_key=bool(item["api_key"])))


@router.put("/models/{model_id}", response_model=BaseRespModel[ModelConfigItem])
async def edit_model(model_id: int, request: ModelConfigUpdate):
    item = await update_model_config(model_id, request.model_dump())
    if not item:
        raise HTTPException(status_code=404, detail="模型不存在")
    return BaseRespModel(data=ModelConfigItem(**item, has_api_key=bool(item["api_key"])))


@router.delete("/models/{model_id}")
async def remove_model(model_id: int):
    if not await delete_model_config(model_id):
        raise HTTPException(status_code=404, detail="模型不存在")
    return BaseRespModel(data={"deleted": True})


@router.post("/models/{model_id}/default", response_model=BaseRespModel[ModelConfigItem])
async def make_model_default(model_id: int):
    item = await set_default_model_config(model_id)
    if not item:
        raise HTTPException(status_code=404, detail="模型不存在")
    return BaseRespModel(data=ModelConfigItem(**item, has_api_key=bool(item["api_key"])))


@router.get("/grafana", response_model=BaseRespModel[GrafanaAccount])
async def get_grafana():
    return BaseRespModel(data=await get_grafana_account())


@router.put("/grafana", response_model=BaseRespModel[GrafanaAccount])
async def update_grafana(request: GrafanaCredentials):
    await query_grafana(request)
    await save_grafana_credentials(request)
    return BaseRespModel(data=GrafanaAccount(base_url=request.base_url, username=request.username))


@router.delete("/grafana", response_model=BaseRespModel[GrafanaAccount])
async def remove_grafana():
    await delete_grafana_credentials()
    return BaseRespModel(data=GrafanaAccount())
