"""Deterministic line-item matching and Decimal comparison for cross-verification."""

from decimal import Decimal
from typing import Any

from rapidfuzz import fuzz

from app.features.validation.schemas import FieldDiffDTO
from app.shared.normalization import round_money, to_decimal

_DESC_MATCH_CUTOFF = 75.0
_LINE_MONEY_FIELDS = ("quantity", "unit_price", "amount")


def _norm_desc(raw: Any) -> str:
    if raw is None:
        return ""
    return " ".join(str(raw).strip().lower().split())


def _item_amount(item: dict[str, Any], field: str) -> Decimal | None:
    val = item.get(field)
    if val is None and field == "amount":
        val = item.get("line_total")
    return to_decimal(val)


def _match_lines(
    src_items: list[dict[str, Any]],
    tgt_items: list[dict[str, Any]],
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    candidates: list[tuple[float, int, int]] = []
    for s_idx, s_item in enumerate(src_items):
        s_desc = _norm_desc(s_item.get("description"))
        if not s_desc:
            continue
        for t_idx, t_item in enumerate(tgt_items):
            t_desc = _norm_desc(t_item.get("description"))
            if not t_desc:
                continue
            score = fuzz.token_sort_ratio(s_desc, t_desc, score_cutoff=_DESC_MATCH_CUTOFF)
            if score >= _DESC_MATCH_CUTOFF:
                candidates.append((score, s_idx, t_idx))

    candidates.sort(key=lambda row: (-row[0], row[1], row[2]))
    used_s: set[int] = set()
    used_t: set[int] = set()
    matched: list[tuple[int, int]] = []

    for _, s_idx, t_idx in candidates:
        if s_idx in used_s or t_idx in used_t:
            continue
        used_s.add(s_idx)
        used_t.add(t_idx)
        matched.append((s_idx, t_idx))

    # Fallback by position when either side lacks description text.
    tgt_by_pos = {idx: idx for idx in range(len(tgt_items)) if idx not in used_t}
    for s_idx, s_item in enumerate(src_items):
        if s_idx in used_s or s_idx not in tgt_by_pos:
            continue
        if not _norm_desc(s_item.get("description")) or not _norm_desc(
            tgt_items[s_idx].get("description")
        ):
            used_s.add(s_idx)
            used_t.add(s_idx)
            matched.append((s_idx, s_idx))

    matched.sort(key=lambda pair: pair[0])
    unmatched_s = [i for i in range(len(src_items)) if i not in used_s]
    unmatched_t = [i for i in range(len(tgt_items)) if i not in used_t]
    return matched, unmatched_s, unmatched_t


def compare_line_items(
    src_eff: dict[str, Any],
    tgt_eff: dict[str, Any],
    tolerance: Decimal,
    *,
    compare_missing_lines: bool = False,
) -> tuple[list[FieldDiffDTO], int, int, int, bool]:
    """Return (diffs, matched, comparable, money_comparable, has_mismatch)."""
    src_items = [i for i in (src_eff.get("line_items") or []) if isinstance(i, dict)]
    tgt_items = [i for i in (tgt_eff.get("line_items") or []) if isinstance(i, dict)]
    if not src_items and not tgt_items:
        return [], 0, 0, 0, False
    if (not src_items or not tgt_items) and not compare_missing_lines:
        return [], 0, 0, 0, False

    diffs: list[FieldDiffDTO] = []
    matched = 0
    comparable = 0
    money_comparable = 0
    has_mismatch = False

    pairs, unmatched_s, unmatched_t = _match_lines(src_items, tgt_items)
    for s_idx, t_idx in pairs:
        s_item = src_items[s_idx]
        t_item = tgt_items[t_idx]
        for field in _LINE_MONEY_FIELDS:
            s_val = _item_amount(s_item, field)
            t_val = _item_amount(t_item, field)
            if s_val is None and t_val is None:
                continue
            comparable += 1
            if field in ("unit_price", "amount"):
                money_comparable += 1
            diff_field = f"line_items.{s_idx}.{field}"
            if s_val is None or t_val is None:
                has_mismatch = True
                diffs.append(
                    FieldDiffDTO(
                        field=diff_field,
                        source_value=f"{round_money(s_val):.2f}" if s_val is not None else None,
                        target_value=f"{round_money(t_val):.2f}" if t_val is not None else None,
                        status="MISSING",
                    )
                )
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
                    field=diff_field,
                    source_value=f"{round_money(s_val):.2f}",
                    target_value=f"{round_money(t_val):.2f}",
                    delta=f"{delta:.2f}",
                    status=status,  # type: ignore[arg-type]
                )
            )

    for s_idx in unmatched_s:
        comparable += 1
        has_mismatch = True
        desc = str(src_items[s_idx].get("description") or f"Row {s_idx + 1}")
        diffs.append(
            FieldDiffDTO(
                field=f"line_items.{s_idx}.description",
                source_value=desc,
                target_value=None,
                status="MISSING",
            )
        )
    for t_idx in unmatched_t:
        comparable += 1
        has_mismatch = True
        desc = str(tgt_items[t_idx].get("description") or f"Row {t_idx + 1}")
        diffs.append(
            FieldDiffDTO(
                field=f"line_items.{t_idx}.description",
                source_value=None,
                target_value=desc,
                status="MISSING",
            )
        )

    return diffs, matched, comparable, money_comparable, has_mismatch
