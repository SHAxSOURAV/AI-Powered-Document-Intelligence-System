"""Deterministic evidence grounding verifier and composite confidence scorer."""

import re
from typing import Any

from app.core.error_codes import ErrorCode
from app.features.extraction.schemas import InvoiceExtractionOutput

CRITICAL_FIELDS = frozenset({"invoice_number", "total"})


def _normalize_for_match(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def verify_evidences(
    output: InvoiceExtractionOutput,
    page_texts: dict[int, str],
    page_ocr_confidences: dict[int, float | None],
) -> tuple[list[dict[str, Any]], float, bool, list[dict[str, Any]]]:
    """Verify verbatim source_quote substrings against Task 1 page text.

    Returns (grounding_results, composite_confidence, should_escalate, warnings).
    """
    warnings: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []

    valid_ocr_scores = [c for c in page_ocr_confidences.values() if c is not None]
    ocr_score = sum(valid_ocr_scores) / len(valid_ocr_scores) if valid_ocr_scores else 1.0

    if output.document_type == "non_invoice":
        return results, round(ocr_score, 4), False, warnings

    norm_pages = {pnum: _normalize_for_match(txt) for pnum, txt in page_texts.items()}
    critical_ungrounded = False
    match_scores: list[float] = []

    for ev in output.evidences:
        quote = ev.source_quote.strip()
        raw_page = page_texts.get(ev.page_number, "")
        norm_page = norm_pages.get(ev.page_number, "")
        norm_quote = _normalize_for_match(quote)

        if quote and quote in raw_page:
            status = "exact"
            score = 1.0
        elif norm_quote and norm_quote in norm_page:
            status = "normalized"
            score = 0.85
        elif norm_quote and any(norm_quote in txt for txt in norm_pages.values()):
            status = "normalized"
            score = 0.7
        else:
            status = "missing"
            score = 0.0
            if ev.field_name in CRITICAL_FIELDS:
                critical_ungrounded = True
            warnings.append(
                {
                    "code": ErrorCode.GROUNDING_MISMATCH.value,
                    "field_name": ev.field_name,
                    "page_number": ev.page_number,
                    "source_quote": quote[:120],
                }
            )
        match_scores.append(score)
        results.append(
            {
                "field_name": ev.field_name,
                "page_number": ev.page_number,
                "source_quote": quote,
                "match_status": status,
                "score": score,
            }
        )

    evidence_fields = {ev.field_name for ev in output.evidences}
    for req_field in CRITICAL_FIELDS:
        if getattr(output, req_field, None) and req_field not in evidence_fields:
            critical_ungrounded = True
            warnings.append(
                {
                    "code": ErrorCode.GROUNDING_MISMATCH.value,
                    "field_name": req_field,
                    "reason": "missing_evidence_quote",
                }
            )

    grounding_score = sum(match_scores) / len(match_scores) if match_scores else 0.5
    composite = round((0.45 * ocr_score) + (0.55 * grounding_score), 4)
    return results, composite, critical_ungrounded, warnings
