"""Paginated cross-verify record loader and document review-state aggregator."""

from typing import Any

from app.features.documents.repository import DocumentRepository
from app.features.extraction.spreadsheet_mapper import (
    map_columns_deterministic,
    row_to_effective_data,
)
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


async def load_records_for_cross_verify(
    *,
    owner_id: str,
    doc: dict[str, Any],
    doc_repo: DocumentRepository,
    val_repo: ValidationRepository,
    page_size: int = 500,
) -> list[dict[str, Any]]:
    doc_id = str(doc["_id"])
    existing = await val_repo.list_extractions_for_doc(owner_id, doc_id)
    if existing:
        return existing
    if doc.get("file_kind") not in ("xlsx", "xls", "csv"):
        return []
    mapped: list[dict[str, Any]] = []
    sheets = await doc_repo.list_sheets(doc_id)
    for sheet in sheets:
        if sheet.get("status") != "completed":
            continue
        sheet_idx = int(sheet["sheet_index"])
        mapping = map_columns_deterministic(list(sheet.get("columns") or []))
        page = 1
        while True:
            rows, total = await doc_repo.list_sheet_rows_paginated(
                doc_id, sheet_idx, page=page, page_size=page_size
            )
            if not rows:
                break
            for row in rows:
                _, eff = row_to_effective_data(dict(row.get("data") or {}), mapping)
                row_num = row.get("row_number")
                mapped.append(
                    {
                        "extraction_id": f"sheet:{sheet_idx}:row:{row_num}",
                        "document_type": "invoice",
                        "effective_data": eff,
                    }
                )
            if (page * page_size) >= total:
                break
            page += 1
    return mapped
