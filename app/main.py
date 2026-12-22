from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import close_mongo_client, create_mongo_client, ping_database
from app.core.queue import close_arq_pool, create_arq_pool
from app.core.redis import close_redis_client, create_redis_client, ping_redis
from app.features.auth.repository import UserRepository
from app.features.auth.router import router as auth_router
from app.features.documents.repository import DocumentRepository
from app.features.documents.router import router as documents_router
from app.features.extraction.repository import ExtractionRepository
from app.features.extraction.router import router as extraction_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    client = create_mongo_client(settings)
    database = client[settings.db_name]
    await ping_database(database)
    await UserRepository(database).ensure_indexes()
    await DocumentRepository(database).ensure_indexes()
    await ExtractionRepository(database).ensure_indexes()

    redis_client = create_redis_client(settings) if settings.redis_url else None
    arq_pool = await create_arq_pool(settings.redis_url) if settings.redis_url else None

    app.state.mongo_client = client
    app.state.database = database
    app.state.redis = redis_client
    app.state.arq_pool = arq_pool
    try:
        yield
    finally:
        if arq_pool is not None:
            await close_arq_pool(arq_pool)
        if redis_client is not None:
            await close_redis_client(redis_client)
        await close_mongo_client(client)


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title="DocIntel API", version="0.1.0", lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    )
    application.include_router(auth_router)
    application.include_router(documents_router)
    application.include_router(extraction_router)

    @application.get("/api/v1/health", tags=["health"])
    async def health() -> JSONResponse:
        mongo_ok = True
        redis_ok = True
        try:
            await ping_database(application.state.database)
        except Exception:
            mongo_ok = False
        redis_client = getattr(application.state, "redis", None)
        if redis_client is not None:
            try:
                redis_ok = await ping_redis(redis_client)
            except Exception:
                redis_ok = False
        overall_ok = mongo_ok and redis_ok
        return JSONResponse(
            status_code=status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "ok" if overall_ok else "unhealthy",
                "database": settings.db_name if mongo_ok else "unreachable",
                "redis": "ok" if redis_ok else "unreachable",
            },
        )

    return application


app = create_app()
