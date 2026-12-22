"""Shared deterministic normalization helpers reused by extraction and validation."""

import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from bson import Decimal128

_CURRENCY_MAP: dict[str, str] = {
    "$": "USD",
    "us$": "USD",
    "usd": "USD",
    "৳": "BDT",
    "tk": "BDT",
    "tk.": "BDT",
    "taka": "BDT",
    "bdt": "BDT",
    "€": "EUR",
    "eur": "EUR",
    "euro": "EUR",
    "euros": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "pound": "GBP",
    "pounds": "GBP",
    "₹": "INR",
    "inr": "INR",
    "rupee": "INR",
    "rupees": "INR",
    "dollar": "USD",
    "dollars": "USD",
    "¥": "JPY",
    "jpy": "JPY",
    "cad": "CAD",
    "aud": "AUD",
    "sgd": "SGD",
    "aed": "AED",
    "sar": "SAR",
}
VALID_ISO_CURRENCIES = frozenset(
    {
        "USD",
        "EUR",
        "GBP",
        "BDT",
        "INR",
        "JPY",
        "CAD",
        "AUD",
        "SGD",
        "AED",
        "SAR",
        "CHF",
        "CNY",
        "HKD",
        "MYR",
        "THB",
        "PKR",
        "NZD",
        "SEK",
        "NOK",
        "DKK",
        "ZAR",
        "BRL",
        "MXN",
        "KRW",
        "IDR",
        "PHP",
        "VND",
        "TRY",
        "PLN",
        "QAR",
        "KWD",
        "OMR",
        "BHD",
    }
)
_LEGAL_SUFFIX_RE = re.compile(
    r"\b(ltd|limited|inc|incorporated|llc|pvt|private|co|corp|corporation|plc|l\.l\.c)\b\.?",
    re.IGNORECASE,
)
_NUMERIC_CLEAN_RE = re.compile(r"[^\d,.\-()]")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SLASH_DATE_RE = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$")
_INV_PREFIX_RE = re.compile(r"^(?:invoice|inv|bill|receipt|ref|#)[ \t\-_/:]*", re.IGNORECASE)
_TIME_SUFFIX_RE = re.compile(r"[T\s]+\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M|Z)?$", re.IGNORECASE)
_MONTH_DATE_FORMATS = (
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d/%b/%Y",
    "%d/%B/%Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%Y/%m/%d",
    "%Y-%b-%d",
)
TWO_PLACES = Decimal("0.01")


def round_money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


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


def is_valid_iso_currency(code: str | None) -> bool:
    if not code:
        return False
    return code.strip().upper() in VALID_ISO_CURRENCIES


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


def to_decimal(value: Any) -> Decimal | None:
    """Convert Decimal128, Decimal, int, or numeric string to Decimal safely."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, Decimal128):
        return value.to_decimal()
    if isinstance(value, int) and not isinstance(value, bool):
        return Decimal(value)
    if isinstance(value, str):
        return parse_decimal_money(value)
    return None


def to_decimal128(value: Decimal | None) -> Decimal128 | None:
    if value is None:
        return None
    return Decimal128(str(value))


def normalize_date(raw: str | None) -> tuple[str | None, bool]:
    """Return (ISO YYYY-MM-DD or None, is_ambiguous)."""
    if not raw:
        return None, False
    text = _TIME_SUFFIX_RE.sub("", raw.strip()).strip()
    if _ISO_DATE_RE.match(text):
        try:
            datetime.strptime(text, "%Y-%m-%d")
            return text, False
        except ValueError:
            return None, False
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


def strip_invoice_for_fuzzy(invoice_no: str | None) -> str | None:
    """Strip prefixes, punctuation, and leading zeros for RapidFuzz Jaro-Winkler matching."""
    if not invoice_no:
        return None
    stripped = _INV_PREFIX_RE.sub("", invoice_no.strip())
    alnum = re.sub(r"[^A-Za-z0-9]", "", stripped).upper()
    if alnum.isdigit():
        alnum = alnum.lstrip("0") or "0"
    return alnum or None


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
