"""Auto-enqueue extraction, validation, and indexing after Task 1 parsing succeeds."""

import logging
from uuid import uuid4

from arq.connections import ArqRedis
from redis.asyncio import Redis

from app.core.config import Settings
from app.features.documents.locks import acquire_lock, extract_lock_key, release_lock
from app.features.documents.repository import DocumentRepository
from app.features.processing.progress import update_stage

logger = logging.getLogger(__name__)


async def maybe_enqueue_auto_extraction(
    *,
    document_id: str,
    owner_id: str | None,
    file_kind: str,
    final_status: str | None,
    repo: DocumentRepository,
    arq_pool: ArqRedis | None,
    redis: Redis | None,
    settings: Settings,
) -> bool:
    """Enqueue extract_document_job once after parsing completes for PDF/image files."""
    if arq_pool is None or not settings.anthropic_api_key:
        return False
    if file_kind not in ("pdf", "image") or final_status not in ("completed", "partial_failure"):
        return False
    lock_key = extract_lock_key(document_id)
    token = await acquire_lock(redis, lock_key, ttl_seconds=120)
    if token is None:
        return False
    try:
        await repo.update_document(
            document_id, {"extraction_status": "queued", "extraction_error_code": None}
        )
        job = await arq_pool.enqueue_job(
            "extract_document_job",
            document_id,
            lock_token=token,
            lock_key=lock_key,
            _job_id=f"auto-extract:{document_id}:{uuid4().hex[:8]}",
        )
        if job is None:
            await release_lock(redis, lock_key, token)
            return False
        if redis is not None:
            await update_stage(
                redis,
                document_id,
                "extracting",
                status=final_status,
                owner_id=owner_id,
                extraction_status="queued",
            )
        return True
    except Exception:
        await release_lock(redis, lock_key, token)
        logger.exception("Auto-extraction enqueue failed for document_id=%s", document_id)
        return False
