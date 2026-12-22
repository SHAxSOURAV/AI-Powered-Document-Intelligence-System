"""Pure helper for applying manual extraction edits into effective_data and revision diffs."""

from typing import Any

from app.shared.normalization import (
    build_business_key,
    normalize_currency,
    normalize_date,
    normalize_invoice_number,
    normalize_supplier_name,
    parse_decimal_money,
    to_decimal128,
)

_EDITABLE_STRING_FIELDS = frozenset({"invoice_number", "supplier_name", "customer_name"})
_EDITABLE_MONEY_FIELDS = frozenset({"subtotal", "tax", "discount", "total"})
_VALID_DOC_TYPES = ("invoice", "credit_note", "receipt", "non_invoice")


def apply_effective_changes(
    effective: dict[str, Any],
    changes: dict[str, Any],
) -> tuple[dict[str, Any], list[tuple[str, Any, Any]]]:
    updated = dict(effective)
    diffs: list[tuple[str, Any, Any]] = []
    for key, raw_new in changes.items():
        if key in _EDITABLE_STRING_FIELDS:
            old_val = updated.get(key)
            new_val = str(raw_new).strip() if raw_new is not None else None
            updated[key] = new_val
            if key == "supplier_name":
                updated["normalized_supplier_name"] = normalize_supplier_name(new_val)
            elif key == "invoice_number":
                updated["normalized_invoice_number"] = normalize_invoice_number(new_val)
            diffs.append((key, old_val, new_val))
        elif key == "invoice_date":
            old_val = updated.get("invoice_date")
            new_str = str(raw_new).strip() if raw_new is not None else None
            iso, _ = normalize_date(new_str)
            updated["invoice_date_raw"] = new_str
            updated["invoice_date"] = iso
            diffs.append((key, old_val, iso or new_str))
        elif key == "currency":
            old_val = updated.get("currency")
            new_str = str(raw_new).strip() if raw_new is not None else None
            norm_curr = normalize_currency(new_str)
            updated["currency_raw"] = new_str
            updated["currency"] = norm_curr
            diffs.append((key, old_val, norm_curr))
        elif key in _EDITABLE_MONEY_FIELDS:
            old_val = updated.get(f"{key}_raw")
            new_str = str(raw_new).strip() if raw_new is not None else None
            dec = parse_decimal_money(new_str)
            updated[f"{key}_raw"] = new_str
            updated[key] = to_decimal128(dec)
            diffs.append((key, old_val, new_str))
        elif key == "document_type" and raw_new in _VALID_DOC_TYPES:
            old_val = updated.get("document_type")
            updated["document_type"] = raw_new
            diffs.append((key, old_val, raw_new))
    total_dec = parse_decimal_money(updated.get("total_raw"))
    updated["business_key"] = build_business_key(
        updated.get("normalized_supplier_name"),
        updated.get("normalized_invoice_number"),
        updated.get("invoice_date"),
        total_dec,
    )
    return updated, diffs
