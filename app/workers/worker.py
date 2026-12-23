"""ARQ background worker entrypoint (JSON serializer, heartbeat, Task 1-3 jobs)."""

import logging
from typing import Any

from arq import func
from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.database import close_mongo_client, create_mongo_client, ping_database
from app.core.error_codes import ErrorCode
from app.core.queue import get_arq_settings, json_deserializer, json_serializer
from app.core.redis import close_redis_client, create_redis_client
from app.core.storage import R2ObjectStorage
from app.features.documents.locks import extract_lock_key, release_lock, reprocess_lock_key
from app.features.documents.repository import DocumentRepository
from app.features.extraction.anthropic_provider import AnthropicExtractor
from app.features.extraction.repository import ExtractionRepository
from app.features.extraction.service import ExtractionService
from app.features.processing.orchestrator import process_document_pipeline
from app.features.processing.pdf_fanout import process_pdf_batch_pipeline
from app.features.processing.progress import (
    clear_worker_heartbeat,
    set_worker_heartbeat,
    update_stage,
)
from app.features.search.embedder import FastEmbedProvider
from app.features.search.indexer import index_document_search
from app.features.search.repository import SearchRepository
from app.features.validation.repository import ValidationRepository
from app.features.validation.service import ValidationService

logger = logging.getLogger(__name__)
EXTRACT_MAX_TRIES = 2


def _load_max_jobs() -> int:
    try:
        return get_settings().arq_max_jobs
    except Exception:
        return 2


def _load_redis_settings() -> RedisSettings | None:
    try:
        redis_url = get_settings().redis_url
    except Exception:
        return None
    return get_arq_settings(redis_url) if redis_url else None


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    mongo_client = create_mongo_client(settings)
    database = mongo_client[settings.db_name]
    await ping_database(database)
    repo = DocumentRepository(database)
    ext_repo = ExtractionRepository(database)
    val_repo = ValidationRepository(database)
    search_repo = SearchRepository(database)
    await repo.ensure_indexes()
    await ext_repo.ensure_indexes()
    await val_repo.ensure_indexes()
    await search_repo.ensure_indexes()

    redis_client = create_redis_client(settings)
    storage = R2ObjectStorage(
        bucket_name=settings.aws_s3_bucket_name,
        endpoint_url=settings.s3_endpoint_url,
        access_key_id=settings.aws_access_key_id,
        secret_access_key=settings.aws_secret_access_key,
        region_name=settings.aws_region,
    )
    extractor = AnthropicExtractor(settings)
    embedder = FastEmbedProvider(
        model_name=settings.embedding_model,
        cache_dir=settings.fastembed_cache_path or None,
    )
    ctx["settings"] = settings
    ctx["mongo_client"] = mongo_client
    ctx["repo"] = repo
    ctx["ext_repo"] = ext_repo
    ctx["val_repo"] = val_repo
    ctx["search_repo"] = search_repo
    ctx["embedder"] = embedder
    ctx["redis_state"] = redis_client
    ctx["storage"] = storage
    ctx["extractor"] = extractor
    await set_worker_heartbeat(redis_client)


async def shutdown(ctx: dict[str, Any]) -> None:
    redis_client = ctx.get("redis_state")
    if redis_client is not None:
        await clear_worker_heartbeat(redis_client)
    extractor = ctx.get("extractor")
    if extractor is not None:
        await extractor.close()
    if redis_client is not None:
        await close_redis_client(redis_client)
    mongo_client = ctx.get("mongo_client")
    if mongo_client is not None:
        await close_mongo_client(mongo_client)


async def on_job_hook(ctx: dict[str, Any]) -> None:
    redis_client = ctx.get("redis_state")
    if redis_client is not None:
        await set_worker_heartbeat(redis_client)


async def process_document_job(
    ctx: dict[str, Any],
    document_id: str,
    enable_ocr: bool = True,
    only_pages: list[int] | None = None,
    lock_token: str | None = None,
) -> str:
    try:
        return await process_document_pipeline(
            document_id=document_id,
            repo=ctx["repo"],
            storage=ctx["storage"],
            redis=ctx["redis_state"],
            settings=ctx["settings"],
            arq_pool=ctx.get("redis"),
            enable_ocr=enable_ocr,
            only_pages=only_pages,
        )
    finally:
        if lock_token:
            await release_lock(ctx.get("redis_state"), reprocess_lock_key(document_id), lock_token)


