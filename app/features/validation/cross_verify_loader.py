"""Concurrent cross-verify record loader and document review-state aggregator."""

import asyncio
import math
from typing import Any

from app.core.database import MongoDatabaseType
from app.features.documents.repository import DocumentRepository
from app.features.extraction.spreadsheet_mapper import (
    map_columns_deterministic,
    row_to_effective_data,
)
from app.features.validation.cross_verify_repo import list_extractions_projected
from app.features.validation.repository import ValidationRepository


def derive_doc_review_state(extractions: list[dict[str, Any]]) -> tuple[str, bool]:
    if not extractions:
        return "verified", False
    statuses = [str(e.get("review_status") or "verified") for e in extractions]
    any_review = any(bool(e.get("needs_review")) for e in extractions)
    if any_review or "needs_review" in statuses:
        return "needs_review", True
    if all(s == "skipped_non_invoice" for s in statuses):
        return "skipped_non_invoice", False
    if "resolved" in statuses:
        return "resolved", False
    return "verified", False


async def _load_sheet_records(
    doc_id: str,
    sheet: dict[str, Any],
    doc_repo: DocumentRepository,
    page_size: int,
) -> list[dict[str, Any]]:
    sheet_idx = int(sheet["sheet_index"])
    mapping = map_columns_deterministic(list(sheet.get("columns") or []))
    first_rows, total = await doc_repo.list_sheet_rows_paginated(
        doc_id, sheet_idx, page=1, page_size=page_size
    )
    all_rows = list(first_rows)
    total_pages = math.ceil(total / page_size) if total > page_size else 1
    if total_pages > 1:
        rest = await asyncio.gather(
            *[
                doc_repo.list_sheet_rows_paginated(doc_id, sheet_idx, page=p, page_size=page_size)
                for p in range(2, total_pages + 1)
            ]
        )
        for rows_chunk, _ in rest:
            all_rows.extend(rows_chunk)

    mapped: list[dict[str, Any]] = []
    for row in all_rows:
        _, eff = row_to_effective_data(dict(row.get("data") or {}), mapping)
        row_num = row.get("row_number")
        mapped.append(
            {
                "extraction_id": f"sheet:{sheet_idx}:row:{row_num}",
                "document_type": "invoice",
                "effective_data": eff,
            }
        )
    return mapped


async def load_records_for_cross_verify(
    *,
    owner_id: str,
    doc: dict[str, Any],
    doc_repo: DocumentRepository,
    val_repo: ValidationRepository,
    database: MongoDatabaseType | None = None,
    page_size: int = 500,
) -> list[dict[str, Any]]:
    doc_id = str(doc["_id"])
    if database is not None:
        existing = await list_extractions_projected(database, owner_id, doc_id)
    else:
        existing = await val_repo.list_extractions_for_doc(owner_id, doc_id)
    if existing:
        return existing
    if doc.get("file_kind") not in ("xlsx", "xls", "csv"):
        return []
    sheets = await doc_repo.list_sheets(doc_id)
    completed = [s for s in sheets if s.get("status") == "completed"]
    if not completed:
        return []
    chunks = await asyncio.gather(
        *[_load_sheet_records(doc_id, s, doc_repo, page_size) for s in completed]
    )
    return [row for chunk in chunks for row in chunk]
