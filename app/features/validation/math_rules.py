"""Deterministic Decimal arithmetic validation for line items, subtotal, tax, and total."""

from decimal import Decimal
from typing import Any

from app.core.error_codes import ErrorCode
from app.features.validation.schemas import ValidationIssue
from app.shared.normalization import round_money, to_decimal


def _classify_delta(
    *,
    rule_code: ErrorCode,
    field: str,
    expected: Decimal,
    actual: Decimal,
    tolerance: Decimal,
    label: str,
) -> ValidationIssue | None:
    exp_r = round_money(expected)
    act_r = round_money(actual)
    delta = act_r - exp_r
    abs_delta = abs(delta)
    if abs_delta == Decimal("0.00"):
        return None
    if abs_delta <= tolerance:
        return ValidationIssue(
            rule_code=ErrorCode.ROUNDING_VARIANCE.value,
            severity="WARNING",
            field=field,
            expected=f"{exp_r:.2f}",
            actual=f"{act_r:.2f}",
            delta=f"{delta:.2f}",
            message=f"{label}: rounding variance {delta:.2f} within tolerance {tolerance:.2f}.",
            auto_review=False,
        )
    return ValidationIssue(
        rule_code=rule_code.value,
        severity="ERROR",
        field=field,
        expected=f"{exp_r:.2f}",
        actual=f"{act_r:.2f}",
        delta=f"{delta:.2f}",
        message=f"{label}: expected {exp_r:.2f}, got {act_r:.2f} (delta {delta:.2f}).",
        auto_review=True,
    )


def check_financial_math(
    effective_data: dict[str, Any],
    *,
    document_type: str,
    tolerance: Decimal = Decimal("0.02"),
) -> list[ValidationIssue]:
    """Verify line-item products, line sum vs subtotal, tax sanity, and grand total."""
    issues: list[ValidationIssue] = []
    is_credit_note = document_type == "credit_note"
    line_items: list[dict[str, Any]] = list(effective_data.get("line_items") or [])

    line_sum = Decimal("0.00")
    has_line_amount = False
    for idx, item in enumerate(line_items):
        qty = to_decimal(item.get("quantity"))
        unit_price = to_decimal(item.get("unit_price"))
        amount = to_decimal(item.get("amount"))
        if not is_credit_note:
            if qty is not None and qty < Decimal("0"):
                issues.append(
                    ValidationIssue(
                        rule_code=ErrorCode.INVALID_NUMERIC_VALUE.value,
                        severity="ERROR",
                        field=f"line_items.{idx}.quantity",
                        expected=">= 0",
                        actual=str(qty),
                        message=f"Line {idx + 1} has negative quantity.",
                        auto_review=True,
                    )
                )
            if unit_price is not None and unit_price < Decimal("0"):
                issues.append(
                    ValidationIssue(
                        rule_code=ErrorCode.INVALID_NUMERIC_VALUE.value,
                        severity="ERROR",
                        field=f"line_items.{idx}.unit_price",
                        expected=">= 0.00",
                        actual=str(unit_price),
                        message=f"Line {idx + 1} has negative unit price.",
                        auto_review=True,
                    )
                )
        if qty is not None and unit_price is not None and amount is not None:
            issue = _classify_delta(
                rule_code=ErrorCode.LINE_ITEM_MATH_MISMATCH,
                field=f"line_items.{idx}.amount",
                expected=qty * unit_price,
                actual=amount,
                tolerance=tolerance,
                label=f"Line {idx + 1} math mismatch",
            )
            if issue is not None:
                issues.append(issue)
        if amount is not None:
            has_line_amount = True
            line_sum += amount

    subtotal = to_decimal(effective_data.get("subtotal"))
    tax = to_decimal(effective_data.get("tax"))
    discount = to_decimal(effective_data.get("discount"))
    total = to_decimal(effective_data.get("total"))

    if has_line_amount and subtotal is not None:
        issue = _classify_delta(
            rule_code=ErrorCode.SUBTOTAL_MISMATCH,
            field="subtotal",
            expected=line_sum,
            actual=subtotal,
            tolerance=tolerance,
            label="Line-item sum vs subtotal",
        )
        if issue is not None:
            issues.append(issue)

    if (
        tax is not None
        and subtotal is not None
        and not is_credit_note
        and subtotal > Decimal("0")
        and tax > subtotal
    ):
            issues.append(
                ValidationIssue(
                    rule_code=ErrorCode.INVALID_NUMERIC_VALUE.value,
                    severity="ERROR",
                    field="tax",
                    expected=f"<= {round_money(subtotal):.2f}",
                    actual=f"{round_money(tax):.2f}",
                    message="Tax exceeds subtotal (>100% effective tax rate).",
                    auto_review=True,
                )
            )

    if subtotal is not None and total is not None:
        tax_val = tax if tax is not None else Decimal("0.00")
        disc_val = discount if discount is not None else Decimal("0.00")
        expected_total = subtotal + tax_val - disc_val
        issue = _classify_delta(
            rule_code=ErrorCode.TOTAL_MISMATCH,
            field="total",
            expected=expected_total,
            actual=total,
            tolerance=tolerance,
            label="Subtotal + tax - discount vs total",
        )
        if issue is not None:
            issues.append(issue)
    elif has_line_amount and subtotal is None and total is not None:
        tax_val = tax if tax is not None else Decimal("0.00")
        disc_val = discount if discount is not None else Decimal("0.00")
        issue = _classify_delta(
            rule_code=ErrorCode.TOTAL_MISMATCH,
            field="total",
            expected=line_sum + tax_val - disc_val,
            actual=total,
            tolerance=tolerance,
            label="Line-item sum + tax - discount vs total",
        )
        if issue is not None:
            issues.append(issue)

    return issues
