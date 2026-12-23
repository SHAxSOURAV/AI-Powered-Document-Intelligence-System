"""Gap-coverage tests using programmatic builders and deterministic eval scorer checks."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import Settings
from app.features.processing.pdf.batch_runner import process_pdf_page_range
from app.features.processing.spreadsheets.csv_parser import parse_csv_file
from app.features.processing.spreadsheets.excel_parser import parse_excel_workbook
from app.features.validation.cross_verifier import reconcile_extractions
from tests.fixtures.builders import (
    build_digital_pdf,
    build_multipage_tiff,
    build_scanned_invoice_image,
    build_xls,
    build_xlsx,
)


def _settings() -> Settings:
    return Settings(
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
    )


def test_programmatic_builders_generate_valid_multiformat_fixtures(tmp_path: Path) -> None:
    pdf = build_digital_pdf(
        tmp_path / "clean.pdf",
        [["INVOICE INV-1001 Supplier: Acme Cloud Ltd Bill To: Beta Corp Total: 100.00 USD"]],
    )
    pages = process_pdf_page_range(pdf, "d1", 1, 1, _settings(), enable_ocr=False)
    assert len(pages) == 1 and pages[0].status == "completed"

    img = build_scanned_invoice_image(
        tmp_path / "blur.png", ["INVOICE", "Total 50"], blur_radius=1.5
    )
    assert img.stat().st_size > 0

    tiff = build_multipage_tiff(tmp_path / "multi.tiff", [["Page 1"], ["Page 2"]])
    assert tiff.stat().st_size > 0

    xlsx = build_xlsx(tmp_path / "book.xlsx", {"S1": [["invoice_no", "total"], ["INV-1", "10.00"]]})
    sheets, rows = parse_excel_workbook(xlsx, "d2")
    assert len(sheets) == 1 and len(rows) == 1

    xls = build_xls(tmp_path / "old.xls", [["invoice_no", "total"], ["004821", "12.00"]])
    _, xls_rows = parse_excel_workbook(xls, "d3")
    assert xls_rows[0].data["invoice_no"] == "004821"


def test_eval_metrics_decimal_order_invariant_and_percentiles() -> None:
    eval_metrics = pytest.importorskip("eval.metrics")
    score_header_field = eval_metrics.score_header_field
    score_line_items_f1 = eval_metrics.score_line_items_f1
    f1_from_counts = eval_metrics.f1_from_counts
    percentile = eval_metrics.percentile

    assert score_header_field("total", "1.250,50", "1250.50") is True
    assert score_header_field("total", "100.00", "100.01") is True
    assert score_header_field("total", "100.00", "100.05") is False
    assert score_header_field("invoice_date", "18/02/2026", "2026-02-18") is True
    assert score_header_field("currency", "Taka", "BDT") is True
    assert score_header_field("tax", None, "5.00") is False
    assert score_header_field("tax", None, None) is True

    exp_items = [
        {"description": "Cloud Hosting", "amount": "300.00"},
        {"description": "Support Fee", "amount": "100.00"},
    ]
    act_items = [
        {"description": "Support Fee", "amount": "100.00"},
        {"description": "Cloud Hosting", "amount": "300.00"},
    ]
    tp, n_exp, n_act = score_line_items_f1(exp_items, act_items)
    assert f1_from_counts(tp, n_exp, n_act) == 1.0
    assert percentile([10.0, 20.0, 30.0, 40.0, 50.0], 50.0) == 30.0
    assert percentile([10.0, 20.0, 30.0, 40.0, 50.0], 95.0) == 48.0


def test_cross_verify_eval_pair_outcomes() -> None:
    src = [
        {
            "extraction_id": "s1",
            "document_type": "invoice",
            "effective_data": {
                "normalized_supplier_name": "acme cloud",
                "normalized_invoice_number": "INV1",
                "currency": "USD",
                "total": "440.00",
            },
        },
        {
            "extraction_id": "s2",
            "document_type": "invoice",
            "effective_data": {
                "normalized_supplier_name": "beta labs",
                "normalized_invoice_number": "INV2",
                "currency": "USD",
                "total": "500.00",
            },
        },
    ]
    tgt = [
        {
            "extraction_id": "t1",
            "document_type": "invoice",
            "effective_data": {
                "normalized_supplier_name": "acme cloud",
                "normalized_invoice_number": "INV1",
                "currency": "USD",
                "total": "440.00",
            },
        },
        {
            "extraction_id": "t2",
            "document_type": "invoice",
            "effective_data": {
                "normalized_supplier_name": "beta labs",
                "normalized_invoice_number": "INV2",
                "currency": "USD",
                "total": "520.00",
            },
        },
        {
            "extraction_id": "t3",
            "document_type": "invoice",
            "effective_data": {
                "normalized_supplier_name": "gamma",
                "normalized_invoice_number": "INV3",
                "currency": "USD",
                "total": "90.00",
            },
        },
    ]
    status_val, _, counts, _ = reconcile_extractions(src, tgt, tolerance=Decimal("0.02"))
    assert status_val == "PARTIAL"
    assert counts["matched"] == 1
    assert counts["mismatch"] == 1
    assert counts["missing_in_source"] == 1


def test_csv_header_detection_skips_malformed_wider_row(tmp_path: Path) -> None:
    csv_path = tmp_path / "sheet_05_bad_row_formula.csv"
    csv_path.write_text(
        "invoice_no,supplier,total\n"
        "INV-F1,=SUM(1+1),50.00\n"
        "INV-BAD,Too,Many,Columns,Here\n"
        "INV-F2,Safe Vendor,80.00\n",
        encoding="utf-8",
    )
    sheet, rows = parse_csv_file(csv_path, "doc-csv-5")
    assert sheet.detected_header_row == 1
    assert sheet.columns == ["invoice_no", "supplier", "total"]
    assert sheet.row_count == 2
    assert [r.data["invoice_no"] for r in rows] == ["INV-F1", "INV-F2"]
    codes = {w["code"] for w in sheet.warnings}
    assert "MALFORMED_CSV_ROW" in codes
    assert "FORMULA_INJECTION_SANITIZED" in codes
