"""ARQ background worker entrypoint (JSON serializer, Task 1 fan-out, Task 2 extraction)."""

from typing import Any

from arq import func

from app.core.config import get_settings
from app.core.database import close_mongo_client, create_mongo_client, ping_database
from app.core.queue import get_arq_settings, json_deserializer, json_serializer
from app.core.redis import close_redis_client, create_redis_client
from app.core.storage import R2ObjectStorage
from app.features.documents.repository import DocumentRepository
from app.features.extraction.anthropic_provider import AnthropicExtractor
from app.features.extraction.repository import ExtractionRepository
from app.features.extraction.service import ExtractionService
from app.features.processing.orchestrator import process_document_pipeline
from app.features.processing.pdf_fanout import process_pdf_batch_pipeline


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    mongo_client = create_mongo_client(settings)
    database = mongo_client[settings.db_name]
    await ping_database(database)
    repo = DocumentRepository(database)
    ext_repo = ExtractionRepository(database)
    await repo.ensure_indexes()
    await ext_repo.ensure_indexes()

    redis_client = create_redis_client(settings)
    storage = R2ObjectStorage(
        bucket_name=settings.aws_s3_bucket_name,
        endpoint_url=settings.s3_endpoint_url,
        access_key_id=settings.aws_access_key_id,
        secret_access_key=settings.aws_secret_access_key,
        region_name=settings.aws_region,
    )
    extractor = AnthropicExtractor(settings)
    ctx["settings"] = settings
    ctx["mongo_client"] = mongo_client
    ctx["repo"] = repo
    ctx["ext_repo"] = ext_repo
    ctx["redis_state"] = redis_client
    ctx["storage"] = storage
    ctx["extractor"] = extractor


async def shutdown(ctx: dict[str, Any]) -> None:
    extractor = ctx.get("extractor")
    if extractor is not None:
        await extractor.close()
    redis_client = ctx.get("redis_state")
    if redis_client is not None:
        await close_redis_client(redis_client)
    mongo_client = ctx.get("mongo_client")
    if mongo_client is not None:
        await close_mongo_client(mongo_client)


async def process_document_job(
    ctx: dict[str, Any],
    document_id: str,
    enable_ocr: bool = True,
    only_pages: list[int] | None = None,
) -> str:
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
        enable_ocr=enable_ocr,
        only_pages=only_pages,
    )


async def extract_document_job(ctx: dict[str, Any], document_id: str) -> str:
    service = ExtractionService(
        doc_repo=ctx["repo"],
        ext_repo=ctx["ext_repo"],
        extractor=ctx["extractor"],
        settings=ctx["settings"],
        storage=ctx["storage"],
        redis=ctx["redis_state"],
    )
    return await service.extract_document(document_id)


class WorkerSettings:
    functions = [
        func(process_document_job, timeout=1800, keep_result=3600, max_tries=3),
        func(process_pdf_batch_job, timeout=600, keep_result=3600, max_tries=3),
        func(extract_document_job, timeout=1800, keep_result=3600, max_tries=2),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = (
        get_arq_settings(get_settings().redis_url) if get_settings().redis_url else None
    )
    job_serializer = json_serializer
    job_deserializer = json_deserializer
    max_jobs = 5
    poll_delay = 1.5
