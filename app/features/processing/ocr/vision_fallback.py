"""Tier 2 Vision LLM escalation via Anthropic Messages API with graceful fallback."""

import base64
import logging
from io import BytesIO

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.core.config import Settings
from app.features.processing.contracts import QualityMetrics
from app.features.processing.ocr.quality import BLUR_SEVERE_THRESHOLD

logger = logging.getLogger(__name__)

_VISION_PROMPT = (
    "Transcribe all visible text, numbers, dates, and table rows from this document image "
    "verbatim in reading order. Do not guess illegible text; omit or mark unclear words as [?]."
)


def should_escalate_to_vision(
    *,
    ocr_confidence: float | None,
    quality: QualityMetrics,
    text: str,
    settings: Settings,
) -> tuple[bool, str | None]:
    """Decide whether a hard page should escalate from Tier 1 RapidOCR to Tier 2 Vision."""
    if ocr_confidence is not None and ocr_confidence < settings.ocr_confidence_threshold:
        return True, f"ocr_confidence_below_{settings.ocr_confidence_threshold}"
    if quality.blur_score < BLUR_SEVERE_THRESHOLD:
        return True, f"severe_blur_{quality.blur_score}"
    if not text.strip() and quality.contrast_std >= 20.0:
        return True, "empty_ocr_with_ink_density"
    return False, None


def _encode_bgr_png_b64(bgr: NDArray[np.uint8]) -> str:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    img = Image.fromarray(rgb)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def run_vision_ocr_fallback(bgr: NDArray[np.uint8], settings: Settings) -> str | None:
    """Invoke Anthropic Vision (Haiku 5.5 default). Returns None if key unset or call fails."""
    if not settings.anthropic_api_key:
        return None
    try:
        from anthropic import Anthropic

        client = Anthropic(
            api_key=settings.anthropic_api_key,
            timeout=settings.vision_timeout_seconds,
        )
        b64_image = _encode_bgr_png_b64(bgr)
        response = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=settings.vision_max_tokens,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _VISION_PROMPT},
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": b64_image,
                            },
                        },
                    ],
                }
            ],
        )
        parts = [block.text for block in response.content if block.type == "text"]
        extracted = "\n".join(parts).strip()
        return extracted if extracted else None
    except Exception as exc:
        logger.warning("Tier 2 Vision fallback failed: %s", exc)
        return None
