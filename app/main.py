from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.chat import router as chat_router
from app.api.routes.workflows import router as workflows_router
from app.memory.db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    fastapi_app = FastAPI(title="Personal AI OS - Core Agent", lifespan=lifespan)

    @fastapi_app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    fastapi_app.include_router(chat_router)
    fastapi_app.include_router(workflows_router)
    return fastapi_app


app = create_app()
