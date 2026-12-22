"""Excel parser using python-calamine (primary) and read-only openpyxl guards."""

import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import range_boundaries
from python_calamine import CalamineWorkbook

from app.core.error_codes import ErrorCode
from app.features.processing.contracts import SheetCIR, SpreadsheetRowCIR
from app.features.processing.spreadsheets.table_normalizer import (
    cell_to_clean_str,
    detect_header_row,
    is_formula_injection_risk,
    make_unique_headers,
)

DEFAULT_MAX_ROWS = 50_000
DEFAULT_MAX_COLS = 200


def _read_merged_ranges_from_zip(path: Path) -> dict[str, list[tuple[int, int, int, int]]]:
    """Read merged cell coordinates from XLSX XML without loading DOM into openpyxl."""
    merged_map: dict[str, list[tuple[int, int, int, int]]] = {}
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        return merged_map
    ns_main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    ns_rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
                return merged_map
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            rid_to_target = {
                rel.attrib["Id"]: rel.attrib["Target"].lstrip("/")
                for rel in rels_root
                if "Id" in rel.attrib and "Target" in rel.attrib
            }
            for sheet_el in wb_root.iter(f"{ns_main}sheet"):
                name = sheet_el.attrib.get("name", "")
                rid = sheet_el.attrib.get(ns_rel, "")
                target = rid_to_target.get(rid, "")
                if not target.startswith("xl/"):
                    target = f"xl/{target}"
                if not name or target not in names:
                    continue
                ws_root = ET.fromstring(zf.read(target))
                ranges: list[tuple[int, int, int, int]] = []
                for merge_el in ws_root.iter(f"{ns_main}mergeCell"):
                    ref = merge_el.attrib.get("ref")
                    if not ref:
                        continue
                    min_c, min_r, max_c, max_r = range_boundaries(ref)
                    if None in (min_c, min_r, max_c, max_r):
                        continue
                    ranges.append((int(min_r) - 1, int(min_c) - 1, int(max_r) - 1, int(max_c) - 1))
                merged_map[name] = ranges
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError):
        return merged_map
    return merged_map


def _inspect_xlsx_metadata(
    path: Path,
    max_rows: int,
    max_cols: int,
) -> tuple[
    dict[str, bool],
    dict[str, list[tuple[int, int, int, int]]],
    dict[str, list[tuple[int, int, str]]],
]:
    """Stream XLSX metadata in read-only mode (no full DOM memory load)."""
    hidden_map: dict[str, bool] = {}
    uncomputed_map: dict[str, list[tuple[int, int, str]]] = {}
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        return hidden_map, {}, uncomputed_map

    merged_map = _read_merged_ranges_from_zip(path)
    wb_vals = load_workbook(filename=path, read_only=True, data_only=True)
    wb_formulas = load_workbook(filename=path, read_only=True, data_only=False)
    try:
        for name in wb_vals.sheetnames:
            ws_v = wb_vals[name]
            ws_f = wb_formulas[name]
            hidden_map[name] = ws_v.sheet_state != "visible"
            uncomputed: list[tuple[int, int, str]] = []
            for r_idx, (row_v, row_f) in enumerate(
                zip(
                    ws_v.iter_rows(max_row=max_rows, max_col=max_cols, values_only=True),
                    ws_f.iter_rows(max_row=max_rows, max_col=max_cols, values_only=True),
                    strict=False,
                )
            ):
                for c_idx, (val_v, val_f) in enumerate(zip(row_v, row_f, strict=False)):
                    if isinstance(val_f, str) and val_f.startswith("=") and val_v is None:
                        uncomputed.append((r_idx, c_idx, val_f))
            uncomputed_map[name] = uncomputed
    finally:
        wb_vals.close()
        wb_formulas.close()
    return hidden_map, merged_map, uncomputed_map


