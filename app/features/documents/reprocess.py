"""State-machine guarded reprocessing logic separated from DocumentService."""

from datetime import UTC, datetime

from arq.connections import ArqRedis
from fastapi import status
from redis.asyncio import Redis

from app.core.error_codes import ErrorCode
from app.features.documents.locks import acquire_lock, release_lock, reprocess_lock_key
from app.features.documents.repository import DocumentRepository
from app.features.documents.schemas import ReprocessRequest, ReprocessResponse
from app.features.processing.progress import update_stage

ACTIVE_JOB_STATUSES = frozenset({"queued", "processing"})


async def execute_reprocess(
    *,
    document_id: str,
    owner_id: str,
    payload: ReprocessRequest,
    triggered_by: str | None,
    repo: DocumentRepository,
    arq_pool: ArqRedis | None,
    redis: Redis | None,
) -> tuple[ReprocessResponse | None, tuple[int, ErrorCode, str] | None]:
    if arq_pool is None:
        return None, (
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ErrorCode.QUEUE_UNAVAILABLE,
            "Background queue is unavailable.",
        )
    doc = await repo.find_document(document_id, owner_id=owner_id)
    if doc is None:
        return None, (
            status.HTTP_404_NOT_FOUND,
            ErrorCode.DOCUMENT_NOT_FOUND,
            "Document not found.",
        )
    if str(doc.get("status") or "") in ACTIVE_JOB_STATUSES:
        return None, (
            status.HTTP_409_CONFLICT,
            ErrorCode.REPROCESS_IN_PROGRESS,
            "Document is currently queued or processing.",
        )
    lock_key = reprocess_lock_key(document_id)
    token = await acquire_lock(redis, lock_key, ttl_seconds=60)
    if token is None:
        return None, (
            status.HTTP_409_CONFLICT,
            ErrorCode.REPROCESS_IN_PROGRESS,
            "Reprocess request is already queued for this document.",
        )
    attempt_no = len(list(doc.get("processing_history") or [])) + 1
    history_entry = {
        "attempt_no": attempt_no,
        "scope": payload.scope,
        "started_at": datetime.now(tz=UTC).isoformat(),
        "ended_at": None,
        "status": "queued",
        "error_code": None,
        "triggered_by": triggered_by or owner_id,
    }
    try:
        await repo.append_processing_history(document_id, history_entry)
        if payload.scope == "extraction_only":
            job = await arq_pool.enqueue_job(
                "extract_document_job",
                document_id,
                lock_token=token,
                lock_key=lock_key,
                _job_id=f"reprocess-extract:{document_id}:{attempt_no}",
            )
        else:
            force_all = payload.scope == "full"
            await repo.reset_pages_for_reprocess(
                document_id, payload.page_numbers, force_all=force_all
            )
            await repo.update_document(
                document_id, {"status": "queued", "error_code": None, "error_message": None}
            )
            job = await arq_pool.enqueue_job(
                "process_document_job",
                document_id,
                enable_ocr=payload.enable_ocr,
                only_pages=None if force_all else payload.page_numbers,
                lock_token=token,
                _job_id=f"reprocess:{document_id}:{attempt_no}",
            )
    except Exception:
        await release_lock(redis, lock_key, token)
        raise
    if redis is not None:
        await update_stage(
            redis,
            document_id,
            "extracting" if payload.scope == "extraction_only" else "queued",
            status="queued",
            owner_id=owner_id,
        )
    return (
        ReprocessResponse(
            document_id=document_id,
            status="queued",
            scope=payload.scope,
            queued_pages=None if payload.scope == "full" else payload.page_numbers,
            job_id=job.job_id if job is not None else None,
            attempt_no=attempt_no,
        ),
        None,
    )
