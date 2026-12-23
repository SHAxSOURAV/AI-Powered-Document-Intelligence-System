"""Fast async MongoDB helpers for cross-verification with lean projections."""

import asyncio
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId

from app.core.database import MongoDatabaseType
from app.core.error_codes import ErrorCode
from app.features.validation.schemas import CrossVerifyCandidateDTO, ValidationIssue

DOCS_COLLECTION = "documents"
EXTRACTIONS_COLLECTION = "extractions"
VALIDATION_ERRORS_COLLECTION = "validation_errors"
SHEET_KINDS = frozenset({"xlsx", "xls", "csv"})

_DOC_PAIR_PROJECTION = {
    "_id": 1,
    "owner_id": 1,
    "original_filename": 1,
    "file_kind": 1,
    "status": 1,
    "total_sheets": 1,
    "review_status": 1,
}
_EXT_VERIFY_PROJECTION = {
    "_id": 1,
    "document_type": 1,
    "effective_data": 1,
    "chunk_index": 1,
}
_CROSS_VERIFY_RULE_CODES = [
    ErrorCode.CROSS_VERIFY_MISMATCH.value,
    ErrorCode.CROSS_VERIFY_MISSING_FIELD.value,
    ErrorCode.MISSING_COUNTERPART.value,
    ErrorCode.AMBIGUOUS_MATCH.value,
]


async def find_documents_pair(
    database: MongoDatabaseType,
    owner_id: str,
    source_id: str,
    target_id: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    docs = database[DOCS_COLLECTION]

    async def _one(doc_id: str) -> dict[str, Any] | None:
        if not ObjectId.is_valid(doc_id):
            return None
        return await docs.find_one(
            {"_id": ObjectId(doc_id), "owner_id": owner_id},
            projection=_DOC_PAIR_PROJECTION,
        )

    src_doc, tgt_doc = await asyncio.gather(_one(source_id), _one(target_id))
    return src_doc, tgt_doc


async def list_extractions_projected(
    database: MongoDatabaseType,
    owner_id: str,
    document_id: str,
) -> list[dict[str, Any]]:
    if not ObjectId.is_valid(document_id):
        return []
    cursor = (
        database[EXTRACTIONS_COLLECTION]
        .find(
            {"owner_id": owner_id, "document_id": ObjectId(document_id)},
            projection=_EXT_VERIFY_PROJECTION,
        )
        .sort("chunk_index", 1)
    )
    return await cursor.to_list()


async def list_cross_verify_candidates(
    database: MongoDatabaseType,
    owner_id: str,
) -> list[CrossVerifyCandidateDTO]:
    docs_cursor = (
        database[DOCS_COLLECTION]
        .find({"owner_id": owner_id}, projection=_DOC_PAIR_PROJECTION)
        .sort([("created_at", -1), ("_id", -1)])
    )
    agg_pipeline: list[dict[str, Any]] = [
        {"$match": {"owner_id": owner_id}},
        {
            "$group": {
                "_id": "$document_id",
                "extraction_count": {"$sum": 1},
                "invoice_count": {
                    "$sum": {
                        "$cond": [{"$ne": ["$document_type", "non_invoice"]}, 1, 0]
                    }
                },
            }
        },
    ]

    async def _agg_counts() -> list[dict[str, Any]]:
        cursor = await database[EXTRACTIONS_COLLECTION].aggregate(agg_pipeline)
        return await cursor.to_list()

    docs, ext_rows = await asyncio.gather(docs_cursor.to_list(), _agg_counts())
    counts_by_doc: dict[str, tuple[int, int]] = {
        str(row["_id"]): (int(row.get("extraction_count", 0)), int(row.get("invoice_count", 0)))
        for row in ext_rows
    }

    items: list[CrossVerifyCandidateDTO] = []
    for doc in docs:
        doc_id = str(doc["_id"])
        file_kind = str(doc.get("file_kind") or "")
        status_val = str(doc.get("status") or "")
        ext_count, inv_count = counts_by_doc.get(doc_id, (0, 0))
        is_sheet = file_kind in SHEET_KINDS
        ready = status_val == "completed" if is_sheet else inv_count > 0
        items.append(
            CrossVerifyCandidateDTO(
                document_id=doc_id,
                original_filename=str(doc.get("original_filename") or ""),
                file_kind=file_kind,
                status=status_val,
                review_status=doc.get("review_status"),
                extraction_count=ext_count,
                invoice_count=inv_count,
                document_group="sheet" if is_sheet else "document",
                ready=ready,
            )
        )
    return items


async def replace_cross_verify_errors(
    database: MongoDatabaseType,
    *,
    owner_id: str,
    document_id: str,
    counterpart_doc_id: str,
    items: list[tuple[str | None, ValidationIssue]],
) -> None:
    if not ObjectId.is_valid(document_id):
        return
    coll = database[VALIDATION_ERRORS_COLLECTION]
    doc_oid = ObjectId(document_id)
    keep_ids: list[ObjectId] = []
    if items:
        now = datetime.now(tz=UTC)
        docs = [
            {
                "owner_id": owner_id,
                "document_id": doc_oid,
                "extraction_id": ObjectId(ext_id) if ext_id and ObjectId.is_valid(ext_id) else None,
                "rule_code": issue.rule_code,
                "severity": issue.severity,
                "field": issue.field,
                "expected": issue.expected,
                "actual": issue.actual,
                "delta": issue.delta,
                "candidate_doc_ids": issue.candidate_doc_ids,
                "message": issue.message,
                "auto_review": issue.auto_review,
                "resolution_status": "OPEN",
                "resolved_by": None,
                "resolution_reason": None,
                "created_at": now,
                "resolved_at": None,
            }
            for ext_id, issue in items
        ]
        inserted = await coll.insert_many(docs)
        keep_ids = list(inserted.inserted_ids)

    prune_query: dict[str, Any] = {
        "owner_id": owner_id,
        "document_id": doc_oid,
        "resolution_status": "OPEN",
        "rule_code": {"$in": _CROSS_VERIFY_RULE_CODES},
        "candidate_doc_ids": counterpart_doc_id,
    }
    if keep_ids:
        prune_query["_id"] = {"$nin": keep_ids}
    await coll.delete_many(prune_query)
