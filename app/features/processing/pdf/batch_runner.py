"""20-page chunk processor for PDFs with hybrid image crop, Tier 2 fallback, and cleanup."""

import io
import time
from pathlib import Path
from typing import Any

import pdfplumber
import pymupdf
from PIL import Image

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.processing.contracts import PageCIR
from app.features.processing.ocr.local_engine import run_rapidocr
from app.features.processing.ocr.preprocessor import preprocess_conditionally
from app.features.processing.ocr.vision_fallback import (
    run_vision_ocr_fallback,
    should_escalate_to_vision,
)
from app.features.processing.pdf.classifier import classify_pdf_page
from app.features.processing.pdf.digital_extractor import (
    extract_digital_blocks,
    extract_tables_from_plumber_pdf,
    has_table_cues,
)

OCR_RENDER_DPI = 250


def _render_region_to_pil(
    page: Any,
    *,
    dpi: int = OCR_RENDER_DPI,
    clip_bbox: tuple[float, float, float, float] | None = None,
) -> Image.Image:
    clip = pymupdf.Rect(*clip_bbox) if clip_bbox is not None else None  # type: ignore[no-untyped-call]
    pix = page.get_pixmap(dpi=dpi, alpha=False, clip=clip)
    try:
        png_bytes = pix.tobytes("png")
    finally:
        pix = None
    with Image.open(io.BytesIO(png_bytes)) as img:
        return img.convert("RGB").copy()


def _ocr_single_image(
    image: Image.Image,
    settings: Settings,
) -> tuple[str, list[Any], float | None, Any, list[dict[str, Any]], str]:
    bgr, quality = preprocess_conditionally(image, max_pixels=settings.max_image_pixels)
    ocr_result = run_rapidocr(bgr)
    warnings: list[dict[str, Any]] = []
    if quality.is_low_quality:
        warnings.append(
            {"code": ErrorCode.LOW_IMAGE_QUALITY.value, "blur_score": quality.blur_score}
        )
    text = ocr_result.text
    routing = "ocr_tier1"
    escalate, reason = should_escalate_to_vision(
        ocr_confidence=ocr_result.average_confidence,
        quality=quality,
        text=text,
        settings=settings,
    )
    if escalate:
        if ocr_result.average_confidence is not None:
            warnings.append(
                {
                    "code": ErrorCode.LOW_OCR_CONFIDENCE.value,
                    "score": ocr_result.average_confidence,
                }
            )
        vision_text = run_vision_ocr_fallback(bgr, settings)
        if vision_text:
            text = vision_text
            warnings.append({"code": "TIER2_VISION_APPLIED", "reason": reason})
        else:
            warnings.append({"code": ErrorCode.TIER2_VISION_REQUIRED.value, "reason": reason})
        routing = "ocr_tier2_vision"
    return text, ocr_result.blocks, ocr_result.average_confidence, quality, warnings, routing


def _ocr_hybrid_regions(
    page: Any,
    digital_text: str,
    bboxes: list[tuple[float, float, float, float]],
    settings: Settings,
) -> tuple[str, list[Any], float | None, Any, list[dict[str, Any]]]:
    """OCR only embedded raster image regions so digital text is never duplicated."""
    texts: list[str] = [digital_text.strip()] if digital_text.strip() else []
    blocks: list[Any] = extract_digital_blocks(page)
    warnings: list[dict[str, Any]] = []
    confidences: list[float] = []
    last_quality: Any = None

    for bbox in bboxes:
        crop = _render_region_to_pil(page, clip_bbox=bbox)
        t, ocr_blocks, conf, quality, region_warnings, _ = _ocr_single_image(crop, settings)
        if t.strip():
            texts.append(t.strip())
        blocks.extend(ocr_blocks)
        warnings.extend(region_warnings)
        if conf is not None:
            confidences.append(conf)
        last_quality = quality

    avg_conf = round(sum(confidences) / len(confidences), 4) if confidences else None
    return "\n\n".join(texts), blocks, avg_conf, last_quality, warnings


