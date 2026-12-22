"""Smart spreadsheet shortcut: synonym map first, LLM mapping on headers + 5 rows if needed."""

import re
from typing import Any

from app.features.extraction.normalizer import (
    build_business_key,
    normalize_currency,
    normalize_date,
    normalize_invoice_number,
    normalize_supplier_name,
    parse_decimal_money,
    to_decimal128,
)
from app.features.extraction.protocol import LLMExtractor
from app.features.extraction.schemas import SpreadsheetColumnMapping

_SYNONYMS: dict[str, tuple[str, ...]] = {
    "invoice_number": ("invoice_no", "invoice_number", "inv_no", "inv_id", "bill_no", "invoice"),
    "invoice_date": ("invoice_date", "inv_date", "date", "bill_date", "issue_date"),
    "supplier_name": ("supplier", "supplier_name", "vendor", "vendor_name", "seller", "merchant"),
    "customer_name": ("customer", "customer_name", "buyer", "client", "bill_to"),
    "currency": ("currency", "curr", "ccy"),
    "subtotal": ("subtotal", "sub_total", "net", "net_amount", "amount_before_tax"),
    "tax": ("tax", "vat", "gst", "tax_amount", "vat_amount"),
    "discount": ("discount", "disc", "discount_amount"),
    "total": ("total", "grand_total", "total_amount", "amount_due", "gross_total"),
    "description": ("description", "item", "item_name", "product", "service", "details"),
    "quantity": ("qty", "quantity", "units", "count"),
    "unit_price": ("unit_price", "price", "rate"),
    "amount": ("amount", "line_total", "line_amount"),
}


def _norm_header(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def map_columns_deterministic(columns: list[str]) -> SpreadsheetColumnMapping:
    norm_to_orig = {_norm_header(c): c for c in columns}
    resolved: dict[str, str | None] = {}
    for canonical, aliases in _SYNONYMS.items():
        match = next((norm_to_orig[a] for a in aliases if a in norm_to_orig), None)
        resolved[canonical] = match
    return SpreadsheetColumnMapping(**resolved)


async def resolve_column_mapping(
    *,
    columns: list[str],
    sample_rows: list[dict[str, str | None]],
    extractor: LLMExtractor | None,
    model_id: str,
) -> tuple[SpreadsheetColumnMapping, bool]:
    """Return (mapping, used_llm). Calls LLM only when core headers miss synonym lookup."""
    mapping = map_columns_deterministic(columns)
    core_missing = sum(
        1 for f in ("invoice_number", "supplier_name", "total") if getattr(mapping, f) is None
    )
    if core_missing == 0 or extractor is None or not columns:
        return mapping, False

    llm_map = await extractor.map_spreadsheet_columns(
        columns=columns, sample_rows=sample_rows[:5], model_id=model_id
    )
    if llm_map is None:
        return mapping, False

    allowed = set(columns)
    merged: dict[str, str | None] = {}
    for field_name in SpreadsheetColumnMapping.model_fields:
        det_val = getattr(mapping, field_name)
        llm_val = getattr(llm_map, field_name)
        if det_val is not None:
            merged[field_name] = det_val
        elif llm_val in allowed:
            merged[field_name] = llm_val
        else:
            merged[field_name] = None
    return SpreadsheetColumnMapping(**merged), True


def row_to_effective_data(
    row_data: dict[str, Any],
    mapping: SpreadsheetColumnMapping,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Map one spreadsheet row deterministically into (raw_dict, effective_dict)."""

    def pick(field: str) -> str | None:
        col = getattr(mapping, field, None)
        if not col:
            return None
        val = row_data.get(col)
        return str(val).strip() if val is not None and str(val).strip() != "" else None

    raw_inv = pick("invoice_number")
    raw_date = pick("invoice_date")
    raw_sup = pick("supplier_name")
    raw_cust = pick("customer_name")
    raw_curr = pick("currency")
    raw_sub = pick("subtotal")
    raw_tax = pick("tax")
    raw_discount = pick("discount")
    raw_total = pick("total")

    iso_date, _ = normalize_date(raw_date)
    total_dec = parse_decimal_money(raw_total)
    norm_sup = normalize_supplier_name(raw_sup)
    norm_inv = normalize_invoice_number(raw_inv)
    biz_key = build_business_key(norm_sup, norm_inv, iso_date, total_dec)

    raw_dict = {
        "document_type": "invoice",
        "invoice_number": raw_inv,
        "invoice_date": raw_date,
        "supplier_name": raw_sup,
        "customer_name": raw_cust,
        "currency": raw_curr,
        "subtotal": raw_sub,
        "tax": raw_tax,
        "discount": raw_discount,
        "total": raw_total,
    }
    effective_dict: dict[str, Any] = {
        "document_type": "invoice",
        "invoice_number": raw_inv,
        "normalized_invoice_number": norm_inv,
        "invoice_date_raw": raw_date,
        "invoice_date": iso_date,
        "supplier_name": raw_sup,
        "normalized_supplier_name": norm_sup,
        "customer_name": raw_cust,
        "currency_raw": raw_curr,
        "currency": normalize_currency(raw_curr),
        "subtotal_raw": raw_sub,
        "subtotal": to_decimal128(parse_decimal_money(raw_sub)),
        "tax_raw": raw_tax,
        "tax": to_decimal128(parse_decimal_money(raw_tax)),
        "discount_raw": raw_discount,
        "discount": to_decimal128(parse_decimal_money(raw_discount)),
        "total_raw": raw_total,
        "total": to_decimal128(total_dec),
        "business_key": biz_key,
        "line_items": [],
    }
    return raw_dict, effective_dict
