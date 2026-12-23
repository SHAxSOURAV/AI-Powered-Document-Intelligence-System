"""Spreadsheet header detection, leading-zero safety, and formula-injection helpers."""

import re
from collections import Counter
from decimal import Decimal, InvalidOperation

_NUMERIC_RE = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_HEADER_TOKEN_HINTS = frozenset(
    {
        "invoice",
        "inv",
        "bill",
        "no",
        "num",
        "number",
        "id",
        "date",
        "issue",
        "due",
        "supplier",
        "vendor",
        "seller",
        "merchant",
        "customer",
        "buyer",
        "client",
        "currency",
        "curr",
        "ccy",
        "subtotal",
        "net",
        "tax",
        "vat",
        "gst",
        "discount",
        "disc",
        "total",
        "amount",
        "gross",
        "description",
        "item",
        "product",
        "service",
        "details",
        "qty",
        "quantity",
        "units",
        "count",
        "price",
        "rate",
        "balance",
        "status",
        "reference",
        "ref",
        "account",
        "category",
        "name",
        "code",
        "type",
        "email",
        "phone",
        "metric",
        "value",
    }
)


def _header_keyword_hits(cells: list[str]) -> int:
    hits = 0
    for cell in cells:
        tokens = [t for t in re.split(r"[^a-z0-9]+", cell.strip().lower()) if t]
        if tokens and any(t in _HEADER_TOKEN_HINTS for t in tokens):
            hits += 1
    return hits


def is_formula_injection_risk(value: str | None) -> bool:
    if not value:
        return False
    stripped = value.strip()
    if not stripped or not stripped.startswith(_FORMULA_PREFIXES):
        return False
    return not (stripped.startswith(("-", "+")) and _NUMERIC_RE.match(stripped))


def sanitize_for_export(value: str | None) -> str | None:
    if value is None:
        return None
    if is_formula_injection_risk(value):
        return f"'{value}"
    return value


def cell_to_clean_str(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value).strip()
    return text if text != "" else None


def normalize_decimal_str(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip().replace(",", "")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None
    return str(dec)


def detect_header_row(rows: list[list[str | None]], max_scan: int = 20) -> int:
    """Return 0-indexed header row matching modal width, header tokens, and text density."""
    if not rows:
        return 0
    limit = min(len(rows), max_scan)
    widths = [
        sum(1 for cell in rows[idx] if cell is not None and cell.strip() != "")
        for idx in range(limit)
    ]
    candidate_widths = [w for w in widths if w >= 2]
    modal_width = Counter(candidate_widths).most_common(1)[0][0] if candidate_widths else 0

    best_idx = 0
    best_score = float("-inf")
    for idx in range(limit):
        row = rows[idx]
        non_empty = [cell for cell in row if cell is not None and cell.strip() != ""]
        if len(non_empty) < 2:
            continue
        distinct = len({cell.strip().lower() for cell in non_empty})
        non_numeric = sum(1 for cell in non_empty if not _NUMERIC_RE.match(cell.strip()))
        keyword_hits = _header_keyword_hits(non_empty)
        formula_cells = sum(1 for cell in non_empty if cell.strip().startswith("="))
        has_next_data = idx + 1 < len(rows) and any(
            cell is not None and cell.strip() != "" for cell in rows[idx + 1]
        )
        width_adj = 2.0 if len(non_empty) == modal_width else -3.0
        score = (
            distinct
            + (non_numeric * 0.5)
            + (keyword_hits * 2.5)
            + width_adj
            - (formula_cells * 3.0)
            + (1.0 if has_next_data else 0.0)
        )
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def make_unique_headers(header_row: list[str | None]) -> list[str]:
    counts: dict[str, int] = {}
    headers: list[str] = []
    for idx, raw in enumerate(header_row):
        base = raw.strip() if raw and raw.strip() else f"column_{idx + 1}"
        key = base.lower()
        count = counts.get(key, 0)
        counts[key] = count + 1
        headers.append(base if count == 0 else f"{base}_{count + 1}")
    return headers
