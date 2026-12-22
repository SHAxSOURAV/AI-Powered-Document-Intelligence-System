"""Fast PyMuPDF digital text/block extractor with reusable pdfplumber table parsing."""

from typing import Any

from app.features.processing.contracts import TextBlock


def extract_digital_blocks(page: Any) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    for entry in page.get_text("blocks"):
        if len(entry) < 7 or entry[6] != 0:
            continue
        text = str(entry[4]).strip()
        if not text:
            continue
        bbox = [
            round(float(entry[0]), 1),
            round(float(entry[1]), 1),
            round(float(entry[2]), 1),
            round(float(entry[3]), 1),
        ]
        blocks.append(TextBlock(text=text, bbox=bbox, confidence=None))
    return blocks


def has_table_cues(page: Any) -> bool:
    drawings = page.get_drawings()
    return len(drawings) >= 4


def extract_tables_from_plumber_pdf(plumber_pdf: Any, page_index: int) -> list[list[list[str]]]:
    """Extract tables from an already-opened pdfplumber PDF handle."""
    tables_out: list[list[list[str]]] = []
    if page_index >= len(plumber_pdf.pages):
        return tables_out
    raw_tables = plumber_pdf.pages[page_index].extract_tables() or []
    for tbl in raw_tables:
        cleaned_rows: list[list[str]] = []
        for row in tbl:
            if row is None:
                continue
            cleaned_rows.append(["" if cell is None else str(cell).strip() for cell in row])
        if cleaned_rows:
            tables_out.append(cleaned_rows)
    return tables_out
