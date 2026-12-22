"""Pure single-pass validation engine collecting all issues in priority order."""

from decimal import Decimal
from typing import Any

from app.core.error_codes import ErrorCode
from app.features.validation.completeness_rules import check_completeness_and_sanity
from app.features.validation.duplicate_detector import evaluate_duplicates
from app.features.validation.math_rules import check_financial_math
from app.features.validation.schemas import ReviewStatus, ValidationIssue, ValidationReport


def _collect_upstream_quality_issues(extraction: dict[str, Any]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for warn in extraction.get("warnings") or []:
        code = str(warn.get("code") or "")
        if code == ErrorCode.AMBIGUOUS_DATE_FORMAT.value:
            issues.append(
                ValidationIssue(
                    rule_code=ErrorCode.AMBIGUOUS_DATE_FORMAT.value,
                    severity="WARNING",
                    field="invoice_date",
                    actual=str(warn.get("raw_date") or ""),
                    message=f"Ambiguous date format '{warn.get('raw_date')}'.",
                    auto_review=True,
                )
            )
        elif code == ErrorCode.GROUNDING_MISMATCH.value:
            field_name = str(warn.get("field_name") or "")
            is_critical = field_name in ("invoice_number", "total")
            issues.append(
                ValidationIssue(
                    rule_code=ErrorCode.GROUNDING_MISMATCH.value,
                    severity="ERROR" if is_critical else "WARNING",
                    field=field_name or None,
                    actual=str(warn.get("source_quote") or ""),
                    message=f"Source quote for '{field_name}' not verified in page text.",
                    auto_review=True,
                )
            )
    conf = extraction.get("composite_confidence")
    if conf is not None and float(conf) < 0.72:
        issues.append(
            ValidationIssue(
                rule_code=ErrorCode.LOW_OCR_CONFIDENCE.value,
                severity="WARNING",
                field=None,
                actual=f"{float(conf):.2f}",
                message=f"Low upstream extraction confidence ({float(conf):.2f}).",
                auto_review=True,
            )
        )
    return issues


def run_validation_engine(
    *,
    document_id: str,
    extraction: dict[str, Any],
    sha256_duplicate_doc_id: str | None = None,
    duplicate_candidates: list[dict[str, Any]] | None = None,
    tolerance: Decimal = Decimal("0.02"),
    future_date_grace_days: int = 1,
    high_value_threshold: Decimal | None = None,
    date_window_days: int = 14,
) -> ValidationReport:
    """Execute all deterministic checks in one pass and derive final review_status."""
    ext_id = str(extraction.get("_id") or extraction.get("extraction_id") or "")
    doc_type = str(extraction.get("document_type") or "invoice")
    effective = extraction.get("effective_data") or {}

    if doc_type == "non_invoice":
        return ValidationReport(
            document_id=document_id,
            extraction_id=ext_id,
            review_status="skipped_non_invoice",
            needs_review=False,
            error_count=0,
            warning_count=0,
            issues=[],
        )

    issues: list[ValidationIssue] = []
    issues.extend(
        check_completeness_and_sanity(
            effective,
            document_type=doc_type,
            future_date_grace_days=future_date_grace_days,
            high_value_threshold=high_value_threshold,
        )
    )
    issues.extend(check_financial_math(effective, document_type=doc_type, tolerance=tolerance))
    issues.extend(_collect_upstream_quality_issues(extraction))
    issues.extend(
        evaluate_duplicates(
            document_id=document_id,
            extraction_id=ext_id,
            document_type=doc_type,
            effective_data=effective,
            sha256_duplicate_doc_id=sha256_duplicate_doc_id,
            candidates=duplicate_candidates or [],
            tolerance=tolerance,
            date_window_days=date_window_days,
        )
    )

    error_count = sum(1 for item in issues if item.severity == "ERROR")
    warning_count = sum(1 for item in issues if item.severity == "WARNING")
    needs_review = any(item.severity == "ERROR" or item.auto_review for item in issues)
    status: ReviewStatus = "needs_review" if needs_review else "verified"
    return ValidationReport(
        document_id=document_id,
        extraction_id=ext_id,
        review_status=status,
        needs_review=needs_review,
        error_count=error_count,
        warning_count=warning_count,
        issues=issues,
    )
