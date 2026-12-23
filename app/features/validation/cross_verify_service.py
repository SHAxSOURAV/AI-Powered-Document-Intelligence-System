"""Async orchestration and strict mode validation for cross-verification."""

import asyncio
from decimal import Decimal
from typing import Any

from app.core.database import MongoDatabaseType
from app.core.error_codes import ErrorCode
from app.features.documents.repository import DocumentRepository
from app.features.validation.cross_verifier import reconcile_extractions
from app.features.validation.cross_verify_issues import build_cross_verify_validation_issues
from app.features.validation.cross_verify_loader import load_records_for_cross_verify
from app.features.validation.cross_verify_repo import (
    SHEET_KINDS,
    find_documents_pair,
    replace_cross_verify_errors,
)
from app.features.validation.repository import ValidationRepository
from app.features.validation.schemas import (
    CrossVerifyMode,
    CrossVerifyRequest,
    CrossVerifyResultDTO,
)

DOC_KINDS = frozenset({"pdf", "image"})
_MODE_ALLOWED_KINDS: dict[CrossVerifyMode, tuple[frozenset[str], frozenset[str], str]] = {
    "PDF_TO_PDF": (
        frozenset({"pdf"}),
        frozenset({"pdf"}),
        "PDF vs PDF requires both files to be PDF documents.",
    ),
    "PDF_TO_EXCEL": (
        frozenset({"pdf"}),
        SHEET_KINDS,
        "PDF vs Sheet requires a PDF source and a spreadsheet target.",
    ),
    "DOC_TO_DOC": (
        DOC_KINDS,
        DOC_KINDS,
        "Doc vs Doc requires both files to be PDF or image documents.",
    ),
    "DOC_TO_SHEET": (
        DOC_KINDS,
        SHEET_KINDS,
        "Doc vs Sheet requires a PDF or image source and a spreadsheet target.",
    ),
}


def validate_mode_file_kinds(mode: CrossVerifyMode, src_kind: str, tgt_kind: str) -> str | None:
    src_allowed, tgt_allowed, message = _MODE_ALLOWED_KINDS[mode]
    if src_kind not in src_allowed or tgt_kind not in tgt_allowed:
        return message
    return None


async def execute_cross_verify(
    *,
    owner_id: str,
    payload: CrossVerifyRequest,
    tolerance: Decimal,
    doc_repo: DocumentRepository,
    val_repo: ValidationRepository,
    database: MongoDatabaseType | None,
    error_cls: type[Exception],
) -> CrossVerifyResultDTO:
    if payload.source_document_id == payload.target_document_id:
        raise error_cls(
            400, ErrorCode.BAD_REQUEST, "Source and target documents must be different."
        )

    if database is not None:
        src_doc, tgt_doc = await find_documents_pair(
            database, owner_id, payload.source_document_id, payload.target_document_id
        )
    else:
        src_doc, tgt_doc = await asyncio.gather(
            doc_repo.find_document(payload.source_document_id, owner_id=owner_id),
            doc_repo.find_document(payload.target_document_id, owner_id=owner_id),
        )
    if src_doc is None or tgt_doc is None:
        raise error_cls(404, ErrorCode.DOCUMENT_NOT_FOUND, "Source or target document not found.")

    mode_err = validate_mode_file_kinds(
        payload.mode, str(src_doc.get("file_kind") or ""), str(tgt_doc.get("file_kind") or "")
    )
    if mode_err is not None:
        raise error_cls(400, ErrorCode.BAD_REQUEST, mode_err)

    src_records, tgt_records = await asyncio.gather(
        load_records_for_cross_verify(
            owner_id=owner_id,
            doc=src_doc,
            doc_repo=doc_repo,
            val_repo=val_repo,
            database=database,
        ),
        load_records_for_cross_verify(
            owner_id=owner_id,
            doc=tgt_doc,
            doc_repo=doc_repo,
            val_repo=val_repo,
            database=database,
        ),
    )

    compare_missing_lines = payload.mode in ("PDF_TO_PDF", "DOC_TO_DOC")
    status_val, score, counts, pairs = reconcile_extractions(
        src_records,
        tgt_records,
        tolerance=tolerance,
        compare_missing_lines=compare_missing_lines,
    )

    persist_tasks: list[Any] = [
        val_repo.save_cross_verification(
            {
                "owner_id": owner_id,
                "mode": payload.mode,
                "source_document_id": payload.source_document_id,
                "target_document_id": payload.target_document_id,
                "status": status_val,
                "tolerance": f"{tolerance:.2f}",
                "match_score": f"{score:.4f}",
                "summary": counts,
                "pairs": [p.model_dump() for p in pairs],
            }
        )
    ]
    if database is not None:
        src_issues = build_cross_verify_validation_issues(
            pairs, counterpart_doc_id=payload.target_document_id, side="source"
        )
        tgt_issues = build_cross_verify_validation_issues(
            pairs, counterpart_doc_id=payload.source_document_id, side="target"
        )
        persist_tasks.append(
            replace_cross_verify_errors(
                database,
                owner_id=owner_id,
                document_id=payload.source_document_id,
                counterpart_doc_id=payload.target_document_id,
                items=src_issues,
            )
        )
        persist_tasks.append(
            replace_cross_verify_errors(
                database,
                owner_id=owner_id,
                document_id=payload.target_document_id,
                counterpart_doc_id=payload.source_document_id,
                items=tgt_issues,
            )
        )

    results = await asyncio.gather(*persist_tasks)
    saved: dict[str, Any] = results[0]
    return CrossVerifyResultDTO(**saved)
