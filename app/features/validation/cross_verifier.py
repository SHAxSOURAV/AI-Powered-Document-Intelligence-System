"""Outer-join deterministic cross-verifier for PDF-to-PDF and PDF-to-Excel."""

from decimal import Decimal
from typing import Any

from app.features.validation.schemas import CrossVerifyPairDTO, FieldDiffDTO
from app.shared.normalization import (
    normalize_invoice_number,
    normalize_supplier_name,
    round_money,
    to_decimal,
)

_STRING_FIELDS = ("invoice_number", "supplier_name", "invoice_date", "currency")
_MONEY_FIELDS = ("subtotal", "tax", "discount", "total")


def _norm_key(eff: dict[str, Any]) -> tuple[str | None, str | None]:
    sup = eff.get("normalized_supplier_name") or normalize_supplier_name(eff.get("supplier_name"))
    inv = eff.get("normalized_invoice_number") or normalize_invoice_number(
        eff.get("invoice_number")
    )
    return sup, inv


def _compare_pair(
    src_eff: dict[str, Any],
    tgt_eff: dict[str, Any],
    tolerance: Decimal,
) -> tuple[list[FieldDiffDTO], Decimal, bool]:
    diffs: list[FieldDiffDTO] = []
    matched = 0
    comparable = 0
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
        if field == "supplier_name":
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

    score = (Decimal(matched) / Decimal(comparable)) if comparable > 0 else Decimal("0")
    return diffs, score.quantize(Decimal("0.0001")), has_mismatch


def reconcile_extractions(
    source_records: list[dict[str, Any]],
    target_records: list[dict[str, Any]],
    *,
    tolerance: Decimal = Decimal("0.02"),
) -> tuple[str, Decimal, dict[str, int], list[CrossVerifyPairDTO]]:
    """Outer-join source and target extractions by (supplier, invoice_no) then unique inv_no."""
    src_valid = [r for r in source_records if r.get("document_type") != "non_invoice"]
    tgt_valid = [r for r in target_records if r.get("document_type") != "non_invoice"]

    tgt_by_sup_inv: dict[tuple[str, str], list[dict[str, Any]]] = {}
    tgt_by_inv: dict[str, list[dict[str, Any]]] = {}
    for rec in tgt_valid:
        sup, inv = _norm_key(rec.get("effective_data") or {})
        if sup and inv:
            tgt_by_sup_inv.setdefault((sup, inv), []).append(rec)
        if inv:
            tgt_by_inv.setdefault(inv, []).append(rec)

    src_inv_counts: dict[str, int] = {}
    for rec in src_valid:
        _, inv = _norm_key(rec.get("effective_data") or {})
        if inv:
            src_inv_counts[inv] = src_inv_counts.get(inv, 0) + 1

    matched_tgt_ids: set[str] = set()
    pairs: list[CrossVerifyPairDTO] = []
    counts = {
        "matched": 0,
        "mismatch": 0,
        "missing_in_target": 0,
        "missing_in_source": 0,
        "ambiguous": 0,
    }
    pair_scores: list[Decimal] = []

    for src in src_valid:
        src_id = str(src.get("extraction_id") or src.get("_id") or "")
        src_eff = src.get("effective_data") or {}
        sup, inv = _norm_key(src_eff)
        pair_key = f"{sup or '?'}|{inv or '?'}"

        cand_list: list[dict[str, Any]] = []
        if sup and inv and (sup, inv) in tgt_by_sup_inv:
            cand_list = tgt_by_sup_inv[(sup, inv)]
        elif inv and src_inv_counts.get(inv) == 1 and len(tgt_by_inv.get(inv, [])) == 1:
            cand_list = tgt_by_inv[inv]
        elif inv and len(tgt_by_inv.get(inv, [])) > 1:
            counts["ambiguous"] += 1
            pair_scores.append(Decimal("0.0000"))
            pairs.append(
                CrossVerifyPairDTO(
                    pair_key=pair_key,
                    outcome="AMBIGUOUS_MATCH",
                    source_extraction_id=src_id,
                    match_score="0.0000",
                )
            )
            continue

        if not cand_list:
            counts["missing_in_target"] += 1
            pair_scores.append(Decimal("0.0000"))
            pairs.append(
                CrossVerifyPairDTO(
                    pair_key=pair_key,
                    outcome="MISSING_IN_TARGET",
                    source_extraction_id=src_id,
                    match_score="0.0000",
                )
            )
            continue

        if len(cand_list) > 1:
            counts["ambiguous"] += 1
            pair_scores.append(Decimal("0.0000"))
            pairs.append(
                CrossVerifyPairDTO(
                    pair_key=pair_key,
                    outcome="AMBIGUOUS_MATCH",
                    source_extraction_id=src_id,
                    match_score="0.0000",
                )
            )
            continue

        tgt = cand_list[0]
        tgt_id = str(tgt.get("extraction_id") or tgt.get("_id") or "")
        matched_tgt_ids.add(tgt_id)
        diffs, score, has_mismatch = _compare_pair(
            src_eff, tgt.get("effective_data") or {}, tolerance
        )
        pair_scores.append(score)
        if has_mismatch:
            counts["mismatch"] += 1
            outcome = "MISMATCH"
        else:
            counts["matched"] += 1
            outcome = "MATCHED"
        pairs.append(
            CrossVerifyPairDTO(
                pair_key=pair_key,
                outcome=outcome,  # type: ignore[arg-type]
                source_extraction_id=src_id,
                target_extraction_id=tgt_id,
                match_score=f"{score:.4f}",
                field_diffs=diffs,
            )
        )

    for tgt in tgt_valid:
        tgt_id = str(tgt.get("extraction_id") or tgt.get("_id") or "")
        if tgt_id in matched_tgt_ids:
            continue
        sup, inv = _norm_key(tgt.get("effective_data") or {})
        counts["missing_in_source"] += 1
        pair_scores.append(Decimal("0.0000"))
        pairs.append(
            CrossVerifyPairDTO(
                pair_key=f"{sup or '?'}|{inv or '?'}",
                outcome="MISSING_IN_SOURCE",
                target_extraction_id=tgt_id,
                match_score="0.0000",
            )
        )

    if not pairs:
        return "INCONCLUSIVE", Decimal("0.0000"), counts, pairs
    overall_score = (sum(pair_scores, Decimal("0")) / Decimal(len(pair_scores))).quantize(
        Decimal("0.0001")
    )
    if (
        counts["mismatch"] == 0
        and counts["missing_in_target"] == 0
        and counts["missing_in_source"] == 0
        and counts["ambiguous"] == 0
    ):
        status = "MATCHED"
    elif counts["matched"] > 0:
        status = "PARTIAL"
    else:
        status = "MISMATCH"
    return status, overall_score, counts, pairs
