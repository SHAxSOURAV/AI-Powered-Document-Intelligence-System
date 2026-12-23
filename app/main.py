import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import close_mongo_client, create_mongo_client, ping_database
from app.core.errors import register_exception_handlers
from app.core.middleware import RequestIDMiddleware
from app.core.queue import close_arq_pool, create_arq_pool
from app.core.redis import close_redis_client, create_redis_client, ping_redis
from app.features.auth.repository import UserRepository
from app.features.auth.router import router as auth_router
from app.features.documents.repository import DocumentRepository
from app.features.documents.router import router as documents_router
from app.features.extraction.repository import ExtractionRepository
from app.features.extraction.router import router as extraction_router
from app.features.history.router import router as history_router
from app.features.jobs.router import router as jobs_router
from app.features.processing.progress import read_worker_heartbeat
from app.features.search.embedder import FastEmbedProvider
from app.features.search.repository import SearchRepository
from app.features.search.router import router as search_router
from app.features.validation.repository import ValidationRepository
from app.features.validation.router import router as validation_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    client = create_mongo_client(settings)
    database = client[settings.db_name]
    await ping_database(database)
    await UserRepository(database).ensure_indexes()
    await DocumentRepository(database).ensure_indexes()
    await ExtractionRepository(database).ensure_indexes()
    await ValidationRepository(database).ensure_indexes()
    await SearchRepository(database).ensure_indexes()

    redis_client = create_redis_client(settings) if settings.redis_url else None
    arq_pool = await create_arq_pool(settings.redis_url) if settings.redis_url else None

    embedder = FastEmbedProvider(
        model_name=settings.embedding_model,
        cache_dir=settings.fastembed_cache_path or None,
    )
    app.state.mongo_client = client
    app.state.database = database
    app.state.redis = redis_client
    app.state.arq_pool = arq_pool
    app.state.embedder = embedder
    warmup_task = asyncio.create_task(embedder.embed_query("warmup"))
    try:
        yield
    finally:
        if not warmup_task.done():
            warmup_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await warmup_task
        if arq_pool is not None:
            await close_arq_pool(arq_pool)
        if redis_client is not None:
            await close_redis_client(redis_client)
        await close_mongo_client(client)


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title="DocIntel API", version="0.1.0", lifespan=lifespan)
    register_exception_handlers(application)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-API-Key",
            "Idempotency-Key",
            "If-Match",
            "X-Request-ID",
            "Last-Event-ID",
        ],
        expose_headers=["X-Request-ID", "ETag", "Retry-After"],
    )
    application.add_middleware(RequestIDMiddleware)
    application.include_router(auth_router)
    application.include_router(search_router)
    application.include_router(documents_router)
    application.include_router(extraction_router)
    application.include_router(validation_router)
    application.include_router(history_router)
    application.include_router(jobs_router)

    @application.get("/api/v1/health", tags=["health"])
    async def health() -> JSONResponse:
        mongo_ok = True
        redis_ok = True
        worker_status = "unconfigured"
        worker_ok = True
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
            if redis_ok:
                hb = await read_worker_heartbeat(redis_client)
                worker_ok = hb is not None
                worker_status = "ok" if worker_ok else "unreachable"
            else:
                worker_ok = False
                worker_status = "unreachable"
        overall_ok = mongo_ok and redis_ok and worker_ok
        return JSONResponse(
            status_code=status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "ok" if overall_ok else "unhealthy",
                "database": settings.db_name if mongo_ok else "unreachable",
                "redis": "ok" if redis_ok else "unreachable",
                "worker": worker_status,
            },
        )

    return application


app = create_app()
