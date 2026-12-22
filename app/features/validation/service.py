"""Task 3 validation service: validate, edit + re-validate, resolve, and cross-verify."""

import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from arq.connections import ArqRedis
from bson import ObjectId
from redis.asyncio import Redis

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.documents.repository import DocumentRepository
from app.features.search.cache import bump_owner_cache_version
from app.features.validation.cross_verifier import reconcile_extractions
from app.features.validation.cross_verify_loader import (
    derive_doc_review_state,
    load_records_for_cross_verify,
)
from app.features.validation.editor_utils import apply_effective_changes
from app.features.validation.engine import run_validation_engine
from app.features.validation.repository import ValidationRepository
from app.features.validation.schemas import (
    CrossVerifyRequest,
    CrossVerifyResultDTO,
    ExtractionEditRequest,
    ExtractionEditResponse,
    ResolveErrorRequest,
    ReviewStatus,
    ValidationReport,
)
from app.features.validation.serializer import serialize_bson
from app.shared.normalization import parse_decimal_money

logger = logging.getLogger(__name__)


class ValidationServiceError(Exception):
    def __init__(self, status_code: int, error_code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


class ValidationService:
    def __init__(
        self,
        doc_repo: DocumentRepository,
        val_repo: ValidationRepository,
        settings: Settings,
        *,
        arq_pool: ArqRedis | None = None,
        redis: Redis | None = None,
    ) -> None:
        self._doc_repo = doc_repo
        self._val_repo = val_repo
        self._settings = settings
        self._arq_pool = arq_pool
        self._redis = redis

    async def _schedule_search_reindex(self, owner_id: str, document_id: str) -> None:
        await bump_owner_cache_version(self._redis, owner_id)
        if self._arq_pool is None:
            return
        try:
            await self._arq_pool.enqueue_job("index_document_search_job", document_id)
        except Exception as exc:
            logger.warning("Failed to enqueue search re-index for %s: %s", document_id, exc)

    def _tolerance(self, raw: str | None = None) -> Decimal:
        val = parse_decimal_money(raw or self._settings.math_rounding_tolerance)
        return val if val is not None and val >= Decimal("0") else Decimal("0.02")

    def _high_value_threshold(self) -> Decimal | None:
        val = parse_decimal_money(self._settings.high_value_review_threshold)
        return val if val is not None and val > Decimal("0") else None

    async def _sync_document_review_state(self, owner_id: str, document_id: str) -> None:
        extractions = await self._val_repo.list_extractions_for_doc(owner_id, document_id)
        doc_status, needs_review = derive_doc_review_state(extractions)
        await self._doc_repo.update_document(
            document_id,
            {"review_status": doc_status, "needs_review": needs_review},
        )

    async def validate_extraction(
        self,
        *,
        owner_id: str,
        doc: dict[str, Any],
        extraction: dict[str, Any],
    ) -> ValidationReport:
        document_id = str(doc["_id"])
        extraction_id = str(extraction["_id"])
        eff = extraction.get("effective_data") or {}
        candidates = await self._val_repo.find_duplicate_candidates(
            owner_id=owner_id,
            exclude_extraction_id=extraction_id,
            norm_supplier=eff.get("normalized_supplier_name"),
            norm_invoice_no=eff.get("normalized_invoice_number"),
            iso_date=eff.get("invoice_date"),
            date_window_days=self._settings.duplicate_date_window_days,
        )
        report = run_validation_engine(
            document_id=document_id,
            extraction=extraction,
            sha256_duplicate_doc_id=doc.get("duplicate_of_document_id"),
            duplicate_candidates=candidates,
            tolerance=self._tolerance(),
            future_date_grace_days=self._settings.future_date_grace_days,
            high_value_threshold=self._high_value_threshold(),
            date_window_days=self._settings.duplicate_date_window_days,
        )
        await self._val_repo.replace_open_errors(
            owner_id=owner_id,
            document_id=document_id,
            extraction_id=extraction_id,
            issues=report.issues,
        )
        await self._val_repo.update_extraction_effective(
            extraction_id,
            {
                "review_status": report.review_status,
                "needs_review": report.needs_review,
            },
        )
        return report

    async def validate_document(self, owner_id: str, document_id: str) -> list[ValidationReport]:
        doc = await self._doc_repo.find_document(document_id, owner_id=owner_id)
        if doc is None:
            raise ValidationServiceError(404, ErrorCode.DOCUMENT_NOT_FOUND, "Document not found.")
        extractions = await self._val_repo.list_extractions_for_doc(owner_id, document_id)
        reports: list[ValidationReport] = []
        for ext in extractions:
            report = await self.validate_extraction(owner_id=owner_id, doc=doc, extraction=ext)
            reports.append(report)
        if reports:
            any_review = any(r.needs_review for r in reports)
            doc_review_status = "needs_review" if any_review else "verified"
            await self._doc_repo.update_document(
                document_id,
                {"review_status": doc_review_status, "needs_review": any_review},
            )
        return reports

    async def edit_extraction(
        self,
        *,
        owner_id: str,
        edited_by: str,
        document_id: str,
        extraction_id: str,
        payload: ExtractionEditRequest,
        expected_version: int | None = None,
    ) -> ExtractionEditResponse:
        doc = await self._doc_repo.find_document(document_id, owner_id=owner_id)
        if doc is None:
            raise ValidationServiceError(404, ErrorCode.DOCUMENT_NOT_FOUND, "Document not found.")
        ext = await self._val_repo.find_extraction(owner_id, document_id, extraction_id)
        if ext is None:
            raise ValidationServiceError(
                404, ErrorCode.EXTRACTION_NOT_FOUND, "Extraction record not found."
            )
        target_version = expected_version if expected_version is not None else payload.version
        updated_eff, diffs = apply_effective_changes(
            ext.get("effective_data") or {}, payload.changes
        )
        ext_updates: dict[str, Any] = {"effective_data": updated_eff}
        if "document_type" in payload.changes:
            ext_updates["document_type"] = updated_eff.get("document_type")
        updated_doc = await self._val_repo.compare_and_update_extraction(
            extraction_id, ext_updates, expected_version=target_version
        )
        if updated_doc is None:
            raise ValidationServiceError(
                409,
                ErrorCode.VERSION_CONFLICT,
                "Extraction was modified by another request. Reload and retry.",
            )
        new_version = int(updated_doc.get("version", 1))
        now = datetime.now(tz=UTC)
        revisions = [
            {
                "owner_id": owner_id,
                "document_id": ObjectId(document_id),
                "extraction_id": ObjectId(extraction_id),
                "field_path": path,
                "old_value": str(old) if old is not None else None,
                "new_value": str(new) if new is not None else None,
                "edited_by": edited_by,
                "reason": payload.reason,
                "created_at": now,
            }
            for path, old, new in diffs
        ]
        await self._val_repo.append_revisions(revisions)
        if "document_type" in payload.changes:
            ext["document_type"] = updated_eff.get("document_type")
        ext["effective_data"] = updated_eff
        report = await self.validate_extraction(owner_id=owner_id, doc=doc, extraction=ext)
        await self._sync_document_review_state(owner_id, document_id)
        await self._schedule_search_reindex(owner_id, document_id)
        serialized_eff: dict[str, Any] = serialize_bson(updated_eff)
        return ExtractionEditResponse(
            extraction_id=extraction_id,
            version=new_version,
            revisions_created=len(revisions),
            review_status=report.review_status,
            needs_review=report.needs_review,
            remaining_errors=report.error_count,
            remaining_warnings=report.warning_count,
            effective_data=serialized_eff,
        )

    async def resolve_validation_error(
        self,
        *,
        owner_id: str,
        resolved_by: str,
        document_id: str,
        error_id: str,
        payload: ResolveErrorRequest,
    ) -> dict[str, Any]:
        updated = await self._val_repo.resolve_error(
            owner_id=owner_id,
            error_id=error_id,
            action=payload.action,
            resolved_by=resolved_by,
            reason=payload.reason,
        )
        if updated is None:
            raise ValidationServiceError(
                404, ErrorCode.VALIDATION_ERROR_NOT_FOUND, "Validation error not found."
            )
        ext_id = updated.get("extraction_id")
        if ext_id:
            blocking_open, _ = await self._val_repo.count_open_errors_for_extraction(
                owner_id, ext_id
            )
            if blocking_open == 0:
                status_val: ReviewStatus = "resolved"
                await self._val_repo.update_extraction_effective(
                    ext_id, {"review_status": status_val, "needs_review": False}
                )
        await self._sync_document_review_state(owner_id, document_id)
        await self._schedule_search_reindex(owner_id, document_id)
        return updated

    async def cross_verify(
        self, owner_id: str, payload: CrossVerifyRequest
    ) -> CrossVerifyResultDTO:
        src_doc = await self._doc_repo.find_document(payload.source_document_id, owner_id=owner_id)
        tgt_doc = await self._doc_repo.find_document(payload.target_document_id, owner_id=owner_id)
        if src_doc is None or tgt_doc is None:
            raise ValidationServiceError(
                404, ErrorCode.DOCUMENT_NOT_FOUND, "Source or target document not found."
            )
        src_records = await load_records_for_cross_verify(
            owner_id=owner_id, doc=src_doc, doc_repo=self._doc_repo, val_repo=self._val_repo
        )
        tgt_records = await load_records_for_cross_verify(
            owner_id=owner_id, doc=tgt_doc, doc_repo=self._doc_repo, val_repo=self._val_repo
        )
        tol = self._tolerance(payload.tolerance)
        status_val, score, counts, pairs = reconcile_extractions(
            src_records, tgt_records, tolerance=tol
        )
        saved = await self._val_repo.save_cross_verification(
            {
                "owner_id": owner_id,
                "mode": payload.mode,
                "source_document_id": payload.source_document_id,
                "target_document_id": payload.target_document_id,
                "status": status_val,
                "tolerance": f"{tol:.2f}",
                "match_score": f"{score:.4f}",
                "summary": counts,
                "pairs": [p.model_dump() for p in pairs],
            }
        )
        return CrossVerifyResultDTO(**saved)
