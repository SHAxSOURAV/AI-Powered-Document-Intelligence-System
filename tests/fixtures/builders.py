"""Programmatic binary builders for PDF, image/TIFF, XLSX, XLS, CSV, and corrupt files."""

from pathlib import Path

import openpyxl
import pymupdf
import xlwt
from PIL import Image, ImageDraw, ImageFilter, ImageFont


def _load_font(size: int = 20) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in ("arial.ttf", "DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"):
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def build_digital_pdf(
    path: Path,
    pages_lines: list[list[str]],
    *,
    password: str | None = None,
) -> Path:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    try:
        for lines in pages_lines:
            page = doc.new_page(width=595, height=842)
            y = 56
            for line in lines:
                page.insert_text((48, y), line, fontsize=10.5)
                y += 18
        if password:
            doc.save(  # type: ignore[no-untyped-call]
                str(path),
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                user_pw=password,
                owner_pw=f"owner-{password}",
            )
        else:
            doc.save(str(path))  # type: ignore[no-untyped-call]
    finally:
        doc.close()  # type: ignore[no-untyped-call]
    return path


def build_scanned_invoice_image(
    path: Path,
    lines: list[str],
    *,
    rotate_deg: float = 0.0,
    blur_radius: float = 0.0,
    low_contrast: bool = False,
) -> Path:
    bg = (225, 225, 220) if low_contrast else (255, 255, 255)
    fg = (115, 115, 115) if low_contrast else (15, 15, 15)
    height = max(480, 120 + len(lines) * 38)
    img = Image.new("RGB", (1100, height), bg)
    draw = ImageDraw.Draw(img)
    font = _load_font(22)
    y = 48
    for line in lines:
        draw.text((48, y), line, fill=fg, font=font)
        y += 38
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    if rotate_deg != 0.0:
        img = img.rotate(rotate_deg, expand=True, fillcolor=bg)
    img.save(path)
    return path


def build_multipage_tiff(path: Path, page_lines_list: list[list[str]]) -> Path:
    font = _load_font(22)
    frames: list[Image.Image] = []
    for lines in page_lines_list:
        img = Image.new("RGB", (1100, 640), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        y = 48
        for line in lines:
            draw.text((48, y), line, fill=(15, 15, 15), font=font)
            y += 38
        frames.append(img)
    frames[0].save(path, save_all=True, append_images=frames[1:])
    return path


def build_xlsx(
    path: Path,
    sheets: dict[str, list[list[str | float | int | None]]],
    *,
    merge_ranges: dict[str, list[str]] | None = None,
) -> Path:
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(title=name)
        assert ws is not None
        if first:
            ws.title = name
            first = False
        for row in rows:
            ws.append(row)
        for rng in (merge_ranges or {}).get(name, []):
            ws.merge_cells(rng)
    wb.save(path)
    return path


def build_xls(path: Path, rows: list[list[str]]) -> Path:
    wb = xlwt.Workbook()
    ws = wb.add_sheet("Invoices")
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            ws.write(r_idx, c_idx, val)
    wb.save(str(path))
    return path
