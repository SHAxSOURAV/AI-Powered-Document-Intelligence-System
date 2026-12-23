"""Async owner-scoped batch job status and failed-document retry service."""

import asyncio
from datetime import UTC, datetime
from typing import Any

from arq.connections import ArqRedis
from bson import ObjectId
from fastapi import status
from redis.asyncio import Redis

from app.core.database import MongoDatabaseType
from app.core.error_codes import ErrorCode
from app.features.documents.repository import DocumentRepository
from app.features.documents.reprocess import execute_reprocess
from app.features.documents.schemas import ReprocessRequest
from app.features.jobs.schemas import (
    JobDocumentItem,
    JobPagesSummary,
    JobReprocessFailedResponse,
    JobReprocessSkippedItem,
    JobStatusResponse,
)

JOBS_COLLECTION = "processing_jobs"
DOCS_COLLECTION = "documents"
PAGES_COLLECTION = "document_pages"
RETRYABLE_DOC_STATUSES = ("failed", "partial_failure")


class JobServiceError(Exception):
    """Domain error mapped to structured HTTP error details."""

    def __init__(self, status_code: int, error_code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


def _parse_object_id(raw_id: str) -> ObjectId | None:
    return ObjectId(raw_id) if ObjectId.is_valid(raw_id) else None


async def _aggregate_page_counts(
    database: MongoDatabaseType, doc_oids: list[ObjectId]
) -> dict[str, int]:
    if not doc_oids:
        return {}
    pipeline: list[dict[str, Any]] = [
        {"$match": {"document_id": {"$in": doc_oids}}},
        {"$group": {"_id": "$status", "count": {"$sum": 1}}},
    ]
    cursor = await database[PAGES_COLLECTION].aggregate(pipeline)
    rows = await cursor.to_list()
    return {str(row.get("_id") or ""): int(row.get("count", 0)) for row in rows}


async def get_job_status(
    database: MongoDatabaseType,
    owner_id: str,
    job_id: str,
) -> JobStatusResponse:
    oid = _parse_object_id(job_id)
    if oid is None:
        raise JobServiceError(
            status.HTTP_404_NOT_FOUND, ErrorCode.JOB_NOT_FOUND, "Batch job not found."
        )

    docs_cursor = database[DOCS_COLLECTION].find(
        {"job_id": oid, "owner_id": owner_id},
        projection={
            "_id": 1,
            "original_filename": 1,
            "file_kind": 1,
            "status": 1,
            "total_pages": 1,
            "processed_pages": 1,
            "failed_pages": 1,
            "error_code": 1,
        },
    )
    job_doc, docs = await asyncio.gather(
        database[JOBS_COLLECTION].find_one({"_id": oid, "owner_id": owner_id}),
        docs_cursor.to_list(),
    )
    if job_doc is None:
        raise JobServiceError(
            status.HTTP_404_NOT_FOUND, ErrorCode.JOB_NOT_FOUND, "Batch job not found."
        )

    doc_oids = [doc["_id"] for doc in docs if isinstance(doc.get("_id"), ObjectId)]
    status_counts = await _aggregate_page_counts(database, doc_oids)

    items: list[JobDocumentItem] = []
    total_from_docs = 0
    for doc in docs:
        page_count = int(doc.get("total_pages") or 0)
        total_from_docs += page_count
        items.append(
            JobDocumentItem(
                document_id=str(doc["_id"]),
                original_filename=str(doc.get("original_filename") or "Unknown file"),
                file_kind=str(doc.get("file_kind") or "pdf"),
                status=str(doc.get("status") or "queued"),
                page_count=page_count,
                processed_pages=int(doc.get("processed_pages") or 0),
                failed_pages=int(doc.get("failed_pages") or 0),
                error_code=str(doc["error_code"]) if doc.get("error_code") is not None else None,
            )
        )

    agg_total = sum(status_counts.values())
    completed_pages = status_counts.get("completed", 0)
    failed_pages = status_counts.get("failed", 0)
    total_pages = max(total_from_docs, agg_total)
    pending_pages = max(0, total_pages - completed_pages - failed_pages)

    total_docs = int(job_doc.get("total_documents", len(docs)))
    completed_docs = int(job_doc.get("completed_documents", 0))
    failed_docs = int(job_doc.get("failed_documents", 0))

    if total_pages > 0:
        progress_pct = round(((completed_pages + failed_pages) / total_pages) * 100.0, 1)
    elif total_docs > 0:
        progress_pct = round(((completed_docs + failed_docs) / total_docs) * 100.0, 1)
    else:
        progress_pct = 0.0

    return JobStatusResponse(
        job_id=str(job_doc["_id"]),
        status=str(job_doc.get("status") or "queued"),
        total_documents=total_docs,
        completed_documents=completed_docs,
        failed_documents=failed_docs,
        pages=JobPagesSummary(
            total=total_pages,
            completed=completed_pages,
            failed=failed_pages,
            pending=pending_pages,
        ),
        progress_pct=min(progress_pct, 100.0),
        documents=items,
        created_at=job_doc.get("created_at"),
        updated_at=job_doc.get("updated_at"),
    )


async def reprocess_failed_in_job(
    *,
    database: MongoDatabaseType,
    doc_repo: DocumentRepository,
    arq_pool: ArqRedis | None,
    redis: Redis | None,
    owner_id: str,
    job_id: str,
    triggered_by: str,
) -> JobReprocessFailedResponse:
    if arq_pool is None:
        raise JobServiceError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ErrorCode.QUEUE_UNAVAILABLE,
            "Background queue is unavailable.",
        )
    oid = _parse_object_id(job_id)
    if oid is None:
        raise JobServiceError(
            status.HTTP_404_NOT_FOUND, ErrorCode.JOB_NOT_FOUND, "Batch job not found."
        )

    failed_cursor = database[DOCS_COLLECTION].find(
        {
            "job_id": oid,
            "owner_id": owner_id,
            "status": {"$in": list(RETRYABLE_DOC_STATUSES)},
        },
        projection={"_id": 1},
    )
    job_doc, failed_docs = await asyncio.gather(
        database[JOBS_COLLECTION].find_one({"_id": oid, "owner_id": owner_id}),
        failed_cursor.to_list(),
    )
    if job_doc is None:
        raise JobServiceError(
            status.HTTP_404_NOT_FOUND, ErrorCode.JOB_NOT_FOUND, "Batch job not found."
        )

    queued_ids: list[str] = []
    skipped: list[JobReprocessSkippedItem] = []
    req = ReprocessRequest(scope="failed_pages_only", enable_ocr=True)
    for doc in failed_docs:
        doc_id = str(doc["_id"])
        res, err = await execute_reprocess(
            document_id=doc_id,
            owner_id=owner_id,
            payload=req,
            triggered_by=triggered_by,
            repo=doc_repo,
            arq_pool=arq_pool,
            redis=redis,
        )
        if res is not None:
            queued_ids.append(doc_id)
        elif err is not None:
            _, err_code, err_msg = err
            skipped.append(
                JobReprocessSkippedItem(
                    document_id=doc_id, error_code=err_code.value, message=err_msg
                )
            )

    job_status = str(job_doc.get("status") or "queued")
    if queued_ids:
        job_status = "queued"
        await database[JOBS_COLLECTION].update_one(
            {"_id": oid, "owner_id": owner_id},
            {"$set": {"status": job_status, "updated_at": datetime.now(tz=UTC)}},
        )

    return JobReprocessFailedResponse(
        job_id=str(job_doc["_id"]),
        status=job_status,
        queued_count=len(queued_ids),
        queued_document_ids=queued_ids,
        skipped=skipped,
    )