def _apply_merged_ffill(
    grid: list[list[str | None]],
    ranges: list[tuple[int, int, int, int]],
    max_cols: int,
) -> None:
    for min_r, min_c, max_r, max_c in ranges:
        if min_r >= len(grid) or min_c >= len(grid[min_r]) or min_c >= max_cols:
            continue
        anchor = grid[min_r][min_c]
        if anchor is None:
            continue
        capped_max_c = min(max_c, max_cols - 1)
        for r in range(min_r, min(max_r + 1, len(grid))):
            row = grid[r]
            while len(row) <= capped_max_c:
                row.append(None)
            for c in range(min_c, capped_max_c + 1):
                if row[c] is None:
                    row[c] = anchor


def parse_excel_workbook(
    path: Path,
    document_id: str,
    *,
    max_rows: int = DEFAULT_MAX_ROWS,
    max_cols: int = DEFAULT_MAX_COLS,
) -> tuple[list[SheetCIR], list[SpreadsheetRowCIR]]:
    """Parse XLSX/XLSM/XLSB/XLS with Calamine plus streaming openpyxl guards."""
    hidden_map, merged_map, uncomputed_map = _inspect_xlsx_metadata(path, max_rows, max_cols)
    workbook = CalamineWorkbook.from_path(str(path))
    sheets_out: list[SheetCIR] = []
    rows_out: list[SpreadsheetRowCIR] = []

    for sheet_idx, name in enumerate(workbook.sheet_names):
        started = time.perf_counter()
        raw_rows = workbook.get_sheet_by_name(name).to_python(skip_empty_area=False)
        if len(raw_rows) > max_rows:
            raise ValueError(f"Sheet '{name}' exceeds max row limit ({max_rows}).")
        grid = [[cell_to_clean_str(cell) for cell in row[:max_cols]] for row in raw_rows]
        if not any(any(cell is not None for cell in row) for row in grid):
            sheets_out.append(
                SheetCIR(
                    document_id=document_id,
                    sheet_index=sheet_idx,
                    sheet_name=name,
                    status="skipped_empty",
                    is_hidden=hidden_map.get(name, False),
                    processing_ms=int((time.perf_counter() - started) * 1000),
                )
            )
            continue

        _apply_merged_ffill(grid, merged_map.get(name, []), max_cols)
        header_idx = detect_header_row(grid)
        max_width = min(max_cols, max(len(r) for r in grid))
        header_row = grid[header_idx] + [None] * max(0, max_width - len(grid[header_idx]))
        columns = make_unique_headers(header_row[:max_width])

        warnings: list[dict[str, Any]] = []
        for r_idx, c_idx, formula_text in uncomputed_map.get(name, []):
            col_name = columns[c_idx] if c_idx < len(columns) else f"column_{c_idx + 1}"
            warnings.append(
                {
                    "row": r_idx + 1,
                    "column": col_name,
                    "code": ErrorCode.UNCOMPUTED_FORMULA_CELL.value,
                }
            )
            if is_formula_injection_risk(formula_text):
                warnings.append(
                    {
                        "row": r_idx + 1,
                        "column": col_name,
                        "code": ErrorCode.FORMULA_INJECTION_SANITIZED.value,
                    }
                )

        data_row_count = 0
        for r_idx in range(header_idx + 1, len(grid)):
            row = grid[r_idx]
            if not any(cell is not None for cell in row):
                continue
            padded = row + [None] * max(0, len(columns) - len(row))
            record: dict[str, str | None] = {}
            for c_idx, col_name in enumerate(columns):
                val = padded[c_idx]
                if is_formula_injection_risk(val):
                    warnings.append(
                        {
                            "row": r_idx + 1,
                            "column": col_name,
                            "code": ErrorCode.FORMULA_INJECTION_SANITIZED.value,
                        }
                    )
                record[col_name] = val
            data_row_count += 1
            rows_out.append(
                SpreadsheetRowCIR(
                    document_id=document_id,
                    sheet_index=sheet_idx,
                    row_number=r_idx + 1,
                    data=record,
                )
            )

        sheets_out.append(
            SheetCIR(
                document_id=document_id,
                sheet_index=sheet_idx,
                sheet_name=name,
                status="completed",
                is_hidden=hidden_map.get(name, False),
                detected_header_row=header_idx + 1,
                columns=columns,
                row_count=data_row_count,
                warnings=warnings,
                processing_ms=int((time.perf_counter() - started) * 1000),
            )
        )
    return sheets_out, rows_out
