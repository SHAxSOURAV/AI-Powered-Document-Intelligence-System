"""Conditional image preprocessing with pixel cap, illumination fix, and denoising."""

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from app.features.processing.contracts import QualityMetrics
from app.features.processing.ocr.quality import (
    BLUR_LOW_THRESHOLD,
    CONTRAST_LOW_STD,
    SKEW_CORRECTION_THRESHOLD,
    assess_image_quality,
)

MIN_WIDTH_PX = 1000
MAX_WIDTH_PX = 4000
DARK_MEAN_THRESHOLD = 120.0
NOISE_HIGH_THRESHOLD = 28.0


def pil_rgb_to_bgr(image: Image.Image) -> NDArray[np.uint8]:
    arr = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)  # type: ignore[return-value]


def _estimate_high_freq_noise(bgr: NDArray[np.uint8]) -> float:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    residual = cv2.absdiff(gray, blurred)
    return float(residual.std())


def _rotate_image(bgr: NDArray[np.uint8], angle: float) -> NDArray[np.uint8]:
    h, w = bgr.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(  # type: ignore[return-value]
        bgr,
        matrix,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def _normalize_illumination(bgr: NDArray[np.uint8]) -> NDArray[np.uint8]:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)
    normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
    return cv2.cvtColor(normalized, cv2.COLOR_GRAY2BGR)  # type: ignore[return-value]


def _apply_clahe(bgr: NDArray[np.uint8]) -> NDArray[np.uint8]:
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)
    merged = cv2.merge((l_enhanced, a_chan, b_chan))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)  # type: ignore[return-value]


def _gentle_unsharp_mask(bgr: NDArray[np.uint8]) -> NDArray[np.uint8]:
    blurred = cv2.GaussianBlur(bgr, (0, 0), sigmaX=1.2)
    return cv2.addWeighted(bgr, 1.35, blurred, -0.35, 0)  # type: ignore[return-value]


def preprocess_conditionally(
    image: Image.Image,
    initial_steps: list[str] | None = None,
    max_pixels: int = 40_000_000,
) -> tuple[NDArray[np.uint8], QualityMetrics]:
    """Assess image quality and apply targeted fixes only when needed."""
    bgr = pil_rgb_to_bgr(image)
    metrics = assess_image_quality(bgr)
    steps = list(initial_steps or [])

    if (
        metrics.width > 0
        and metrics.width < MIN_WIDTH_PX
        and (metrics.width * 2) * (metrics.height * 2) <= max_pixels
    ):
        bgr = cv2.resize(bgr, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)  # type: ignore[assignment]
        steps.append("upscale_2x")
    elif metrics.width > MAX_WIDTH_PX:
        scale = MAX_WIDTH_PX / float(metrics.width)
        bgr = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)  # type: ignore[assignment]
        steps.append("downscale_max_4000")

    if abs(metrics.skew_angle) > SKEW_CORRECTION_THRESHOLD:
        bgr = _rotate_image(bgr, metrics.skew_angle)
        steps.append(f"deskew_{metrics.skew_angle}")

    if metrics.contrast_mean < DARK_MEAN_THRESHOLD:
        bgr = _normalize_illumination(bgr)
        steps.append("illumination_norm")

    if metrics.contrast_std < CONTRAST_LOW_STD or metrics.contrast_mean < DARK_MEAN_THRESHOLD:
        bgr = _apply_clahe(bgr)
        steps.append("clahe_contrast")

    if _estimate_high_freq_noise(bgr) > NOISE_HIGH_THRESHOLD:
        bgr = cv2.fastNlMeansDenoisingColored(bgr, None, 5, 5, 7, 15)  # type: ignore[assignment]
        steps.append("nlmeans_denoise")

    if metrics.blur_score < BLUR_LOW_THRESHOLD:
        bgr = _gentle_unsharp_mask(bgr)
        steps.append("gentle_unsharp")

    metrics.preprocessing_applied = steps
    return bgr, metrics
