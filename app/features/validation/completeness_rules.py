"""Completeness, date bounds, currency, and sign-sanity validation rules."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from rapidfuzz import fuzz

from app.core.error_codes import ErrorCode
from app.features.validation.schemas import ValidationIssue
from app.shared.normalization import (
    is_valid_iso_currency,
    normalize_date,
    normalize_supplier_name,
    to_decimal,
)

_REQUIRED_ERROR_FIELDS = ("invoice_number", "supplier_name", "total")
_RECOMMENDED_WARNING_FIELDS = ("invoice_date", "currency")


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def check_completeness_and_sanity(
    effective_data: dict[str, Any],
    *,
    document_type: str,
    future_date_grace_days: int = 1,
    high_value_threshold: Decimal | None = None,
    today: datetime | None = None,
) -> list[ValidationIssue]:
    """Check required fields, ISO currency, date sanity, and credit-note sign rules."""
    issues: list[ValidationIssue] = []
    is_credit_note = document_type == "credit_note"

    for field in _REQUIRED_ERROR_FIELDS:
        if _is_blank(effective_data.get(field)):
            issues.append(
                ValidationIssue(
                    rule_code=ErrorCode.MISSING_REQUIRED_FIELD.value,
                    severity="ERROR",
                    field=field,
                    expected="non-null value",
                    actual="null",
                    message=f"Required field '{field}' is missing.",
                    auto_review=True,
                )
            )

    for field in _RECOMMENDED_WARNING_FIELDS:
        if field == "invoice_date" and not _is_blank(effective_data.get("invoice_date_raw")):
            continue
        if _is_blank(effective_data.get(field)):
            issues.append(
                ValidationIssue(
                    rule_code=ErrorCode.MISSING_REQUIRED_FIELD.value,
                    severity="WARNING",
                    field=field,
                    expected="non-null value",
                    actual="null",
                    message=f"Recommended field '{field}' is missing.",
                    auto_review=False,
                )
            )

    raw_date = effective_data.get("invoice_date_raw")
    iso_date = effective_data.get("invoice_date")
    if not _is_blank(raw_date) and _is_blank(iso_date):
        issues.append(
            ValidationIssue(
                rule_code=ErrorCode.INVALID_DATE_FORMAT.value,
                severity="ERROR",
                field="invoice_date",
                expected="YYYY-MM-DD",
                actual=str(raw_date),
                message=f"Could not parse invoice date '{raw_date}'.",
                auto_review=True,
            )
        )
    elif not _is_blank(iso_date):
        parsed_iso, _ = normalize_date(str(iso_date))
        if parsed_iso is None:
            issues.append(
                ValidationIssue(
                    rule_code=ErrorCode.INVALID_DATE_FORMAT.value,
                    severity="ERROR",
                    field="invoice_date",
                    expected="YYYY-MM-DD",
                    actual=str(iso_date),
                    message=f"Invalid ISO date '{iso_date}'.",
                    auto_review=True,
                )
            )
        else:
            ref_now = today or datetime.now(tz=UTC)
            max_date = (ref_now + timedelta(days=future_date_grace_days)).date()
            inv_date = datetime.strptime(parsed_iso, "%Y-%m-%d").date()
            if inv_date > max_date:
                issues.append(
                    ValidationIssue(
                        rule_code=ErrorCode.INVALID_DATE_FORMAT.value,
                        severity="ERROR",
                        field="invoice_date",
                        expected=f"<= {max_date.isoformat()}",
                        actual=parsed_iso,
                        message=f"Invoice date '{parsed_iso}' is in the future.",
                        auto_review=True,
                    )
                )

    currency = effective_data.get("currency")
    if not _is_blank(currency) and not is_valid_iso_currency(str(currency)):
        issues.append(
            ValidationIssue(
                rule_code=ErrorCode.INVALID_NUMERIC_VALUE.value,
                severity="ERROR",
                field="currency",
                expected="ISO-4217 code",
                actual=str(currency),
                message=f"Unknown currency code '{currency}'.",
                auto_review=True,
            )
        )

    for money_field in ("subtotal", "tax", "discount", "total"):
        raw_val = effective_data.get(f"{money_field}_raw")
        parsed_val = to_decimal(effective_data.get(money_field))
        if not _is_blank(raw_val) and parsed_val is None:
            issues.append(
                ValidationIssue(
                    rule_code=ErrorCode.INVALID_NUMERIC_VALUE.value,
                    severity="ERROR",
                    field=money_field,
                    expected="numeric amount",
                    actual=str(raw_val),
                    message=f"Could not parse '{money_field}' value '{raw_val}'.",
                    auto_review=True,
                )
            )
        elif parsed_val is not None and not is_credit_note and parsed_val < Decimal("0"):
            issues.append(
                ValidationIssue(
                    rule_code=ErrorCode.INVALID_NUMERIC_VALUE.value,
                    severity="ERROR",
                    field=money_field,
                    expected=">= 0.00",
                    actual=str(parsed_val),
                    message=f"Negative '{money_field}' is invalid on standard invoice.",
                    auto_review=True,
                )
            )

    sup_norm = normalize_supplier_name(effective_data.get("supplier_name"))
    cust_norm = normalize_supplier_name(effective_data.get("customer_name"))
    if sup_norm and cust_norm:
        sup_compact = sup_norm.replace(" ", "")
        cust_compact = cust_norm.replace(" ", "")
        if len(sup_compact) >= 4 and len(cust_compact) >= 4:
            sim = fuzz.ratio(sup_compact, cust_compact)
            if sim >= 82.0:
                issues.append(
                    ValidationIssue(
                        rule_code=ErrorCode.SUPPLIER_CUSTOMER_CONFLICT.value,
                        severity="WARNING",
                        field="customer_name",
                        expected="distinct buyer name",
                        actual=str(effective_data.get("customer_name")),
                        message=(
                            f"Customer name closely matches supplier name ({sim:.0f}% similar)."
                        ),
                        auto_review=True,
                    )
                )

    total_val = to_decimal(effective_data.get("total"))
    if (
        high_value_threshold is not None
        and high_value_threshold > Decimal("0")
        and total_val is not None
        and abs(total_val) > high_value_threshold
    ):
        issues.append(
            ValidationIssue(
                rule_code=ErrorCode.HIGH_VALUE_REVIEW.value,
                severity="WARNING",
                field="total",
                expected=f"<= {high_value_threshold}",
                actual=str(total_val),
                message=f"Invoice total exceeds high-value threshold ({high_value_threshold}).",
                auto_review=True,
            )
        )
    return issues
