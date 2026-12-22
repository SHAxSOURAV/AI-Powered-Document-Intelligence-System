"""Chunked streaming upload writer with filename sanitization and on-the-fly SHA-256."""

import hashlib
import re
import tempfile
from pathlib import Path
from uuid import uuid4

import aiofiles
from fastapi import UploadFile

from app.core.error_codes import ErrorCode
from app.features.documents.validator import FileValidationError

STREAM_CHUNK_BYTES = 1024 * 1024
MAX_FILENAME_LENGTH = 255
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_SAFE_EXT_RE = re.compile(r"^\.[a-z0-9]{1,8}$")


def sanitize_filename(raw_name: str | None) -> str:
    """Strip path separators, control characters, and enforce a safe length cap."""
    cleaned = _CTRL_CHARS_RE.sub("", raw_name or "").strip()
    cleaned = cleaned.replace("\\", "/").split("/")[-1].strip()
    cleaned = cleaned.lstrip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return "unnamed"
    if len(cleaned) > MAX_FILENAME_LENGTH:
        stem = Path(cleaned).stem
        ext = Path(cleaned).suffix.lower()
        safe_ext = ext if _SAFE_EXT_RE.match(ext) else ""
        keep = max(1, MAX_FILENAME_LENGTH - len(safe_ext))
        cleaned = f"{stem[:keep]}{safe_ext}"
    return cleaned


def _safe_temp_suffix(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return ext if _SAFE_EXT_RE.match(ext) else ".bin"


async def stream_upload_to_temp(
    upload: UploadFile,
    max_bytes: int,
) -> tuple[Path, int, str]:
    """Stream UploadFile in 1 MB chunks to temp file while computing SHA-256."""
    safe_name = sanitize_filename(upload.filename)
    suffix = _safe_temp_suffix(safe_name)
    temp_dir = Path(tempfile.gettempdir()) / "docintel_uploads"
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp_path = temp_dir / f"{uuid4().hex}{suffix}"

    hasher = hashlib.sha256()
    total_bytes = 0
    try:
        async with aiofiles.open(temp_path, "wb") as out:
            while True:
                chunk = await upload.read(STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise FileValidationError(
                        ErrorCode.FILE_TOO_LARGE,
                        f"File exceeds maximum allowed upload size ({max_bytes} bytes).",
                    )
                hasher.update(chunk)
                await out.write(chunk)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()

    return temp_path, total_bytes, hasher.hexdigest()


def build_storage_key(owner_id: str, file_kind: str, ext: str) -> str:
    safe_ext = ext.lower() if _SAFE_EXT_RE.match(ext.lower()) else ""
    return f"uploads/{owner_id}/{file_kind}/{uuid4().hex}{safe_ext}"
