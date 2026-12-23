"""Outer-join deterministic cross-verifier for invoice documents and spreadsheets."""

from decimal import Decimal
from typing import Any

from app.features.validation.cross_verify_compare import compare_pair
from app.features.validation.schemas import CrossVerifyPairDTO, CrossVerifySideSummary
from app.shared.normalization import (
    normalize_invoice_number,
    normalize_supplier_name,
    round_money,
    to_decimal,
)


def _norm_key(eff: dict[str, Any]) -> tuple[str | None, str | None]:
    sup = eff.get("normalized_supplier_name") or normalize_supplier_name(eff.get("supplier_name"))
    inv = eff.get("normalized_invoice_number") or normalize_invoice_number(
        eff.get("invoice_number")
    )
    return sup, inv


def _secondary_key(eff: dict[str, Any]) -> tuple[str, str, str] | None:
    sup, _ = _norm_key(eff)
    iso_date = str(eff.get("invoice_date") or "").strip()[:10]
    total = to_decimal(eff.get("total"))
    if not sup or not iso_date or total is None:
        return None
    return (sup, iso_date, f"{round_money(total):.2f}")


def _make_pair_key(eff: dict[str, Any]) -> str:
    sup, inv = _norm_key(eff)
    return f"{sup or '?'}|{inv or '?'}"


def _side_summary(eff: dict[str, Any]) -> CrossVerifySideSummary:
    total = to_decimal(eff.get("total"))
    return CrossVerifySideSummary(
        invoice_number=str(eff["invoice_number"]) if eff.get("invoice_number") else None,
        supplier_name=str(eff["supplier_name"]) if eff.get("supplier_name") else None,
        invoice_date=str(eff["invoice_date"]) if eff.get("invoice_date") else None,
        currency=str(eff["currency"]) if eff.get("currency") else None,
        total=f"{round_money(total):.2f}" if total is not None else None,
    )


def _filter_compatible_suppliers(
    src_sup: str | None, candidates: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not src_sup:
        return candidates
    return [
        cand
        for cand in candidates
        if (t_sup := _norm_key(cand.get("effective_data") or {})[0]) is None or t_sup == src_sup
    ]


def reconcile_extractions(
    source_records: list[dict[str, Any]],
    target_records: list[dict[str, Any]],
    *,
    tolerance: Decimal = Decimal("0.01"),
    compare_missing_lines: bool = False,
) -> tuple[str, Decimal, dict[str, int], list[CrossVerifyPairDTO]]:
    """Outer-join source and target extractions deterministically."""
    src_valid = [r for r in source_records if r.get("document_type") != "non_invoice"]
    tgt_valid = [r for r in target_records if r.get("document_type") != "non_invoice"]

    tgt_by_sup_inv: dict[tuple[str, str], list[dict[str, Any]]] = {}
    tgt_by_sec: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    tgt_by_inv: dict[str, list[dict[str, Any]]] = {}
    for rec in tgt_valid:
        eff = rec.get("effective_data") or {}
        sup, inv = _norm_key(eff)
        if sup and inv:
            tgt_by_sup_inv.setdefault((sup, inv), []).append(rec)
        if inv:
            tgt_by_inv.setdefault(inv, []).append(rec)
        sec = _secondary_key(eff)
        if sec is not None:
            tgt_by_sec.setdefault(sec, []).append(rec)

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
        "inconclusive": 0,
    }
    pair_scores: list[Decimal] = []

    for src in src_valid:
        src_id = str(src.get("extraction_id") or src.get("_id") or "")
        src_eff = src.get("effective_data") or {}
        sup, inv = _norm_key(src_eff)
        pair_key = _make_pair_key(src_eff)
        sec = _secondary_key(src_eff)

        cand_list: list[dict[str, Any]] = []
        if sup and inv and (sup, inv) in tgt_by_sup_inv:
            cand_list = tgt_by_sup_inv[(sup, inv)]
        elif sec is not None and sec in tgt_by_sec:
            cand_list = tgt_by_sec[sec]
        elif inv and inv in tgt_by_inv:
            compat = _filter_compatible_suppliers(sup, tgt_by_inv[inv])
            if (len(compat) == 1 and src_inv_counts.get(inv) == 1) or len(compat) > 1:
                cand_list = compat

        if not cand_list:
            counts["missing_in_target"] += 1
            pair_scores.append(Decimal("0.0000"))
            pairs.append(
                CrossVerifyPairDTO(
                    pair_key=pair_key,
                    outcome="MISSING_IN_TARGET",
                    source_extraction_id=src_id,
                    source_summary=_side_summary(src_eff),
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
                    source_summary=_side_summary(src_eff),
                    match_score="0.0000",
                )
            )
            continue

        tgt = cand_list[0]
        tgt_id = str(tgt.get("extraction_id") or tgt.get("_id") or "")
        matched_tgt_ids.add(tgt_id)
        tgt_eff = tgt.get("effective_data") or {}
        diffs, score, has_mismatch, is_inconclusive = compare_pair(
            src_eff,
            tgt_eff,
            tolerance,
            compare_missing_lines=compare_missing_lines,
        )
        pair_scores.append(score)
        if has_mismatch:
            counts["mismatch"] += 1
            outcome = "MISMATCH"
        elif is_inconclusive:
            counts["inconclusive"] += 1
            outcome = "INCONCLUSIVE"
        else:
            counts["matched"] += 1
            outcome = "MATCHED"
        pairs.append(
            CrossVerifyPairDTO(
                pair_key=pair_key,
                outcome=outcome,  # type: ignore[arg-type]
                source_extraction_id=src_id,
                target_extraction_id=tgt_id,
                source_summary=_side_summary(src_eff),
                target_summary=_side_summary(tgt_eff),
                match_score=f"{score:.4f}",
                field_diffs=diffs,
            )
        )

    for tgt in tgt_valid:
        tgt_id = str(tgt.get("extraction_id") or tgt.get("_id") or "")
        if tgt_id in matched_tgt_ids:
            continue
        tgt_eff = tgt.get("effective_data") or {}
        counts["missing_in_source"] += 1
        pair_scores.append(Decimal("0.0000"))
        pairs.append(
            CrossVerifyPairDTO(
                pair_key=_make_pair_key(tgt_eff),
                outcome="MISSING_IN_SOURCE",
                target_extraction_id=tgt_id,
                target_summary=_side_summary(tgt_eff),
                match_score="0.0000",
            )
        )

    if not pairs or counts["inconclusive"] == len(pairs):
        return "INCONCLUSIVE", Decimal("0.0000"), counts, pairs
    overall_score = (sum(pair_scores, Decimal("0")) / Decimal(len(pair_scores))).quantize(
        Decimal("0.0001")
    )
    if (
        counts["mismatch"] == 0
        and counts["missing_in_target"] == 0
        and counts["missing_in_source"] == 0
        and counts["ambiguous"] == 0
        and counts["inconclusive"] == 0
    ):
        status = "MATCHED"
    elif counts["matched"] > 0:
        status = "PARTIAL"
    else:
        status = "MISMATCH"
    return status, overall_score, counts, pairs
