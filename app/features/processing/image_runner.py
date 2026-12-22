"""Streaming single-image and multi-page TIFF processor with Tier 1/2 OCR."""

import time
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.processing.contracts import PageCIR
from app.features.processing.ocr.image_loader import iter_image_frames
from app.features.processing.ocr.local_engine import run_rapidocr
from app.features.processing.ocr.preprocessor import preprocess_conditionally
from app.features.processing.ocr.vision_fallback import (
    run_vision_ocr_fallback,
    should_escalate_to_vision,
)


def process_image_file(
    path: Path,
    document_id: str,
    settings: Settings,
    only_pages: set[int] | None = None,
    skip_pages: set[int] | None = None,
) -> list[PageCIR]:
    """Stream frames one by one, apply conditional prep, run RapidOCR + Tier 2 hook."""
    skip = skip_pages or set()
    is_tiff = path.suffix.lower() in (".tif", ".tiff")
    results: list[PageCIR] = []

    for idx, img, init_steps in iter_image_frames(
        path,
        max_pixels=settings.max_image_pixels,
        max_frames=settings.max_tiff_frames,
    ):
        if only_pages is not None and idx not in only_pages:
            continue
        if idx in skip:
            continue
        source_type = "tiff_frame" if is_tiff else "image"
        started = time.perf_counter()
        try:
            bgr, quality = preprocess_conditionally(
                img,
                initial_steps=init_steps,
                max_pixels=settings.max_image_pixels,
            )
            ocr = run_rapidocr(bgr)
            warnings: list[dict[str, Any]] = []
            if quality.is_low_quality:
                warnings.append(
                    {"code": ErrorCode.LOW_IMAGE_QUALITY.value, "blur_score": quality.blur_score}
                )
            text = ocr.text
            routing = "ocr_tier1"
            escalate, reason = should_escalate_to_vision(
                ocr_confidence=ocr.average_confidence,
                quality=quality,
                text=text,
                settings=settings,
            )
            if escalate:
                if ocr.average_confidence is not None:
                    warnings.append(
                        {
                            "code": ErrorCode.LOW_OCR_CONFIDENCE.value,
                            "score": ocr.average_confidence,
                        }
                    )
                vision_text = run_vision_ocr_fallback(bgr, settings)
                if vision_text:
                    text = vision_text
                    warnings.append({"code": "TIER2_VISION_APPLIED", "reason": reason})
                else:
                    warnings.append(
                        {"code": ErrorCode.TIER2_VISION_REQUIRED.value, "reason": reason}
                    )
                routing = "ocr_tier2_vision"
            results.append(
                PageCIR(
                    document_id=document_id,
                    page_number=idx,
                    source_type=source_type,  # type: ignore[arg-type]
                    routing_decision=routing,  # type: ignore[arg-type]
                    status="completed",
                    text=text,
                    blocks=ocr.blocks,
                    ocr_confidence=ocr.average_confidence,
                    quality_metrics=quality,
                    warnings=warnings,
                    processing_ms=int((time.perf_counter() - started) * 1000),
                )
            )
        except Exception as exc:
            results.append(
                PageCIR(
                    document_id=document_id,
                    page_number=idx,
                    source_type=source_type,  # type: ignore[arg-type]
                    routing_decision="failed",
                    status="failed",
                    error_code=ErrorCode.OCR_FAILED.value,
                    error_message=str(exc)[:300],
                    processing_ms=int((time.perf_counter() - started) * 1000),
                )
            )
    return results
