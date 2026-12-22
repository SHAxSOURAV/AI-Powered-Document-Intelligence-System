"""Spreadsheet header detection, leading-zero safety, and formula-injection helpers."""

import re
from decimal import Decimal, InvalidOperation

_NUMERIC_RE = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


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
    """Return 0-indexed row with highest distinct non-empty string density before data."""
    if not rows:
        return 0
    best_idx = 0
    best_score = -1.0
    limit = min(len(rows), max_scan)
    for idx in range(limit):
        row = rows[idx]
        non_empty = [cell for cell in row if cell is not None and cell.strip() != ""]
        if len(non_empty) < 2:
            continue
        distinct = len({cell.strip().lower() for cell in non_empty})
        non_numeric = sum(1 for cell in non_empty if not _NUMERIC_RE.match(cell.strip()))
        has_next_data = idx + 1 < len(rows) and any(
            cell is not None and cell.strip() != "" for cell in rows[idx + 1]
        )
        score = distinct + (non_numeric * 0.5) + (1.0 if has_next_data else 0.0)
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
