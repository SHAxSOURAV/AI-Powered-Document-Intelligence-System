"""3-layer duplicate detector: SHA-256, exact business key, and RapidFuzz weighted scorer."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler

from app.core.error_codes import ErrorCode
from app.features.validation.schemas import ValidationIssue
from app.shared.normalization import (
    normalize_invoice_number,
    normalize_supplier_name,
    strip_invoice_for_fuzzy,
    to_decimal,
)

HIGH_DUPLICATE_SCORE = 0.90
REVIEW_DUPLICATE_SCORE = 0.75


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.strptime(raw.strip()[:10], "%Y-%m-%d")
    except ValueError:
        return None


def compute_fuzzy_duplicate_score(
    current: dict[str, Any],
    candidate: dict[str, Any],
    *,
    tolerance: Decimal = Decimal("0.02"),
    date_window_days: int = 14,
) -> float:
    """Weighted score in [0, 1] using RapidFuzz token_sort_ratio + JaroWinkler."""
    cur_sup = current.get("normalized_supplier_name") or normalize_supplier_name(
        current.get("supplier_name")
    )
    cand_sup = candidate.get("normalized_supplier_name") or normalize_supplier_name(
        candidate.get("supplier_name")
    )
    cur_inv = strip_invoice_for_fuzzy(current.get("invoice_number"))
    cand_inv = strip_invoice_for_fuzzy(candidate.get("invoice_number"))

    if not cur_sup or not cand_sup or not cur_inv or not cand_inv:
        return 0.0

    sup_score = fuzz.token_sort_ratio(cur_sup, cand_sup, score_cutoff=60.0) / 100.0
    inv_score = float(JaroWinkler.normalized_similarity(cur_inv, cand_inv, score_cutoff=0.6))
    if sup_score == 0.0 or inv_score == 0.0:
        return 0.0

    cur_total = to_decimal(current.get("total"))
    cand_total = to_decimal(candidate.get("total"))
    amt_score = 0.0
    if cur_total is not None and cand_total is not None:
        diff = abs(cur_total - cand_total)
        denom = max(abs(cur_total), Decimal("1"))
        if diff <= tolerance:
            amt_score = 1.0
        elif (diff / denom) <= Decimal("0.01"):
            amt_score = 0.7

    date_score = 0.0
    cur_dt = _parse_iso(current.get("invoice_date"))
    cand_dt = _parse_iso(candidate.get("invoice_date"))
    if cur_dt is not None and cand_dt is not None and date_window_days > 0:
        days_apart = abs((cur_dt - cand_dt).days)
        if days_apart <= date_window_days:
            date_score = max(0.0, 1.0 - (days_apart / date_window_days))

    total_score = (
        (0.35 * sup_score) + (0.35 * inv_score) + (0.20 * amt_score) + (0.10 * date_score)
    )
    return round(total_score, 4)


def evaluate_duplicates(
    *,
    document_id: str,
    extraction_id: str,
    document_type: str,
    effective_data: dict[str, Any],
    sha256_duplicate_doc_id: str | None,
    candidates: list[dict[str, Any]],
    tolerance: Decimal = Decimal("0.02"),
    date_window_days: int = 14,
) -> list[ValidationIssue]:
    """Evaluate Layer 1 (SHA-256), Layer 2 (exact key), and Layer 3 (RapidFuzz)."""
    issues: list[ValidationIssue] = []

    if sha256_duplicate_doc_id:
        issues.append(
            ValidationIssue(
                rule_code=ErrorCode.DUPLICATE_FILE_HASH.value,
                severity="ERROR",
                field="sha256_hash",
                expected="unique file hash",
                actual="duplicate file hash",
                candidate_doc_ids=[sha256_duplicate_doc_id],
                message="Exact same file bytes already uploaded.",
                auto_review=True,
            )
        )

    cur_sup = effective_data.get("normalized_supplier_name") or normalize_supplier_name(
        effective_data.get("supplier_name")
    )
    cur_inv = effective_data.get("normalized_invoice_number") or normalize_invoice_number(
        effective_data.get("invoice_number")
    )
    cur_curr = effective_data.get("currency")
    cur_total = to_decimal(effective_data.get("total"))
    exact_match_ids: list[str] = []
    conflict_ids: list[str] = []
    fuzzy_ids: list[str] = []
    best_fuzzy = 0.0

    for cand in candidates:
        cand_ext_id = str(cand.get("_id") or cand.get("extraction_id") or "")
        cand_doc_id = str(cand.get("document_id") or "")
        if cand_ext_id == extraction_id or not cand_doc_id:
            continue
        if cand.get("document_type") != document_type:
            continue
        cand_eff = cand.get("effective_data") or {}
        cand_sup = cand_eff.get("normalized_supplier_name") or normalize_supplier_name(
            cand_eff.get("supplier_name")
        )
        cand_inv = cand_eff.get("normalized_invoice_number") or normalize_invoice_number(
            cand_eff.get("invoice_number")
        )

        if cur_sup and cur_inv and cand_sup == cur_sup and cand_inv == cur_inv:
            cand_curr = cand_eff.get("currency")
            cand_total = to_decimal(cand_eff.get("total"))
            same_curr = (cur_curr == cand_curr) or not (cur_curr and cand_curr)
            same_amt = (
                cur_total is not None
                and cand_total is not None
                and abs(cur_total - cand_total) <= tolerance
            )
            if same_curr and same_amt:
                if cand_doc_id not in exact_match_ids:
                    exact_match_ids.append(cand_doc_id)
            else:
                if cand_doc_id not in conflict_ids:
                    conflict_ids.append(cand_doc_id)
            continue

        score = compute_fuzzy_duplicate_score(
            effective_data, cand_eff, tolerance=tolerance, date_window_days=date_window_days
        )
        if score >= REVIEW_DUPLICATE_SCORE and cand_doc_id != document_id:
            best_fuzzy = max(best_fuzzy, score)
            if cand_doc_id not in fuzzy_ids:
                fuzzy_ids.append(cand_doc_id)

    if exact_match_ids:
        issues.append(
            ValidationIssue(
                rule_code=ErrorCode.DUPLICATE_INVOICE.value,
                severity="ERROR",
                field="invoice_number",
                expected="unique supplier + invoice_number",
                actual=str(effective_data.get("invoice_number")),
                candidate_doc_ids=exact_match_ids[:10],
                message="Exact business-key duplicate invoice detected.",
                auto_review=True,
            )
        )
    if conflict_ids:
        issues.append(
            ValidationIssue(
                rule_code=ErrorCode.DUPLICATE_CONFLICT.value,
                severity="ERROR",
                field="total",
                expected="consistent amount and currency",
                actual=str(cur_total) if cur_total is not None else "null",
                candidate_doc_ids=conflict_ids[:10],
                message="Same supplier and invoice number found with different amount or currency.",
                auto_review=True,
            )
        )
    if fuzzy_ids and not exact_match_ids:
        severity_val: Literal["ERROR", "WARNING"] = (
            "ERROR" if best_fuzzy >= HIGH_DUPLICATE_SCORE else "WARNING"
        )
        issues.append(
            ValidationIssue(
                rule_code=ErrorCode.DUPLICATE_INVOICE_SUSPECTED.value,
                severity=severity_val,
                field="invoice_number",
                expected="unique invoice",
                actual=f"score={best_fuzzy:.2f}",
                candidate_doc_ids=fuzzy_ids[:10],
                message=f"Near-duplicate invoice candidate detected (score {best_fuzzy:.2f}).",
                auto_review=True,
            )
        )
    return issues
