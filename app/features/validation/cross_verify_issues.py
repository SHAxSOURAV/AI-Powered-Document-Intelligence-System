"""Converts cross-verification discrepancies into structured ValidationIssue records."""

from app.core.error_codes import ErrorCode
from app.features.validation.schemas import CrossVerifyPairDTO, ValidationIssue


def build_cross_verify_validation_issues(
    pairs: list[CrossVerifyPairDTO],
    *,
    counterpart_doc_id: str,
    side: str,
) -> list[tuple[str | None, ValidationIssue]]:
    """Build (extraction_id, ValidationIssue) entries for source or target document."""
    out: list[tuple[str | None, ValidationIssue]] = []
    for pair in pairs:
        ext_id = pair.source_extraction_id if side == "source" else pair.target_extraction_id
        if pair.outcome == "MISSING_IN_TARGET" and side == "source":
            out.append(
                (
                    ext_id,
                    ValidationIssue(
                        rule_code=ErrorCode.MISSING_COUNTERPART.value,
                        severity="ERROR",
                        field="invoice_number",
                        actual=pair.pair_key,
                        candidate_doc_ids=[counterpart_doc_id],
                        message=f"No matching counterpart found in target for {pair.pair_key}.",
                        auto_review=True,
                    ),
                )
            )
        elif pair.outcome == "MISSING_IN_SOURCE" and side == "target":
            out.append(
                (
                    ext_id,
                    ValidationIssue(
                        rule_code=ErrorCode.MISSING_COUNTERPART.value,
                        severity="ERROR",
                        field="invoice_number",
                        actual=pair.pair_key,
                        candidate_doc_ids=[counterpart_doc_id],
                        message=f"No matching counterpart found in source for {pair.pair_key}.",
                        auto_review=True,
                    ),
                )
            )
        elif pair.outcome == "AMBIGUOUS_MATCH" and side == "source":
            out.append(
                (
                    ext_id,
                    ValidationIssue(
                        rule_code=ErrorCode.AMBIGUOUS_MATCH.value,
                        severity="WARNING",
                        field="invoice_number",
                        actual=pair.pair_key,
                        candidate_doc_ids=[counterpart_doc_id],
                        message=f"Multiple candidate matches found for {pair.pair_key}.",
                        auto_review=True,
                    ),
                )
            )
        elif pair.outcome == "MISMATCH":
            for diff in pair.field_diffs:
                if diff.status == "MISMATCH":
                    expected = diff.target_value if side == "source" else diff.source_value
                    actual = diff.source_value if side == "source" else diff.target_value
                    out.append(
                        (
                            ext_id,
                            ValidationIssue(
                                rule_code=ErrorCode.CROSS_VERIFY_MISMATCH.value,
                                severity="ERROR",
                                field=diff.field,
                                expected=expected,
                                actual=actual,
                                delta=diff.delta,
                                candidate_doc_ids=[counterpart_doc_id],
                                message=f"Cross-verify mismatch on {diff.field}.",
                                auto_review=True,
                            ),
                        )
                    )
                elif diff.status == "MISSING":
                    expected = diff.target_value if side == "source" else diff.source_value
                    actual = diff.source_value if side == "source" else diff.target_value
                    out.append(
                        (
                            ext_id,
                            ValidationIssue(
                                rule_code=ErrorCode.CROSS_VERIFY_MISSING_FIELD.value,
                                severity="WARNING",
                                field=diff.field,
                                expected=expected,
                                actual=actual,
                                candidate_doc_ids=[counterpart_doc_id],
                                message=f"Field {diff.field} missing on one side of cross-verify.",
                                auto_review=True,
                            ),
                        )
                    )
    return out
