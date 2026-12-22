"""Per-file upload execution with dedup lock, R2 rollback, and failure isolation."""

import asyncio
import logging
from pathlib import Path
from typing import Any

from arq.connections import ArqRedis
from fastapi import UploadFile
from redis.asyncio import Redis

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.storage import ObjectStorage
from app.features.documents.locks import acquire_lock, dedup_lock_key, release_lock
from app.features.documents.repository import DocumentRepository
from app.features.documents.schemas import AcceptedDocumentDTO, RejectedDocumentDTO
from app.features.documents.storage import (
    build_storage_key,
    sanitize_filename,
    stream_upload_to_temp,
)
from app.features.documents.validator import FileValidationError, validate_uploaded_file
from app.features.processing.progress import publish_owner_event, register_progress_owner

logger = logging.getLogger(__name__)


async def safe_delete_r2(storage: ObjectStorage | None, key: str) -> None:
    if storage is None:
        return
    try:
        await asyncio.to_thread(storage.delete_object, key)
    except Exception as exc:
        logger.warning("Failed to rollback R2 object %s: %s", key, exc)


async def process_single_upload(
    *,
    upload: UploadFile,
    job_doc: dict[str, Any],
    owner_id: str,
    batch_bytes: int,
    repo: DocumentRepository,
    storage: ObjectStorage,
    arq_pool: ArqRedis,
    redis: Redis | None,
    settings: Settings,
) -> tuple[int, AcceptedDocumentDTO | None, RejectedDocumentDTO | None]:
    filename = sanitize_filename(upload.filename)
    job_id = str(job_doc["_id"])
    temp_path: Path | None = None
    storage_key: str | None = None
    doc_id: str | None = None
    lock_token: str | None = None
    lock_key: str | None = None
    try:
        temp_path, file_size, sha256 = await stream_upload_to_temp(
            upload, settings.max_upload_bytes
        )
        batch_bytes += file_size
        if batch_bytes > settings.max_batch_bytes:
            raise FileValidationError(
                ErrorCode.BATCH_LIMIT_EXCEEDED,
                f"Batch exceeds {settings.max_batch_mb} MB limit.",
            )
        meta = await asyncio.to_thread(
            validate_uploaded_file, temp_path, filename, file_size, settings
        )
        lock_key = dedup_lock_key(owner_id, sha256)
        lock_token = await acquire_lock(redis, lock_key, ttl_seconds=30)

        existing = await repo.find_duplicate_by_sha256(sha256, owner_id)
        warnings = [ErrorCode.DUPLICATE_FILE_HASH.value] if existing else []
        dup_id = str(existing["_id"]) if existing else None

        suffix = Path(filename).suffix.lower()
        storage_key = build_storage_key(owner_id, meta.file_kind, suffix)
        await asyncio.to_thread(storage.upload_file, temp_path, storage_key, meta.mime_type)
        doc = await repo.create_document(
            {
                "job_id": job_doc["_id"],
                "owner_id": owner_id,
                "original_filename": filename,
                "storage_provider": settings.storage_provider,
                "storage_key": storage_key,
                "mime_type": meta.mime_type,
                "file_kind": meta.file_kind,
                "file_size_bytes": file_size,
                "sha256_hash": sha256,
                "duplicate_of_document_id": dup_id,
                "warnings": warnings,
                "status": "queued",
                "total_pages": meta.unit_count if meta.file_kind in ("pdf", "image") else 0,
                "processed_pages": 0,
                "failed_pages": 0,
                "total_sheets": 0,
                "error_code": None,
                "error_message": None,
            }
        )
        doc_id = str(doc["_id"])
        if redis is not None:
            await register_progress_owner(redis, doc_id, owner_id)
            await publish_owner_event(
                redis,
                owner_id,
                {
                    "document_id": doc_id,
                    "status": "queued",
                    "current_stage": "queued",
                    "total_units": meta.unit_count if meta.file_kind in ("pdf", "image") else 0,
                    "processed_units": 0,
                    "failed_units": 0,
                },
            )
        await arq_pool.enqueue_job(
            "process_document_job", doc_id, _job_id=f"doc:{doc_id}:{job_id}"
        )
        return (
            batch_bytes,
            AcceptedDocumentDTO(
                document_id=doc_id,
                original_filename=filename,
                file_kind=meta.file_kind,
                status="queued",
                duplicate_of_document_id=dup_id,
                warnings=warnings,
                status_url=f"/api/v1/documents/{doc_id}/status",
            ),
            None,
        )
    except FileValidationError as exc:
        return (
            batch_bytes,
            None,
            RejectedDocumentDTO(
                original_filename=filename,
                error_code=exc.error_code.value,
                message=exc.message,
            ),
        )
    except Exception:
        logger.exception("Upload storage/enqueue failed for file=%s", filename)
        if storage_key is not None and doc_id is None:
            await safe_delete_r2(storage, storage_key)
        if doc_id is not None:
            await repo.update_document(
                doc_id,
                {
                    "status": "failed",
                    "error_code": ErrorCode.QUEUE_UNAVAILABLE.value,
                    "error_message": "Failed to store or enqueue document.",
                },
            )
        return (
            batch_bytes,
            None,
            RejectedDocumentDTO(
                original_filename=filename,
                error_code=ErrorCode.QUEUE_UNAVAILABLE.value,
                message="Failed to store or enqueue document.",
            ),
        )
    finally:
        if lock_key is not None:
            await release_lock(redis, lock_key, lock_token)
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
