"""Orchestrates upload limits, rate limiting, status reads, presigned URLs, and reprocessing."""

import asyncio
from typing import Any

from arq.connections import ArqRedis
from fastapi import UploadFile, status
from redis.asyncio import Redis

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.storage import ObjectStorage
from app.features.documents.locks import (
    acquire_lock,
    check_upload_rate_limit,
    release_lock,
    reprocess_lock_key,
)
from app.features.documents.repository import DocumentRepository
from app.features.documents.schemas import (
    AcceptedDocumentDTO,
    DocumentListItemDTO,
    DocumentListResponse,
    DocumentStatusResponse,
    DownloadUrlResponse,
    RejectedDocumentDTO,
    ReprocessRequest,
    ReprocessResponse,
    UploadBatchResponse,
)
from app.features.documents.upload_pipeline import process_single_upload
from app.features.processing.progress import read_progress


class DocumentServiceError(Exception):
    def __init__(self, status_code: int, error_code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


class DocumentService:
    def __init__(
        self,
        repository: DocumentRepository,
        storage: ObjectStorage | None,
        arq_pool: ArqRedis | None,
        redis: Redis | None,
        settings: Settings,
    ) -> None:
        self._repo = repository
        self._storage = storage
        self._arq_pool = arq_pool
        self._redis = redis
        self._settings = settings

    async def upload_batch(self, files: list[UploadFile], owner_id: str) -> UploadBatchResponse:
        if not files:
            raise DocumentServiceError(
                status.HTTP_400_BAD_REQUEST, ErrorCode.EMPTY_FILE, "No files provided."
            )
        if len(files) > self._settings.max_files_per_batch:
            raise DocumentServiceError(
                status.HTTP_400_BAD_REQUEST,
                ErrorCode.BATCH_LIMIT_EXCEEDED,
                f"Maximum {self._settings.max_files_per_batch} files allowed per batch.",
            )
        allowed = await check_upload_rate_limit(
            self._redis, owner_id, len(files), self._settings.upload_rate_limit_per_minute
        )
        if not allowed:
            raise DocumentServiceError(
                status.HTTP_429_TOO_MANY_REQUESTS,
                ErrorCode.RATE_LIMITED,
                "Upload rate limit exceeded. Try again shortly.",
            )
        if self._storage is None:
            raise DocumentServiceError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                ErrorCode.STORAGE_ERROR,
                "Private object storage is not configured.",
            )
        if self._arq_pool is None:
            raise DocumentServiceError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                ErrorCode.QUEUE_UNAVAILABLE,
                "Background queue is unavailable.",
            )

        job = await self._repo.create_job(owner_id=owner_id, total_documents=len(files))
        job_id = str(job["_id"])
        accepted: list[AcceptedDocumentDTO] = []
        rejected: list[RejectedDocumentDTO] = []
        batch_bytes = 0

        for upload in files:
            batch_bytes, ok_dto, err_dto = await process_single_upload(
                upload=upload,
                job_doc=job,
                owner_id=owner_id,
                batch_bytes=batch_bytes,
                repo=self._repo,
                storage=self._storage,
                arq_pool=self._arq_pool,
                redis=self._redis,
                settings=self._settings,
            )
            if ok_dto is not None:
                accepted.append(ok_dto)
            if err_dto is not None:
                rejected.append(err_dto)

        if not accepted:
            await self._repo.update_job_status(job["_id"], "rejected", total_documents=0)
            batch_status = "rejected"
        else:
            await self._repo.update_job_status(
                job["_id"], "queued", total_documents=len(accepted)
            )
            batch_status = "queued"

        return UploadBatchResponse(
            job_id=job_id,
            status=batch_status,
            accepted_count=len(accepted),
            rejected_count=len(rejected),
            documents=accepted,
            rejected=rejected,
        )

    async def list_for_owner(self, owner_id: str, limit: int = 50) -> DocumentListResponse:
        docs = await self._repo.list_documents(owner_id=owner_id, limit=limit)
        items = [
            DocumentListItemDTO(
                document_id=str(doc["_id"]),
                job_id=str(doc["job_id"]),
                original_filename=doc["original_filename"],
                file_kind=doc["file_kind"],
                file_size_bytes=int(doc["file_size_bytes"]),
                status=doc["status"],
                total_pages=int(doc.get("total_pages", 0)),
                processed_pages=int(doc.get("processed_pages", 0)),
                failed_pages=int(doc.get("failed_pages", 0)),
                total_sheets=int(doc.get("total_sheets", 0)),
                warnings=list(doc.get("warnings", [])),
                error_code=doc.get("error_code"),
                created_at=doc["created_at"],
                updated_at=doc["updated_at"],
            )
            for doc in docs
        ]
        return DocumentListResponse(items=items, total=len(items))

    async def get_status(self, document_id: str, owner_id: str) -> DocumentStatusResponse:
        doc = await self._repo.find_document(document_id, owner_id=owner_id)
        if doc is None:
            raise DocumentServiceError(
                status.HTTP_404_NOT_FOUND, ErrorCode.DOCUMENT_NOT_FOUND, "Document not found."
            )
        live: dict[str, Any] = {}
        if self._redis is not None:
            live = await read_progress(self._redis, document_id)
        return DocumentStatusResponse(
            document_id=str(doc["_id"]),
            job_id=str(doc["job_id"]),
            original_filename=doc["original_filename"],
            file_kind=doc["file_kind"],
            file_size_bytes=doc["file_size_bytes"],
            sha256_hash=doc["sha256_hash"],
            status=doc["status"],
            total_pages=doc.get("total_pages", 0),
            processed_pages=doc.get("processed_pages", 0),
            failed_pages=doc.get("failed_pages", 0),
            total_sheets=doc.get("total_sheets", 0),
            duplicate_of_document_id=doc.get("duplicate_of_document_id"),
            error_code=doc.get("error_code"),
            error_message=doc.get("error_message"),
            live_progress=live,
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        )

    async def get_download_url(self, document_id: str, owner_id: str) -> DownloadUrlResponse:
        if self._storage is None:
            raise DocumentServiceError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                ErrorCode.STORAGE_ERROR,
                "Private object storage is not configured.",
            )
        doc = await self._repo.find_document(document_id, owner_id=owner_id)
        if doc is None:
            raise DocumentServiceError(
                status.HTTP_404_NOT_FOUND, ErrorCode.DOCUMENT_NOT_FOUND, "Document not found."
            )
        ttl = self._settings.presigned_url_ttl_seconds
        url = await asyncio.to_thread(
            self._storage.generate_presigned_get_url, doc["storage_key"], ttl
        )
        return DownloadUrlResponse(document_id=document_id, url=url, expires_in=ttl)

    async def reprocess(
        self, document_id: str, owner_id: str, payload: ReprocessRequest
    ) -> ReprocessResponse:
        if self._arq_pool is None:
            raise DocumentServiceError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                ErrorCode.QUEUE_UNAVAILABLE,
                "Background queue is unavailable.",
            )
        doc = await self._repo.find_document(document_id, owner_id=owner_id)
        if doc is None:
            raise DocumentServiceError(
                status.HTTP_404_NOT_FOUND, ErrorCode.DOCUMENT_NOT_FOUND, "Document not found."
            )
        lock_key = reprocess_lock_key(document_id)
        token = await acquire_lock(self._redis, lock_key, ttl_seconds=60)
        if token is None:
            raise DocumentServiceError(
                status.HTTP_409_CONFLICT,
                ErrorCode.REPROCESS_IN_PROGRESS,
                "Reprocess request is already queued for this document.",
            )
        try:
            await self._repo.reset_pages_for_reprocess(document_id, payload.page_numbers)
            await self._repo.update_document(
                document_id, {"status": "queued", "error_code": None}
            )
            page_tag = (
                ",".join(str(p) for p in payload.page_numbers) if payload.page_numbers else "all"
            )
            job = await self._arq_pool.enqueue_job(
                "process_document_job",
                document_id,
                enable_ocr=payload.enable_ocr,
                only_pages=payload.page_numbers,
                _job_id=f"reprocess:{document_id}:{page_tag}",
            )
        except Exception:
            await release_lock(self._redis, lock_key, token)
            raise
        return ReprocessResponse(
            document_id=document_id,
            status="queued",
            queued_pages=payload.page_numbers,
            job_id=job.job_id if job is not None else None,
        )
