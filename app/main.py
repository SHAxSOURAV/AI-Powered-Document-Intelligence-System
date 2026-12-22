from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import close_mongo_client, create_mongo_client, ping_database
from app.features.auth.repository import UserRepository
from app.features.auth.router import router as auth_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    client = create_mongo_client(settings)
    database = client[settings.db_name]
    await ping_database(database)
    await UserRepository(database).ensure_indexes()
    app.state.mongo_client = client
    app.state.database = database
    try:
        yield
    finally:
        await close_mongo_client(client)


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title="DocIntel API", version="0.1.0", lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(auth_router)

    @application.get("/api/v1/health", tags=["health"])
    async def health() -> JSONResponse:
        try:
            await ping_database(application.state.database)
        except Exception:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "unhealthy", "database": "unreachable"},
            )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ok", "database": settings.db_name},
        )

    return application


app = create_app()
