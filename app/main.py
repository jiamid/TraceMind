from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import router
from app.db.database import database


@asynccontextmanager
async def lifespan(_: FastAPI):
    await database.initialize()
    yield


def create_app() -> FastAPI:
    application = FastAPI(title="TraceMind", version="0.1.0", lifespan=lifespan)
    application.include_router(router)
    application.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

    @application.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    return application


app = create_app()
