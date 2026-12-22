import zipfile
from pathlib import Path

import pymupdf
import pytest
from openpyxl import Workbook
from PIL import Image

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.documents.validator import FileValidationError, validate_uploaded_file


def _settings() -> Settings:
    return Settings(
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
    )


def _make_pdf(path: Path, text: str, encrypt: bool = False) -> None:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    page = doc.new_page()
    page.insert_text((72, 72), text)
    if encrypt:
        doc.save(  # type: ignore[no-untyped-call]
            str(path),
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw="secret",
            owner_pw="owner",
        )
    else:
        doc.save(str(path))  # type: ignore[no-untyped-call]
    doc.close()  # type: ignore[no-untyped-call]


def test_empty_file_rejected(tmp_path: Path) -> None:
    target = tmp_path / "empty.pdf"
    target.write_bytes(b"")
    with pytest.raises(FileValidationError) as exc:
        validate_uploaded_file(target, "empty.pdf", 0, _settings())
    assert exc.value.error_code == ErrorCode.EMPTY_FILE


def test_spoofed_pdf_extension_rejected(tmp_path: Path) -> None:
    target = tmp_path / "fake.pdf"
    target.write_text("<html><body>not a pdf</body></html>", encoding="utf-8")
    with pytest.raises(FileValidationError) as exc:
        validate_uploaded_file(target, "fake.pdf", target.stat().st_size, _settings())
    assert exc.value.error_code == ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE


def test_encrypted_pdf_rejected(tmp_path: Path) -> None:
    target = tmp_path / "locked.pdf"
    _make_pdf(target, "Invoice #1001 confidential data for testing encryption.", encrypt=True)
    with pytest.raises(FileValidationError) as exc:
        validate_uploaded_file(target, "locked.pdf", target.stat().st_size, _settings())
    assert exc.value.error_code == ErrorCode.ENCRYPTED_FILE


def test_valid_digital_pdf_accepted(tmp_path: Path) -> None:
    target = tmp_path / "invoice.pdf"
    _make_pdf(target, "Invoice INV-1001 Supplier Acme Total 1150.00 USD Date 2026-03-04")
    meta = validate_uploaded_file(target, "invoice.pdf", target.stat().st_size, _settings())
    assert meta.file_kind == "pdf"
    assert meta.unit_count == 1


def test_zip_bomb_xlsx_rejected(tmp_path: Path) -> None:
    target = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", "A" * (5 * 1024 * 1024))
    with pytest.raises(FileValidationError) as exc:
        validate_uploaded_file(target, "bomb.xlsx", target.stat().st_size, _settings())
    assert exc.value.error_code == ErrorCode.ZIP_BOMB_DETECTED


def test_valid_xlsx_accepted(tmp_path: Path) -> None:
    target = tmp_path / "sheet.xlsx"
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["invoice_no", "total"])
    ws.append(["INV-1", "100.00"])
    wb.save(target)
    wb.close()
    meta = validate_uploaded_file(target, "sheet.xlsx", target.stat().st_size, _settings())
    assert meta.file_kind == "xlsx"


def test_truncated_image_and_multipage_tiff(tmp_path: Path) -> None:
    bad_png = tmp_path / "bad.png"
    bad_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
    with pytest.raises(FileValidationError) as exc:
        validate_uploaded_file(bad_png, "bad.png", bad_png.stat().st_size, _settings())
    assert exc.value.error_code in (
        ErrorCode.CORRUPTED_CONTAINER,
        ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE,
    )

    tiff_path = tmp_path / "scan.tiff"
    frame1 = Image.new("RGB", (200, 100), (255, 255, 255))
    frame2 = Image.new("RGB", (200, 100), (245, 245, 245))
    frame1.save(tiff_path, save_all=True, append_images=[frame2])
    meta = validate_uploaded_file(tiff_path, "scan.tiff", tiff_path.stat().st_size, _settings())
    assert meta.file_kind == "image"
    assert meta.unit_count == 2


def test_csv_null_byte_rejected_and_valid_csv_accepted(tmp_path: Path) -> None:
    valid_csv = tmp_path / "data.csv"
    valid_csv.write_text("invoice_no,supplier,total\n004821,Acme,120.50\n", encoding="utf-8")
    meta = validate_uploaded_file(valid_csv, "data.csv", valid_csv.stat().st_size, _settings())
    assert meta.file_kind == "csv"

    null_csv = tmp_path / "bad.csv"
    null_csv.write_bytes(b"invoice_no,total\n\x00\x01\x02,10\n")
    with pytest.raises(FileValidationError) as exc:
        validate_uploaded_file(null_csv, "bad.csv", null_csv.stat().st_size, _settings())
    assert exc.value.error_code == ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE
