"""Per-page PDF classifier: Digital Clean, Garbled CMap, Hybrid (with bboxes), or Scanned."""

import re
from dataclasses import dataclass, field
from typing import Any, Literal

PageState = Literal["digital_clean", "garbled_digital", "hybrid", "scanned"]

_CID_TOKEN_RE = re.compile(r"\(cid:\d+\)")
MIN_DIGITAL_CHARS = 50
IMAGE_SCANNED_COVERAGE = 0.70
IMAGE_HYBRID_COVERAGE = 0.30
MAX_GARBLED_RATIO = 0.15


@dataclass(frozen=True)
class PageClassification:
    state: PageState
    raw_text: str
    image_coverage: float
    garbled_ratio: float
    image_bboxes: list[tuple[float, float, float, float]] = field(default_factory=list)


def compute_garbled_ratio(text: str) -> float:
    if not text:
        return 0.0
    cid_hits = len(_CID_TOKEN_RE.findall(text)) * 6
    bad_chars = sum(1 for ch in text if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\n\r\t"))
    return min(1.0, (cid_hits + bad_chars) / max(1, len(text)))


def extract_image_regions(
    page: Any,
) -> tuple[float, list[tuple[float, float, float, float]]]:
    rect = page.rect
    page_area = float(rect.width * rect.height)
    if page_area <= 0:
        return 0.0, []
    covered = 0.0
    bboxes: list[tuple[float, float, float, float]] = []
    for info in page.get_image_info():
        bbox = info.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        x0 = max(float(bbox[0]), float(rect.x0))
        y0 = max(float(bbox[1]), float(rect.y0))
        x1 = min(float(bbox[2]), float(rect.x1))
        y1 = min(float(bbox[3]), float(rect.y1))
        width = max(0.0, x1 - x0)
        height = max(0.0, y1 - y0)
        area = width * height
        if area <= 0:
            continue
        covered += area
        if area / page_area >= 0.05:
            bboxes.append((x0, y0, x1, y1))
    return min(1.0, covered / page_area), bboxes


def classify_pdf_page(page: Any) -> PageClassification:
    raw_text = str(page.get_text("text") or "")
    stripped = raw_text.strip()
    garbled_ratio = compute_garbled_ratio(raw_text)
    image_coverage, image_bboxes = extract_image_regions(page)

    if len(stripped) < MIN_DIGITAL_CHARS:
        return PageClassification(
            "scanned", raw_text, round(image_coverage, 4), round(garbled_ratio, 4), image_bboxes
        )
    if garbled_ratio > MAX_GARBLED_RATIO:
        return PageClassification(
            "garbled_digital",
            raw_text,
            round(image_coverage, 4),
            round(garbled_ratio, 4),
            image_bboxes,
        )
    if image_coverage >= IMAGE_SCANNED_COVERAGE:
        return PageClassification(
            "scanned", raw_text, round(image_coverage, 4), round(garbled_ratio, 4), image_bboxes
        )
    if image_coverage >= IMAGE_HYBRID_COVERAGE:
        return PageClassification(
            "hybrid", raw_text, round(image_coverage, 4), round(garbled_ratio, 4), image_bboxes
        )
    return PageClassification(
        "digital_clean", raw_text, round(image_coverage, 4), round(garbled_ratio, 4), image_bboxes
    )
