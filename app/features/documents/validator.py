"""Stage 1 Zero-Trust Gatekeeper: Magika, streaming ZIP bomb guard, and integrity checks."""

import zipfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pymupdf
from magika import Magika
from PIL import UnidentifiedImageError
from PIL.Image import DecompressionBombError

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.processing.contracts import FileKind
from app.features.processing.ocr.image_loader import verify_image_integrity

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_READ_CHUNK_BYTES = 64 * 1024

ALLOWED_EXT_TO_KIND: dict[str, FileKind] = {
    ".pdf": "pdf",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".tif": "image",
    ".tiff": "image",
    ".xlsx": "xlsx",
    ".xlsm": "xlsx",
    ".xls": "xls",
    ".csv": "csv",
}

MAGIKA_LABEL_TO_KIND: dict[str, FileKind] = {
    "pdf": "pdf",
    "jpeg": "image",
    "png": "image",
    "tiff": "image",
    "xlsx": "xlsx",
    "xlsm": "xlsx",
    "xls": "xls",
    "csv": "csv",
    "tsv": "csv",
}


class FileValidationError(Exception):
    def __init__(self, error_code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


@dataclass(frozen=True)
class ValidatedFileMeta:
    file_kind: FileKind
    detected_label: str
    mime_type: str
    unit_count: int


@lru_cache(maxsize=1)
def _get_magika() -> Magika:
    return Magika()


def _is_encrypted_ooxml_ole(path: Path) -> bool:
    """Detect password-protected XLSX wrapped inside an OLE2 container."""
    with path.open("rb") as fh:
        header = fh.read(8)
        if header != OLE2_MAGIC:
            return False
        sample = fh.read(65_536)
    return b"EncryptedPackage" in sample or b"E\x00n\x00c\x00r\x00y\x00p\x00t\x00e\x00d" in sample


def _check_xlsx_zip_safety(path: Path, settings: Settings) -> None:
    """Stream-verify ZIP members while counting actual decompressed bytes."""
    max_total = settings.max_zip_uncompressed_bytes
    max_ratio = settings.max_zip_ratio
    max_members = settings.max_zip_members
    compressed_file_size = max(1, path.stat().st_size)
    actual_total = 0

    try:
        with zipfile.ZipFile(path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_members:
                raise FileValidationError(
                    ErrorCode.ZIP_BOMB_DETECTED,
                    f"XLSX archive exceeds max member count ({max_members}).",
                )
            names = {info.filename for info in infos}
            if "[Content_Types].xml" not in names or not any(n.startswith("xl/") for n in names):
                raise FileValidationError(
                    ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE,
                    "ZIP archive does not contain valid XLSX workbook entries.",
                )
            for info in infos:
                if info.flag_bits & 0x1:
                    raise FileValidationError(
                        ErrorCode.ENCRYPTED_FILE,
                        "XLSX archive contains encrypted entries.",
                    )
                with zf.open(info, "r") as member:
                    while True:
                        chunk = member.read(ZIP_READ_CHUNK_BYTES)
                        if not chunk:
                            break
                        actual_total += len(chunk)
                        if actual_total > max_total:
                            raise FileValidationError(
                                ErrorCode.ZIP_BOMB_DETECTED,
                                "XLSX decompressed payload exceeds safe limit.",
                            )
                        if (
                            actual_total > 1024 * 1024
                            and (actual_total / compressed_file_size) > max_ratio
                        ):
                            raise FileValidationError(
                                ErrorCode.ZIP_BOMB_DETECTED,
                                "XLSX compression ratio exceeds safe limit.",
                            )
    except zipfile.BadZipFile as exc:
        raise FileValidationError(
            ErrorCode.CORRUPTED_CONTAINER,
            "Invalid or truncated XLSX ZIP container.",
        ) from exc
    except RuntimeError as exc:
        if "encrypted" in str(exc).lower() or "password" in str(exc).lower():
            raise FileValidationError(
                ErrorCode.ENCRYPTED_FILE,
                "XLSX archive is password-protected.",
            ) from exc
        raise FileValidationError(
            ErrorCode.CORRUPTED_CONTAINER,
            f"XLSX archive error: {exc}",
        ) from exc


def _inspect_pdf(path: Path, settings: Settings) -> int:
    try:
        doc = pymupdf.open(str(path))  # type: ignore[no-untyped-call]
    except Exception as exc:
        raise FileValidationError(
            ErrorCode.CORRUPTED_CONTAINER,
            f"PDF header or xref is unreadable: {exc}",
        ) from exc
    try:
        if doc.needs_pass:
            raise FileValidationError(
                ErrorCode.ENCRYPTED_FILE,
                "PDF is password-protected and cannot be processed.",
            )
        page_count = len(doc)
        if page_count == 0:
            raise FileValidationError(ErrorCode.EMPTY_FILE, "PDF contains zero pages.")
        if page_count > settings.max_pdf_pages:
            raise FileValidationError(
                ErrorCode.FILE_TOO_LARGE,
                f"PDF exceeds max page limit ({settings.max_pdf_pages}).",
            )
        return page_count
    finally:
        doc.close()  # type: ignore[no-untyped-call]


def _inspect_image(path: Path, settings: Settings) -> int:
    try:
        return verify_image_integrity(
            path,
            max_pixels=settings.max_image_pixels,
            max_frames=settings.max_tiff_frames,
        )
    except DecompressionBombError as exc:
        raise FileValidationError(
            ErrorCode.FILE_TOO_LARGE,
            "Image exceeds safe pixel decompression limit.",
        ) from exc
    except ValueError as exc:
        raise FileValidationError(ErrorCode.FILE_TOO_LARGE, str(exc)) from exc
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise FileValidationError(
            ErrorCode.CORRUPTED_CONTAINER,
            f"Image file is corrupted or truncated: {exc}",
        ) from exc


def _inspect_xls(path: Path) -> int:
    with path.open("rb") as fh:
        header = fh.read(8)
    if header != OLE2_MAGIC:
        raise FileValidationError(
            ErrorCode.CORRUPTED_CONTAINER,
            "XLS file is missing a valid OLE2 header.",
        )
    return 1


def _inspect_csv(path: Path) -> int:
    with path.open("rb") as fh:
        sample = fh.read(8192)
    if b"\x00" in sample:
        raise FileValidationError(
            ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE,
            "Binary null bytes detected in claimed CSV file.",
        )
    return 1


def validate_uploaded_file(
    path: Path,
    original_filename: str,
    file_size: int,
    settings: Settings,
) -> ValidatedFileMeta:
    if file_size <= 0:
        raise FileValidationError(ErrorCode.EMPTY_FILE, "Uploaded file is empty (0 bytes).")
    if file_size > settings.max_upload_bytes:
        raise FileValidationError(
            ErrorCode.FILE_TOO_LARGE,
            f"File exceeds {settings.max_upload_mb} MB upload limit.",
        )

    ext = Path(original_filename).suffix.lower()
    claimed_kind = ALLOWED_EXT_TO_KIND.get(ext)
    if claimed_kind is None:
        raise FileValidationError(
            ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE,
            f"Unsupported file extension '{ext or '(none)'}'.",
        )

    if claimed_kind == "xlsx" and _is_encrypted_ooxml_ole(path):
        raise FileValidationError(
            ErrorCode.ENCRYPTED_FILE,
            "XLSX file is password-protected (OLE2 EncryptedPackage).",
        )

    res = _get_magika().identify_path(path)
    if not res.ok:
        raise FileValidationError(
            ErrorCode.CORRUPTED_CONTAINER,
            "Content-type detector failed to inspect file.",
        )
    detected_label = str(res.output.label).lower()
    mime_type = str(res.output.mime_type)
    detected_kind = MAGIKA_LABEL_TO_KIND.get(detected_label)

    if claimed_kind == "xlsx" and detected_label in ("zip", "xlsx", "xlsm", "ooxml"):
        detected_kind = "xlsx"
    if claimed_kind == "xls" and detected_label in ("ole", "xls", "msword", "doc"):
        detected_kind = "xls"

    if detected_kind != claimed_kind:
        raise FileValidationError(
            ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE,
            f"Extension '{ext}' does not match detected content '{detected_label}'.",
        )

    if claimed_kind == "pdf":
        units = _inspect_pdf(path, settings)
    elif claimed_kind == "image":
        units = _inspect_image(path, settings)
    elif claimed_kind == "xlsx":
        _check_xlsx_zip_safety(path, settings)
        units = 1
    elif claimed_kind == "xls":
        units = _inspect_xls(path)
    else:
        units = _inspect_csv(path)

    return ValidatedFileMeta(
        file_kind=claimed_kind,
        detected_label=detected_label,
        mime_type=mime_type,
        unit_count=units,
    )