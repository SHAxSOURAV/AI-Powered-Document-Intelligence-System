"""Deterministic normalizer: raw printed strings to Decimal128, ISO-8601 date, ISO-4217."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from bson import Decimal128

from app.core.error_codes import ErrorCode
from app.features.extraction.schemas import InvoiceExtractionOutput

_CURRENCY_MAP: dict[str, str] = {
    "$": "USD",
    "us$": "USD",
    "usd": "USD",
    "৳": "BDT",
    "tk": "BDT",
    "tk.": "BDT",
    "bdt": "BDT",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "₹": "INR",
    "inr": "INR",
    "¥": "JPY",
    "jpy": "JPY",
    "cad": "CAD",
    "aud": "AUD",
    "sgd": "SGD",
    "aed": "AED",
    "sar": "SAR",
}
_LEGAL_SUFFIX_RE = re.compile(
    r"\b(ltd|limited|inc|incorporated|llc|pvt|private|co|corp|corporation|plc)\b\.?",
    re.IGNORECASE,
)
_NUMERIC_CLEAN_RE = re.compile(r"[^\d,.\-()]")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SLASH_DATE_RE = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$")
_MONTH_DATE_FORMATS = (
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%Y/%m/%d",
)


def normalize_currency(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lower()
    if cleaned in _CURRENCY_MAP:
        return _CURRENCY_MAP[cleaned]
    upper = raw.strip().upper()
    if len(upper) == 3 and upper.isalpha():
        return upper
    for symbol, iso in _CURRENCY_MAP.items():
        if symbol in cleaned:
            return iso
    return upper if len(upper) <= 10 else None


def parse_decimal_money(raw: str | None) -> Decimal | None:
    """Parse US (1,250.50) and EU (1.250,50) monetary strings into Decimal (never float)."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    cleaned = _NUMERIC_CLEAN_RE.sub("", text)
    if cleaned.startswith("-"):
        negative = True
        cleaned = cleaned[1:]
    if not cleaned or not any(ch.isdigit() for ch in cleaned):
        return None

    last_comma = cleaned.rfind(",")
    last_dot = cleaned.rfind(".")
    if last_comma != -1 and last_dot != -1:
        if last_comma > last_dot:
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif last_comma != -1:
        tail = cleaned[last_comma + 1 :]
        if len(tail) == 2 and cleaned.count(",") == 1:
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif last_dot != -1 and cleaned.count(".") > 1:
        tail = cleaned[last_dot + 1 :]
        if len(tail) == 2:
            head = cleaned[:last_dot].replace(".", "")
            cleaned = f"{head}.{tail}"
        else:
            cleaned = cleaned.replace(".", "")

    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return -value if negative else value


def to_decimal128(value: Decimal | None) -> Decimal128 | None:
    if value is None:
        return None
    return Decimal128(str(value))


def normalize_date(raw: str | None) -> tuple[str | None, bool]:
    """Return (ISO YYYY-MM-DD or None, is_ambiguous)."""
    if not raw:
        return None, False
    text = raw.strip()
    if _ISO_DATE_RE.match(text):
        return text, False
    match = _SLASH_DATE_RE.match(text)
    if match:
        first, second, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            if first > 12 and second <= 12:
                return datetime(year, second, first).strftime("%Y-%m-%d"), False
            if second > 12 and first <= 12:
                return datetime(year, first, second).strftime("%Y-%m-%d"), False
            if first <= 12 and second <= 12:
                if first == second:
                    return datetime(year, first, second).strftime("%Y-%m-%d"), False
                return datetime(year, second, first).strftime("%Y-%m-%d"), True
        except ValueError:
            return None, False
        return None, False
    for fmt in _MONTH_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d"), False
        except ValueError:
            continue
    return None, False


def normalize_supplier_name(name: str | None) -> str | None:
    if not name:
        return None
    stripped = _LEGAL_SUFFIX_RE.sub("", name.lower())
    cleaned = re.sub(r"[^a-z0-9\s]", " ", stripped)
    collapsed = re.sub(r"\s+", " ", cleaned).strip()
    return collapsed or None


def normalize_invoice_number(invoice_no: str | None) -> str | None:
    if not invoice_no:
        return None
    cleaned = re.sub(r"^#|\s+|-", "", invoice_no.strip()).upper()
    return cleaned or None


def build_business_key(
    norm_supplier: str | None,
    norm_invoice_no: str | None,
    iso_date: str | None,
    total: Decimal | None,
) -> str | None:
    if not norm_supplier or not norm_invoice_no:
        return None
    if iso_date:
        return f"{norm_supplier}|{norm_invoice_no}|{iso_date}"
    if total is not None:
        return f"{norm_supplier}|{norm_invoice_no}|{total:.2f}"
    return None


def normalize_extraction(
    output: InvoiceExtractionOutput,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Convert raw LLM extraction strings into typed MongoDB-ready effective_data."""
    warnings: list[dict[str, Any]] = []
    iso_date, ambiguous_date = normalize_date(output.invoice_date)
    if ambiguous_date:
        warnings.append(
            {
                "code": ErrorCode.AMBIGUOUS_DATE_FORMAT.value,
                "raw_date": output.invoice_date,
                "parsed_as_dd_mm": iso_date,
            }
        )
    currency = normalize_currency(output.currency)
    subtotal = parse_decimal_money(output.subtotal)
    tax = parse_decimal_money(output.tax)
    total = parse_decimal_money(output.total)
    norm_supplier = normalize_supplier_name(output.supplier_name)
    norm_inv = normalize_invoice_number(output.invoice_number)
    biz_key = build_business_key(norm_supplier, norm_inv, iso_date, total)

    items: list[dict[str, Any]] = []
    for idx, item in enumerate(output.line_items):
        items.append(
            {
                "line_index": idx,
                "description": item.description,
                "quantity_raw": item.quantity,
                "quantity": to_decimal128(parse_decimal_money(item.quantity)),
                "unit_price_raw": item.unit_price,
                "unit_price": to_decimal128(parse_decimal_money(item.unit_price)),
                "amount_raw": item.amount,
                "amount": to_decimal128(parse_decimal_money(item.amount)),
                "page_number": item.page_number,
            }
        )

    effective: dict[str, Any] = {
        "document_type": output.document_type,
        "invoice_number": output.invoice_number,
        "normalized_invoice_number": norm_inv,
        "invoice_date_raw": output.invoice_date,
        "invoice_date": iso_date,
        "supplier_name": output.supplier_name,
        "normalized_supplier_name": norm_supplier,
        "customer_name": output.customer_name,
        "currency_raw": output.currency,
        "currency": currency,
        "subtotal_raw": output.subtotal,
        "subtotal": to_decimal128(subtotal),
        "tax_raw": output.tax,
        "tax": to_decimal128(tax),
        "total_raw": output.total,
        "total": to_decimal128(total),
        "business_key": biz_key,
        "line_items": items,
    }
    return effective, warnings
