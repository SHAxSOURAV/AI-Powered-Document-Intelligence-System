"""Helper builders for MongoDB extraction records and low-OCR page PNG rendering."""

import io
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image, ImageOps, ImageSequence

from app.core.error_codes import ErrorCode
from app.features.extraction.grounding import verify_evidences
from app.features.extraction.normalizer import normalize_extraction
from app.features.extraction.pricing import estimate_cost_usd
from app.features.extraction.prompts import PROMPT_VERSION
from app.features.extraction.protocol import ExtractionCallResult

MAX_VISION_EDGE_PX = 1568


def _encode_vision_jpeg(rgb: Image.Image) -> bytes:
    """Resize to Anthropic-optimal max edge and encode as compact JPEG (<5 MB base64 limit)."""
    if max(rgb.size) > MAX_VISION_EDGE_PX:
        rgb.thumbnail((MAX_VISION_EDGE_PX, MAX_VISION_EDGE_PX), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=85, optimize=True)
    return buf.getvalue()


def render_low_ocr_images(
    local_path: Path,
    file_kind: str,
    page_numbers: list[int],
    dpi: int = 200,
) -> list[tuple[int, bytes]]:
    """Render selected pages or TIFF frames to compact JPEG bytes for Vision extraction."""
    payloads: list[tuple[int, bytes]] = []
    if file_kind == "pdf":
        doc = pymupdf.open(str(local_path))  # type: ignore[no-untyped-call]
        try:
            for pnum in page_numbers:
                if 1 <= pnum <= len(doc):
                    pix: Any = doc[pnum - 1].get_pixmap(dpi=dpi, alpha=False)
                    try:
                        raw_png = bytes(pix.tobytes("png"))
                    finally:
                        pix = None
                    with Image.open(io.BytesIO(raw_png)) as im:
                        payloads.append((pnum, _encode_vision_jpeg(im.convert("RGB"))))
        finally:
            doc.close()  # type: ignore[no-untyped-call]
    elif file_kind == "image":
        wanted = set(page_numbers)
        with Image.open(local_path) as img:
            for idx, frame in enumerate(ImageSequence.Iterator(img), start=1):
                if idx not in wanted:
                    continue
                rgb = ImageOps.exif_transpose(frame.copy()).convert("RGB")
                payloads.append((idx, _encode_vision_jpeg(rgb)))
    return payloads


def build_record_from_call(
    *,
    document_id: str,
    owner_id: str,
    chunk_index: int,
    start_page: int,
    end_page: int,
    call: ExtractionCallResult,
    page_texts: dict[int, str],
    page_ocr: dict[int, float | None],
    escalated: bool,
) -> tuple[dict[str, Any], bool]:
    """Build immutable MongoDB extraction record and return (record, should_escalate)."""
    cost = estimate_cost_usd(call.model_id, call.usage)
    base: dict[str, Any] = {
        "document_id": document_id,
        "owner_id": owner_id,
        "chunk_index": chunk_index,
        "start_page": start_page,
        "end_page": end_page,
        "model_id": call.model_id,
        "prompt_version": PROMPT_VERSION,
        "escalated": escalated,
        "raw_llm_output": call.raw_text,
        "input_tokens": call.usage.input_tokens,
        "output_tokens": call.usage.output_tokens,
        "cache_read_tokens": call.usage.cache_read_tokens,
        "cache_creation_tokens": call.usage.cache_creation_tokens,
        "latency_ms": call.latency_ms,
        "estimated_cost_usd": str(cost),
        "stop_reason": call.stop_reason,
    }
    if call.parsed is None:
        base.update(
            {
                "document_type": "non_invoice",
                "status": "failed",
                "composite_confidence": 0.0,
                "needs_review": True,
                "warnings": [],
                "raw_extraction": {},
                "effective_data": {},
                "evidences": [],
                "grounding_results": [],
                "uncertainty_notes": [],
                "error_code": call.error_code or ErrorCode.LLM_INVALID_SCHEMA.value,
                "error_message": call.error_message,
            }
        )
        return base, False

    parsed = call.parsed
    effective, norm_warnings = normalize_extraction(parsed)
    grounding, composite, ungrounded, g_warnings = verify_evidences(parsed, page_texts, page_ocr)
    all_warnings = norm_warnings + g_warnings
    needs_review = bool(
        all_warnings
        or parsed.uncertainty_notes
        or (parsed.document_type != "non_invoice" and composite < 0.8)
    )
    base.update(
        {
            "document_type": parsed.document_type,
            "status": "completed",
            "composite_confidence": composite,
            "needs_review": needs_review,
            "warnings": all_warnings,
            "raw_extraction": parsed.model_dump(),
            "effective_data": effective,
            "evidences": [ev.model_dump() for ev in parsed.evidences],
            "grounding_results": grounding,
            "uncertainty_notes": list(parsed.uncertainty_notes),
            "error_code": None,
            "error_message": None,
        }
    )
    return base, ungrounded


def build_spreadsheet_record(
    *,
    document_id: str,
    owner_id: str,
    chunk_index: int,
    row_number: int,
    model_id: str,
    raw_data: dict[str, Any],
    effective_data: dict[str, Any],
) -> dict[str, Any]:
    return {
        "document_id": document_id,
        "owner_id": owner_id,
        "chunk_index": chunk_index,
        "start_page": row_number,
        "end_page": row_number,
        "document_type": "invoice",
        "status": "completed",
        "model_id": model_id,
        "prompt_version": PROMPT_VERSION,
        "escalated": False,
        "composite_confidence": 1.0,
        "needs_review": False,
        "warnings": [],
        "raw_extraction": raw_data,
        "raw_llm_output": "",
        "effective_data": effective_data,
        "evidences": [],
        "grounding_results": [],
        "uncertainty_notes": [],
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_creation_tokens": 0,
        "latency_ms": 0,
        "estimated_cost_usd": "0.000000",
        "stop_reason": None,
        "error_code": None,
        "error_message": None,
    }
