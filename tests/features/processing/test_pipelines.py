from pathlib import Path

import numpy as np
import pymupdf
from openpyxl import Workbook
from PIL import Image

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.queue import json_deserializer, json_serializer
from app.features.processing.contracts import QualityMetrics, TextBlock
from app.features.processing.ocr.image_loader import load_image_frames, normalize_to_rgb
from app.features.processing.ocr.local_engine import reconstruct_reading_order
from app.features.processing.ocr.preprocessor import preprocess_conditionally
from app.features.processing.ocr.vision_fallback import should_escalate_to_vision
from app.features.processing.pdf.batch_runner import process_pdf_page_range
from app.features.processing.pdf.classifier import classify_pdf_page
from app.features.processing.spreadsheets.csv_parser import parse_csv_file
from app.features.processing.spreadsheets.excel_parser import parse_excel_workbook
from app.features.processing.spreadsheets.table_normalizer import sanitize_for_export


def _settings() -> Settings:
    return Settings(
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
    )


def test_arq_json_serializer_round_trip() -> None:
    payload = {"f": "process_document_job", "a": ["doc123"], "k": {"enable_ocr": True}}
    raw = json_serializer(payload)
    assert isinstance(raw, bytes)
    assert json_deserializer(raw) == payload


def test_pdf_classifier_and_batch_runner(tmp_path: Path) -> None:
    pdf_path = tmp_path / "mixed.pdf"
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "TAX INVOICE #INV-2026-001 Supplier: Acme Corp Ltd Customer: Care Guide Total: 250.00 USD",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (72, 72), "(cid:12)(cid:13)(cid:14)(cid:15)(cid:16)(cid:17)(cid:18)(cid:19)(cid:20)" * 4
    )
    p3 = doc.new_page()
    p3.insert_text((72, 72), "Page 3")
    doc.save(str(pdf_path))  # type: ignore[no-untyped-call]
    doc.close()  # type: ignore[no-untyped-call]

    opened = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
    try:
        assert classify_pdf_page(opened[0]).state == "digital_clean"
        assert classify_pdf_page(opened[1]).state == "garbled_digital"
        assert classify_pdf_page(opened[2]).state == "scanned"
    finally:
        opened.close()  # type: ignore[no-untyped-call]

    pages = process_pdf_page_range(pdf_path, "doc1", 1, 3, _settings(), enable_ocr=False)
    assert len(pages) == 3
    assert pages[0].routing_decision == "digital_pdf"
    assert pages[0].status == "completed"
    assert "INV-2026-001" in pages[0].text
    assert pages[1].status == "pending"
    assert pages[2].status == "pending"


def test_image_normalization_multipage_tiff_and_iqa(tmp_path: Path) -> None:
    rgba = Image.new("RGBA", (120, 80), (0, 0, 0, 0))
    rgb, steps = normalize_to_rgb(rgba)
    assert rgb.mode == "RGB"
    assert rgb.getpixel((0, 0)) == (255, 255, 255)
    assert "alpha_composite_rgb" in steps

    tiff = tmp_path / "multi.tiff"
    f1 = Image.new("RGB", (500, 300), (240, 240, 240))
    f2 = Image.new("RGB", (500, 300), (200, 200, 200))
    f1.save(tiff, save_all=True, append_images=[f2])
    frames = load_image_frames(tiff)
    assert len(frames) == 2

    flat_bgr, metrics = preprocess_conditionally(f1)
    assert isinstance(flat_bgr, np.ndarray)
    assert metrics.is_low_quality is True
    assert "upscale_2x" in metrics.preprocessing_applied
    assert "gentle_unsharp" in metrics.preprocessing_applied


def test_vision_escalation_and_reading_order() -> None:
    s = _settings()
    bad_q = QualityMetrics(blur_score=40.0, contrast_std=50.0, is_low_quality=True)
    esc, _ = should_escalate_to_vision(ocr_confidence=0.9, quality=bad_q, text="ok", settings=s)
    assert esc is True

    good_q = QualityMetrics(blur_score=220.0, contrast_std=60.0, is_low_quality=False)
    esc_low_conf, _ = should_escalate_to_vision(
        ocr_confidence=0.55, quality=good_q, text="ok", settings=s
    )
    assert esc_low_conf is True

    esc_ok, _ = should_escalate_to_vision(
        ocr_confidence=0.91, quality=good_q, text="ok", settings=s
    )
    assert esc_ok is False

    ordered = reconstruct_reading_order(
        [
            TextBlock(text="250.00", bbox=[300, 102, 360, 120], confidence=0.95),
            TextBlock(text="Widget A", bbox=[10, 100, 120, 118], confidence=0.98),
            TextBlock(text="Header", bbox=[10, 20, 90, 38], confidence=0.99),
        ]
    )
    assert ordered == "Header\nWidget A  250.00"


def test_excel_parser_edge_cases(tmp_path: Path) -> None:
    xlsx = tmp_path / "invoices.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Q4_Invoices"
    ws.append(["Company Report"])
    ws.append([])
    ws.append(["invoice_no", "supplier", "note", "total"])
    ws.append(["004821", "Acme Ltd", "=CMD|' /C calc'!A0", "=SUM(D4:D4)"])
    ws.append([None, None, "normal", "-12.50"])
    ws.merge_cells("B4:B5")

    empty_ws = wb.create_sheet("Blank")
    assert empty_ws is not None
    hidden_ws = wb.create_sheet("Secret")
    hidden_ws.sheet_state = "hidden"
    hidden_ws.append(["k", "v"])
    hidden_ws.append(["a", "1"])
    wb.save(xlsx)
    wb.close()

    sheets, rows = parse_excel_workbook(xlsx, "doc_xlsx")
    assert len(sheets) == 3
    assert sheets[0].sheet_name == "Q4_Invoices"
    assert sheets[0].detected_header_row == 3
    assert sheets[1].status == "skipped_empty"
    assert sheets[2].is_hidden is True

    warning_codes = {w["code"] for w in sheets[0].warnings}
    assert ErrorCode.UNCOMPUTED_FORMULA_CELL.value in warning_codes
    assert ErrorCode.FORMULA_INJECTION_SANITIZED.value in warning_codes

    assert rows[0].data["invoice_no"] == "004821"
    assert rows[1].data["supplier"] == "Acme Ltd"
    assert sanitize_for_export("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert sanitize_for_export("-12.50") == "-12.50"


def test_csv_parser_semicolon_bom_and_bad_rows(tmp_path: Path) -> None:
    csv_path = tmp_path / "eu.csv"
    content = "invoice_no;supplier;total\n00123;Müller GmbH;1250,50\nBROKEN_ROW\n00124;Acme;99,00\n"
    csv_path.write_bytes(b"\xef\xbb\xbf" + content.encode("utf-8"))

    sheet, rows = parse_csv_file(csv_path, "doc_csv")
    assert sheet.encoding == "utf-8-sig"
    assert sheet.delimiter == ";"
    assert sheet.row_count == 2
    assert rows[0].data["invoice_no"] == "00123"
    assert any(w["code"] == ErrorCode.MALFORMED_CSV_ROW.value for w in sheet.warnings)

    win_csv = tmp_path / "win1252.csv"
    win_csv.write_bytes("supplier,note\nCafé Ltd,Paid\n".encode("cp1252"))
    sheet_win, rows_win = parse_csv_file(win_csv, "doc_win")
    assert sheet_win.row_count == 1
    assert rows_win[0].data["supplier"] == "Café Ltd"
