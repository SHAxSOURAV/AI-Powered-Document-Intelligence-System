"""Streaming CSV parser with charset-normalizer, delimiter sniffing, and row limits."""

import csv
import time
from pathlib import Path
from typing import Any

from charset_normalizer import from_bytes

from app.core.error_codes import ErrorCode
from app.features.processing.contracts import SheetCIR, SpreadsheetRowCIR
from app.features.processing.spreadsheets.table_normalizer import (
    cell_to_clean_str,
    detect_header_row,
    is_formula_injection_risk,
    make_unique_headers,
)

SAMPLE_BYTES = 64 * 1024
DEFAULT_MAX_ROWS = 50_000
DEFAULT_MAX_COLS = 200
DEFAULT_MAX_FIELD_BYTES = 1_048_576


def detect_csv_encoding(path: Path) -> tuple[str, list[dict[str, Any]]]:
    warnings: list[dict[str, Any]] = []
    with path.open("rb") as fh:
        sample = fh.read(SAMPLE_BYTES)
    if sample.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", warnings
    try:
        sample.decode("utf-8")
        return "utf-8", warnings
    except UnicodeDecodeError:
        pass
    best = from_bytes(sample).best()
    if best is not None and best.encoding:
        if "\ufffd" in str(best):
            warnings.append(
                {"code": ErrorCode.ENCODING_DECODE_WARNING.value, "encoding": best.encoding}
            )
        return best.encoding, warnings
    warnings.append({"code": ErrorCode.ENCODING_DECODE_WARNING.value, "encoding": "latin-1"})
    return "latin-1", warnings


def sniff_delimiter(sample: str) -> str:
    candidates = (",", ";", "\t", "|")
    try:
        dialect = csv.Sniffer().sniff(sample[:8192], delimiters="".join(candidates))
        return dialect.delimiter
    except csv.Error:
        first_line = next((line for line in sample.splitlines() if line.strip()), "")
        counts = {delim: first_line.count(delim) for delim in candidates}
        best = max(counts, key=lambda d: counts[d])
        return best if counts[best] > 0 else ","


def parse_csv_file(
    path: Path,
    document_id: str,
    *,
    max_rows: int = DEFAULT_MAX_ROWS,
    max_cols: int = DEFAULT_MAX_COLS,
    max_field_bytes: int = DEFAULT_MAX_FIELD_BYTES,
) -> tuple[SheetCIR, list[SpreadsheetRowCIR]]:
    started = time.perf_counter()
    encoding, warnings = detect_csv_encoding(path)
    csv.field_size_limit(max_field_bytes)

    with path.open("r", encoding=encoding, errors="replace", newline="") as fh:
        sample_text = fh.read(8192)
        if "\ufffd" in sample_text and not any(
            w.get("code") == ErrorCode.ENCODING_DECODE_WARNING.value for w in warnings
        ):
            warnings.append({"code": ErrorCode.ENCODING_DECODE_WARNING.value, "encoding": encoding})
        delimiter = sniff_delimiter(sample_text)
        fh.seek(0)

        reader = csv.reader(fh, delimiter=delimiter)
        prefix_rows: list[list[str | None]] = []
        prefix_numbers: list[int] = []
        for row_num, raw_row in enumerate(reader, start=1):
            prefix_numbers.append(row_num)
            prefix_rows.append([cell_to_clean_str(cell) for cell in raw_row[:max_cols]])
            if len(prefix_rows) >= 25:
                break

        if not any(any(cell is not None for cell in row) for row in prefix_rows):
            return (
                SheetCIR(
                    document_id=document_id,
                    sheet_index=0,
                    sheet_name="csv_default",
                    status="skipped_empty",
                    encoding=encoding,
                    delimiter=delimiter,
                    warnings=warnings,
                    processing_ms=int((time.perf_counter() - started) * 1000),
                ),
                [],
            )

        header_idx = detect_header_row(prefix_rows)
        expected_width = len(prefix_rows[header_idx])
        columns = make_unique_headers(prefix_rows[header_idx])
        rows_out: list[SpreadsheetRowCIR] = []

        def _consume_row(row_num: int, row: list[str | None]) -> None:
            if not any(cell is not None for cell in row):
                return
            if len(row) != expected_width:
                warnings.append(
                    {
                        "row": row_num,
                        "code": ErrorCode.MALFORMED_CSV_ROW.value,
                        "expected_columns": expected_width,
                        "actual_columns": len(row),
                    }
                )
                return
            record: dict[str, str | None] = {}
            for c_idx, col_name in enumerate(columns):
                val = row[c_idx]
                if is_formula_injection_risk(val):
                    warnings.append(
                        {
                            "row": row_num,
                            "column": col_name,
                            "code": ErrorCode.FORMULA_INJECTION_SANITIZED.value,
                        }
                    )
                record[col_name] = val
            rows_out.append(
                SpreadsheetRowCIR(
                    document_id=document_id,
                    sheet_index=0,
                    row_number=row_num,
                    data=record,
                )
            )

        for idx in range(header_idx + 1, len(prefix_rows)):
            _consume_row(prefix_numbers[idx], prefix_rows[idx])

        current_row_num = prefix_numbers[-1]
        while True:
            if current_row_num >= max_rows:
                raise ValueError(f"CSV exceeds max row limit ({max_rows}).")
            try:
                raw_row = next(reader)
            except StopIteration:
                break
            except csv.Error as exc:
                current_row_num += 1
                warnings.append(
                    {
                        "row": current_row_num,
                        "code": ErrorCode.MALFORMED_CSV_ROW.value,
                        "message": str(exc)[:120],
                    }
                )
                continue
            current_row_num += 1
            _consume_row(current_row_num, [cell_to_clean_str(cell) for cell in raw_row[:max_cols]])

    sheet = SheetCIR(
        document_id=document_id,
        sheet_index=0,
        sheet_name="csv_default",
        status="completed",
        detected_header_row=prefix_numbers[header_idx],
        columns=columns,
        row_count=len(rows_out),
        encoding=encoding,
        delimiter=delimiter,
        warnings=warnings,
        processing_ms=int((time.perf_counter() - started) * 1000),
    )
    return sheet, rows_out
