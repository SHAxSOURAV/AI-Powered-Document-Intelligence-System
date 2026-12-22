"""Tier 1 local OCR engine using RapidOCR (ONNX Runtime) with reading-order sort."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numpy.typing import NDArray

from app.features.processing.contracts import TextBlock


@dataclass(frozen=True)
class OCRResult:
    text: str
    blocks: list[TextBlock]
    average_confidence: float | None
    tables: list[list[list[str]]]


@lru_cache(maxsize=1)
def _get_engine() -> object:
    from rapidocr import RapidOCR

    return RapidOCR()


def _box_to_xyxy(
    box: NDArray[np.floating] | list[list[float]],
) -> tuple[float, float, float, float]:
    xs = [float(pt[0]) for pt in box]
    ys = [float(pt[1]) for pt in box]
    return min(xs), min(ys), max(xs), max(ys)


def reconstruct_reading_order(blocks: list[TextBlock], row_tolerance_px: float = 12.0) -> str:
    """Group bounding boxes into visual rows (y, then x) for clean line items."""
    if not blocks:
        return ""
    sorted_by_y = sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0]))
    rows: list[list[TextBlock]] = []
    current_row: list[TextBlock] = [sorted_by_y[0]]
    current_y = sorted_by_y[0].bbox[1]

    for blk in sorted_by_y[1:]:
        if abs(blk.bbox[1] - current_y) <= row_tolerance_px:
            current_row.append(blk)
        else:
            rows.append(sorted(current_row, key=lambda b: b.bbox[0]))
            current_row = [blk]
            current_y = blk.bbox[1]
    rows.append(sorted(current_row, key=lambda b: b.bbox[0]))
    return "\n".join("  ".join(item.text for item in row) for row in rows)


def run_rapidocr(bgr: NDArray[np.uint8]) -> OCRResult:
    engine = _get_engine()
    output = engine(bgr, use_det=True, use_cls=True, use_rec=True)  # type: ignore[operator]
    boxes = getattr(output, "boxes", None)
    txts = getattr(output, "txts", None)
    scores = getattr(output, "scores", None)

    if boxes is None or txts is None or len(txts) == 0:
        return OCRResult(text="", blocks=[], average_confidence=None, tables=[])

    blocks: list[TextBlock] = []
    valid_scores: list[float] = []
    score_list = list(scores) if scores is not None else [None] * len(txts)
    for box, txt, score in zip(boxes, txts, score_list, strict=False):
        cleaned = str(txt).strip()
        if not cleaned:
            continue
        x0, y0, x1, y1 = _box_to_xyxy(box)
        conf = round(float(score), 4) if score is not None else None
        if conf is not None:
            valid_scores.append(conf)
        blocks.append(
            TextBlock(
                text=cleaned,
                bbox=[round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
                confidence=conf,
            )
        )

    avg_conf = round(sum(valid_scores) / len(valid_scores), 4) if valid_scores else None
    text = reconstruct_reading_order(blocks)
    return OCRResult(text=text, blocks=blocks, average_confidence=avg_conf, tables=[])
