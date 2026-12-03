from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import router
from app.db.database import database
from app.models.response import BaseRespModel


@asynccontextmanager
async def lifespan(_: FastAPI):
    await database.initialize()
    yield


def create_app() -> FastAPI:
    application = FastAPI(title="TraceMind", version="0.1.0", lifespan=lifespan)
    application.include_router(router)
    application.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
        body = BaseRespModel(code=exc.status_code, message=str(exc.detail), data=None)
        return JSONResponse(status_code=exc.status_code, content=body.model_dump(mode="json"), headers=exc.headers)

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        body = BaseRespModel(code=422, message="请求参数校验失败", data=jsonable_encoder(exc.errors()))
        return JSONResponse(status_code=422, content=body.model_dump(mode="json"))

    @application.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    return application


app = create_app()
