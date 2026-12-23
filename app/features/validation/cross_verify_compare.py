"""Field-by-field deterministic comparator for matched invoice pairs."""

from decimal import Decimal
from typing import Any

from app.features.validation.line_item_matcher import compare_line_items
from app.features.validation.schemas import FieldDiffDTO
from app.shared.normalization import (
    normalize_invoice_number,
    normalize_supplier_name,
    round_money,
    to_decimal,
)

_STRING_FIELDS = ("invoice_number", "supplier_name", "customer_name", "invoice_date", "currency")
_MONEY_FIELDS = ("subtotal", "tax", "discount", "total")


def compare_pair(
    src_eff: dict[str, Any],
    tgt_eff: dict[str, Any],
    tolerance: Decimal,
    *,
    compare_missing_lines: bool = False,
) -> tuple[list[FieldDiffDTO], Decimal, bool, bool]:
    """Return (diffs, score, has_mismatch, is_inconclusive)."""
    diffs: list[FieldDiffDTO] = []
    matched = 0
    comparable = 0
    money_comparable = 0
    has_mismatch = False

    for field in _STRING_FIELDS:
        s_raw = src_eff.get(field)
        t_raw = tgt_eff.get(field)
        if s_raw is None and t_raw is None:
            continue
        comparable += 1
        if s_raw is None or t_raw is None:
            diffs.append(
                FieldDiffDTO(
                    field=field,
                    source_value=str(s_raw) if s_raw is not None else None,
                    target_value=str(t_raw) if t_raw is not None else None,
                    status="MISSING",
                )
            )
            has_mismatch = True
            continue
        if field in ("supplier_name", "customer_name"):
            s_cmp = normalize_supplier_name(str(s_raw))
            t_cmp = normalize_supplier_name(str(t_raw))
        elif field == "invoice_number":
            s_cmp = normalize_invoice_number(str(s_raw))
            t_cmp = normalize_invoice_number(str(t_raw))
        else:
            s_cmp = str(s_raw).strip().upper()
            t_cmp = str(t_raw).strip().upper()
        if s_cmp == t_cmp:
            matched += 1
            diffs.append(
                FieldDiffDTO(
                    field=field,
                    source_value=str(s_raw),
                    target_value=str(t_raw),
                    status="MATCH",
                )
            )
        else:
            has_mismatch = True
            diffs.append(
                FieldDiffDTO(
                    field=field,
                    source_value=str(s_raw),
                    target_value=str(t_raw),
                    status="MISMATCH",
                )
            )

    for field in _MONEY_FIELDS:
        s_val = to_decimal(src_eff.get(field))
        t_val = to_decimal(tgt_eff.get(field))
        if s_val is None and t_val is None:
            continue
        comparable += 1
        money_comparable += 1
        if s_val is None or t_val is None:
            diffs.append(
                FieldDiffDTO(
                    field=field,
                    source_value=f"{round_money(s_val):.2f}" if s_val is not None else None,
                    target_value=f"{round_money(t_val):.2f}" if t_val is not None else None,
                    status="MISSING",
                )
            )
            has_mismatch = True
            continue
        delta = round_money(s_val) - round_money(t_val)
        abs_d = abs(delta)
        if abs_d == Decimal("0.00"):
            matched += 1
            status = "MATCH"
        elif abs_d <= tolerance:
            matched += 1
            status = "ROUNDING_WARNING"
        else:
            has_mismatch = True
            status = "MISMATCH"
        diffs.append(
            FieldDiffDTO(
                field=field,
                source_value=f"{round_money(s_val):.2f}",
                target_value=f"{round_money(t_val):.2f}",
                delta=f"{delta:.2f}",
                status=status,  # type: ignore[arg-type]
            )
        )

    line_diffs, line_matched, line_comp, line_money, line_mismatch = compare_line_items(
        src_eff, tgt_eff, tolerance, compare_missing_lines=compare_missing_lines
    )
    diffs.extend(line_diffs)
    matched += line_matched
    comparable += line_comp
    money_comparable += line_money
    has_mismatch = has_mismatch or line_mismatch

    score = (Decimal(matched) / Decimal(comparable)) if comparable > 0 else Decimal("0")
    is_inconclusive = comparable < 2 or money_comparable == 0
    return diffs, score.quantize(Decimal("0.0001")), has_mismatch, is_inconclusive