def process_pdf_page_range(
    pdf_path: Path,
    document_id: str,
    start_page: int,
    end_page: int,
    settings: Settings,
    *,
    skip_pages: set[int] | None = None,
    enable_ocr: bool = True,
) -> list[PageCIR]:
    """Process 1-indexed inclusive page range [start_page, end_page] safely."""
    skip = skip_pages or set()
    results: list[PageCIR] = []
    doc = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
    plumber_pdf: Any | None = None
    try:
        upper = min(end_page, len(doc))
        for page_num in range(max(1, start_page), upper + 1):
            if page_num in skip:
                continue
            started = time.perf_counter()
            page = None
            try:
                page = doc[page_num - 1]
                cls = classify_pdf_page(page)
                if cls.state == "digital_clean":
                    blocks = extract_digital_blocks(page)
                    tables: list[list[list[str]]] = []
                    if has_table_cues(page):
                        if plumber_pdf is None:
                            plumber_pdf = pdfplumber.open(pdf_path)
                        tables = extract_tables_from_plumber_pdf(plumber_pdf, page_num - 1)
                    results.append(
                        PageCIR(
                            document_id=document_id,
                            page_number=page_num,
                            source_type="pdf_page",
                            routing_decision="digital_pdf",
                            status="completed",
                            text=cls.raw_text.strip(),
                            tables=tables,
                            blocks=blocks,
                            processing_ms=int((time.perf_counter() - started) * 1000),
                        )
                    )
                elif not enable_ocr:
                    results.append(
                        PageCIR(
                            document_id=document_id,
                            page_number=page_num,
                            source_type="pdf_page",
                            routing_decision="ocr_tier1",
                            status="pending",
                            warnings=[{"code": "OCR_DEFERRED"}],
                            processing_ms=int((time.perf_counter() - started) * 1000),
                        )
                    )
                elif cls.state == "hybrid" and cls.image_bboxes:
                    tables = []
                    if has_table_cues(page):
                        if plumber_pdf is None:
                            plumber_pdf = pdfplumber.open(pdf_path)
                        tables = extract_tables_from_plumber_pdf(plumber_pdf, page_num - 1)
                    text, blocks, conf, quality, warnings = _ocr_hybrid_regions(
                        page, cls.raw_text, cls.image_bboxes, settings
                    )
                    results.append(
                        PageCIR(
                            document_id=document_id,
                            page_number=page_num,
                            source_type="pdf_page",
                            routing_decision="hybrid",
                            status="completed",
                            text=text,
                            tables=tables,
                            blocks=blocks,
                            ocr_confidence=conf,
                            quality_metrics=quality,
                            warnings=warnings,
                            processing_ms=int((time.perf_counter() - started) * 1000),
                        )
                    )
                else:
                    img = _render_region_to_pil(page)
                    text, blocks, conf, quality, warnings, routing = _ocr_single_image(
                        img, settings
                    )
                    if cls.state == "garbled_digital":
                        warnings.append(
                            {"code": "GARBLED_CMAP_REROUTED", "ratio": cls.garbled_ratio}
                        )
                    results.append(
                        PageCIR(
                            document_id=document_id,
                            page_number=page_num,
                            source_type="pdf_page",
                            routing_decision=routing,  # type: ignore[arg-type]
                            status="completed",
                            text=text,
                            blocks=blocks,
                            ocr_confidence=conf,
                            quality_metrics=quality,
                            warnings=warnings,
                            processing_ms=int((time.perf_counter() - started) * 1000),
                        )
                    )
            except Exception as exc:
                results.append(
                    PageCIR(
                        document_id=document_id,
                        page_number=page_num,
                        source_type="pdf_page",
                        routing_decision="failed",
                        status="failed",
                        error_code=ErrorCode.PAGE_STREAM_CORRUPT.value,
                        error_message=str(exc)[:300],
                        processing_ms=int((time.perf_counter() - started) * 1000),
                    )
                )
            finally:
                page = None
    finally:
        if plumber_pdf is not None:
            plumber_pdf.close()
        doc.close()  # type: ignore[no-untyped-call]
    return results
