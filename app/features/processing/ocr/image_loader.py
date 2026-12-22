"""Safe streaming image and multi-page TIFF loader with EXIF fix and hard pixel caps."""

from collections.abc import Iterator
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence
from PIL.Image import DecompressionBombError


def configure_image_limits(max_pixels: int) -> None:
    Image.MAX_IMAGE_PIXELS = max_pixels


def _enforce_pixel_limit(size: tuple[int, int], max_pixels: int) -> None:
    width, height = size
    pixels = max(0, width) * max(0, height)
    if pixels > max_pixels:
        raise DecompressionBombError(
            f"Image frame ({width}x{height} = {pixels} px) exceeds limit {max_pixels}."
        )


def normalize_to_rgb(image: Image.Image) -> tuple[Image.Image, list[str]]:
    steps: list[str] = []
    transposed = ImageOps.exif_transpose(image)
    if transposed is not None:
        if transposed is not image:
            steps.append("exif_transpose")
        image = transposed
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        steps.append("alpha_composite_rgb")
        return background, steps
    if image.mode != "RGB":
        prev_mode = image.mode
        if prev_mode == "I;16":
            image = image.point(lambda x: int(x / 256)).convert("L")
        rgb = image.convert("RGB")
        steps.append(f"mode_{prev_mode}_to_rgb")
        return rgb, steps
    return image.copy(), steps


def iter_image_frames(
    path: Path,
    max_pixels: int = 40_000_000,
    max_frames: int = 200,
) -> Iterator[tuple[int, Image.Image, list[str]]]:
    """Yield normalized RGB frames one at a time without buffering all frames in RAM."""
    configure_image_limits(max_pixels)
    with Image.open(path) as img:
        for index, raw_frame in enumerate(ImageSequence.Iterator(img), start=1):
            if index > max_frames:
                raise ValueError(f"TIFF frame count exceeds limit ({max_frames}).")
            _enforce_pixel_limit(raw_frame.size, max_pixels)
            raw_frame.load()
            normalized, steps = normalize_to_rgb(raw_frame)
            yield index, normalized, steps


def load_image_frames(
    path: Path,
    max_pixels: int = 40_000_000,
    max_frames: int = 200,
) -> list[tuple[Image.Image, list[str]]]:
    """Convenience helper for small fixtures; workers should use iter_image_frames."""
    return [(img, steps) for _, img, steps in iter_image_frames(path, max_pixels, max_frames)]


def verify_image_integrity(
    path: Path,
    max_pixels: int = 40_000_000,
    max_frames: int = 200,
) -> int:
    """Verify image container, enforce pixel & frame caps, reopen after verify()."""
    configure_image_limits(max_pixels)
    with Image.open(path) as img:
        _enforce_pixel_limit(img.size, max_pixels)
        img.verify()
    with Image.open(path) as img:
        count = 0
        for frame in ImageSequence.Iterator(img):
            count += 1
            if count > max_frames:
                raise ValueError(f"Image exceeds max frame limit ({max_frames}).")
            _enforce_pixel_limit(frame.size, max_pixels)
            frame.load()
    return count
