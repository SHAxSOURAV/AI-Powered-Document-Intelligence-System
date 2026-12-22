"""Fast OpenCV Image Quality Assessment (IQA) metrics."""

from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from app.features.processing.contracts import QualityMetrics

BLUR_LOW_THRESHOLD = 100.0
BLUR_SEVERE_THRESHOLD = 60.0
CONTRAST_LOW_STD = 35.0
SKEW_CORRECTION_THRESHOLD = 1.5


def estimate_skew_angle(gray: NDArray[Any]) -> float:
    """Estimate dominant text-line skew angle in degrees using minAreaRect."""
    inverted = cv2.bitwise_not(gray)
    _, thresh = cv2.threshold(inverted, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(thresh > 0))
    if coords.size < 200:
        return 0.0
    if len(coords) > 20_000:
        step = max(1, len(coords) // 20_000)
        coords = coords[::step]
    # Note: coords are (y, x); flip to (x, y) for cv2.minAreaRect.
    pts = np.ascontiguousarray(coords[:, ::-1], dtype=np.float32)
    angle = float(cv2.minAreaRect(pts)[-1])
    if angle < -45.0:
        angle = -(90.0 + angle)
    elif angle > 45.0:
        angle = 90.0 - angle
    else:
        angle = -angle
    return round(angle, 2) if abs(angle) <= 30.0 else 0.0


def assess_image_quality(bgr: NDArray[np.uint8]) -> QualityMetrics:
    height, width = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    mean_val, std_val = cv2.meanStdDev(gray)
    contrast_mean = float(mean_val[0][0])
    contrast_std = float(std_val[0][0])
    skew_angle = estimate_skew_angle(gray)
    is_low = blur_score < BLUR_LOW_THRESHOLD or contrast_std < CONTRAST_LOW_STD
    return QualityMetrics(
        blur_score=round(blur_score, 2),
        contrast_std=round(contrast_std, 2),
        contrast_mean=round(contrast_mean, 2),
        skew_angle=skew_angle,
        width=width,
        height=height,
        is_low_quality=is_low,
    )
