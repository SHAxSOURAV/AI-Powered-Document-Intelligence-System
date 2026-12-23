"""Concurrent async MongoDB loader for owner-scoped History records."""

import asyncio
from typing import Any

from app.core.database import MongoDatabaseType
from app.features.history.schemas import (
    HistoryJobItem,
    HistoryResponse,
    HistoryRevisionItem,
    HistoryVerificationItem,
)

DOCS_COLLECTION = "documents"
CROSS_VERIFICATIONS_COLLECTION = "cross_verifications"
REVISIONS_COLLECTION = "revisions"
JOBS_COLLECTION = "processing_jobs"


async def fetch_owner_history(
    database: MongoDatabaseType,
    owner_id: str,
    *,
    limit: int = 50,
) -> HistoryResponse:
    docs_cursor = database[DOCS_COLLECTION].find(
        {"owner_id": owner_id},
        projection={"_id": 1, "original_filename": 1, "job_id": 1},
    )
    cv_cursor = (
        database[CROSS_VERIFICATIONS_COLLECTION]
        .find(
            {"owner_id": owner_id},
            projection={
                "_id": 1,
                "mode": 1,
                "source_document_id": 1,
                "target_document_id": 1,
                "status": 1,
                "tolerance": 1,
                "match_score": 1,
                "summary": 1,
                "created_at": 1,
            },
        )
        .sort("created_at", -1)
        .limit(limit)
    )
    rev_cursor = (
        database[REVISIONS_COLLECTION]
        .find(
            {"owner_id": owner_id},
            projection={
                "_id": 1,
                "document_id": 1,
                "field_path": 1,
                "old_value": 1,
                "new_value": 1,
                "edited_by": 1,
                "reason": 1,
                "created_at": 1,
            },
        )
        .sort("created_at", -1)
        .limit(limit)
    )
    job_cursor = (
        database[JOBS_COLLECTION]
        .find(
            {"owner_id": owner_id},
            projection={
                "_id": 1,
                "status": 1,
                "total_documents": 1,
                "completed_documents": 1,
                "failed_documents": 1,
                "created_at": 1,
                "updated_at": 1,
            },
        )
        .sort("created_at", -1)
        .limit(limit)
    )

    docs, verifications_raw, revisions_raw, jobs_raw = await asyncio.gather(
        docs_cursor.to_list(),
        cv_cursor.to_list(),
        rev_cursor.to_list(),
        job_cursor.to_list(),
    )

    name_by_doc: dict[str, str] = {}
    names_by_job: dict[str, list[str]] = {}
    for doc in docs:
        doc_id = str(doc["_id"])
        filename = str(doc.get("original_filename") or "Deleted document")
        name_by_doc[doc_id] = filename
        if doc.get("job_id") is not None:
            names_by_job.setdefault(str(doc["job_id"]), []).append(filename)

    verifications: list[HistoryVerificationItem] = []
    for row in verifications_raw:
        src_id = str(row.get("source_document_id") or "")
        tgt_id = str(row.get("target_document_id") or "")
        raw_summary: dict[str, Any] = dict(row.get("summary") or {})
        summary = {k: int(v) for k, v in raw_summary.items() if isinstance(v, (int, float))}
        verifications.append(
            HistoryVerificationItem(
                verification_id=str(row["_id"]),
                mode=str(row.get("mode") or "PDF_TO_PDF"),
                source_document_id=src_id,
                target_document_id=tgt_id,
                source_filename=name_by_doc.get(src_id, "Deleted document"),
                target_filename=name_by_doc.get(tgt_id, "Deleted document"),
                status=str(row.get("status") or "INCONCLUSIVE"),
                tolerance=str(row.get("tolerance") or "0.01"),
                match_score=str(row.get("match_score") or "0.0000"),
                summary=summary,
                created_at=row.get("created_at"),
            )
        )

    revisions: list[HistoryRevisionItem] = []
    for row in revisions_raw:
        doc_id = str(row.get("document_id") or "")
        revisions.append(
            HistoryRevisionItem(
                revision_id=str(row["_id"]),
                document_id=doc_id,
                document_filename=name_by_doc.get(doc_id, "Deleted document"),
                field_path=str(row.get("field_path") or ""),
                old_value=str(row["old_value"]) if row.get("old_value") is not None else None,
                new_value=str(row["new_value"]) if row.get("new_value") is not None else None,
                edited_by=str(row.get("edited_by") or ""),
                reason=str(row.get("reason") or ""),
                created_at=row.get("created_at"),
            )
        )

    jobs: list[HistoryJobItem] = []
    for row in jobs_raw:
        job_id = str(row["_id"])
        jobs.append(
            HistoryJobItem(
                job_id=job_id,
                status=str(row.get("status") or "queued"),
                total_documents=int(row.get("total_documents", 0)),
                completed_documents=int(row.get("completed_documents", 0)),
                failed_documents=int(row.get("failed_documents", 0)),
                filenames=names_by_job.get(job_id, []),
                created_at=row.get("created_at"),
                updated_at=row.get("updated_at"),
            )
        )

    return HistoryResponse(verifications=verifications, revisions=revisions, jobs=jobs)