async def process_pdf_batch_job(
    ctx: dict[str, Any],
    document_id: str,
    start_page: int,
    end_page: int,
    enable_ocr: bool = True,
    only_pages: list[int] | None = None,
) -> str:
    return await process_pdf_batch_pipeline(
        document_id=document_id,
        start_page=start_page,
        end_page=end_page,
        repo=ctx["repo"],
        storage=ctx["storage"],
        redis=ctx["redis_state"],
        settings=ctx["settings"],
        arq_pool=ctx.get("redis"),
        enable_ocr=enable_ocr,
        only_pages=only_pages,
    )


async def index_document_search_job(ctx: dict[str, Any], document_id: str) -> int:
    return await index_document_search(
        document_id=document_id,
        doc_repo=ctx["repo"],
        val_repo=ctx["val_repo"],
        search_repo=ctx["search_repo"],
        embedder=ctx["embedder"],
        redis=ctx.get("redis_state"),
        settings=ctx["settings"],
    )


async def extract_document_job(
    ctx: dict[str, Any],
    document_id: str,
    lock_token: str | None = None,
    lock_key: str | None = None,
) -> str:
    repo: DocumentRepository = ctx["repo"]
    redis_client = ctx.get("redis_state")
    effective_lock_key = lock_key or extract_lock_key(document_id)
    try:
        doc = await repo.find_document(document_id)
        owner_id = str(doc["owner_id"]) if doc is not None and doc.get("owner_id") else None
        if redis_client is not None:
            await update_stage(
                redis_client,
                document_id,
                "extracting",
                owner_id=owner_id,
                extraction_status="processing",
            )
        await repo.update_document(
            document_id, {"extraction_status": "processing", "extraction_error_code": None}
        )
        service = ExtractionService(
            doc_repo=repo,
            ext_repo=ctx["ext_repo"],
            extractor=ctx["extractor"],
            settings=ctx["settings"],
            storage=ctx["storage"],
            redis=redis_client,
        )
        result = await service.extract_document(document_id)
        if doc is not None and doc.get("file_kind") in ("pdf", "image"):
            if redis_client is not None:
                await update_stage(redis_client, document_id, "validating", owner_id=owner_id)
            val_service = ValidationService(
                doc_repo=repo,
                val_repo=ctx["val_repo"],
                settings=ctx["settings"],
            )
            await val_service.validate_document(
                owner_id=str(doc["owner_id"]), document_id=document_id
            )
        if ctx.get("search_repo") is not None and ctx.get("embedder") is not None:
            if redis_client is not None:
                await update_stage(redis_client, document_id, "indexing", owner_id=owner_id)
            await index_document_search(
                document_id=document_id,
                doc_repo=repo,
                val_repo=ctx["val_repo"],
                search_repo=ctx["search_repo"],
                embedder=ctx["embedder"],
                redis=redis_client,
                settings=ctx["settings"],
            )
        await repo.update_document(
            document_id, {"extraction_status": "completed", "extraction_error_code": None}
        )
        await repo.close_latest_history_attempt(document_id, "completed", None)
        if redis_client is not None:
            await update_stage(
                redis_client,
                document_id,
                "completed",
                status="completed",
                owner_id=owner_id,
                extraction_status="completed",
            )
        return result
    except Exception:
        job_try = int(ctx.get("job_try", 1))
        logger.exception(
            "extract_document_job failed document_id=%s try=%d/%d",
            document_id,
            job_try,
            EXTRACT_MAX_TRIES,
        )
        if job_try >= EXTRACT_MAX_TRIES:
            await repo.update_document(
                document_id,
                {
                    "extraction_status": "dead_letter",
                    "extraction_error_code": ErrorCode.PROCESSING_FAILED.value,
                    "error_message": "Extraction failed after maximum retry attempts.",
                },
            )
            await repo.close_latest_history_attempt(
                document_id, "dead_letter", ErrorCode.PROCESSING_FAILED.value
            )
            if redis_client is not None:
                await update_stage(
                    redis_client,
                    document_id,
                    "dead_letter",
                    status="failed",
                    extraction_status="dead_letter",
                )
        raise
    finally:
        if lock_token:
            await release_lock(redis_client, effective_lock_key, lock_token)


class WorkerSettings:
    functions = [
        func(process_document_job, timeout=1800, keep_result=3600, max_tries=3),
        func(process_pdf_batch_job, timeout=600, keep_result=3600, max_tries=3),
        func(extract_document_job, timeout=1800, keep_result=3600, max_tries=EXTRACT_MAX_TRIES),
        func(index_document_search_job, timeout=900, keep_result=3600, max_tries=3),
    ]
    on_startup = startup
    on_shutdown = shutdown
    on_job_start = on_job_hook
    on_job_end = on_job_hook
    health_check_interval = 60
    redis_settings = _load_redis_settings()
    job_serializer = json_serializer
    job_deserializer = json_deserializer
    max_jobs = _load_max_jobs()
    poll_delay = 1.5
