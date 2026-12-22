import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from PIL import Image, ImageDraw

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.repository import DocumentRepository
from app.features.documents.router import get_document_repository, get_document_service
from app.features.documents.router import router as documents_router
from app.features.documents.service import DocumentService
from app.features.documents.validator import FileValidationError, validate_uploaded_file
from app.features.processing.ocr.image_loader import iter_image_frames
from app.features.processing.ocr.local_engine import run_rapidocr
from app.features.processing.ocr.preprocessor import preprocess_conditionally
from app.features.processing.ocr.vision_fallback import run_vision_ocr_fallback
from app.features.processing.pdf.classifier import classify_pdf_page
from app.features.processing.spreadsheets.csv_parser import parse_csv_file


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "mongodb_uri": "mongodb://localhost:27017",
        "db_name": "AI_Task_Test",
        "jwt_secret": "unit-test-access-secret-key-0123456789abcdef",
        "jwt_refresh_secret": "unit-test-refresh-secret-key-fedcba9876543210",
    }
    base.update(overrides)
    return Settings(**base)


def test_encrypted_xlsx_ole2_and_zip_member_limit(tmp_path: Path) -> None:
    enc_xlsx = tmp_path / "protected.xlsx"
    enc_xlsx.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 64 + b"EncryptedPackage")
    with pytest.raises(FileValidationError) as exc:
        validate_uploaded_file(enc_xlsx, "protected.xlsx", enc_xlsx.stat().st_size, _settings())
    assert exc.value.error_code == ErrorCode.ENCRYPTED_FILE

    many_members = tmp_path / "many.xlsx"
    with zipfile.ZipFile(many_members, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        for i in range(10):
            zf.writestr(f"xl/worksheets/s{i}.xml", "<sheet/>")
    with pytest.raises(FileValidationError) as exc_mem:
        validate_uploaded_file(
            many_members,
            "many.xlsx",
            many_members.stat().st_size,
            _settings(max_zip_members=5),
        )
    assert exc_mem.value.error_code == ErrorCode.ZIP_BOMB_DETECTED


def test_tiff_frame_cap_and_height_aware_upscale(tmp_path: Path) -> None:
    tiff = tmp_path / "frames.tiff"
    f1 = Image.new("RGB", (100, 100), (255, 255, 255))
    f2 = Image.new("RGB", (100, 100), (250, 250, 250))
    f3 = Image.new("RGB", (100, 100), (245, 245, 245))
    f1.save(tiff, save_all=True, append_images=[f2, f3])

    with pytest.raises(ValueError, match="frame count"):
        list(iter_image_frames(tiff, max_frames=2))

    tall = Image.new("RGB", (500, 4000), (255, 255, 255))
    _, metrics = preprocess_conditionally(tall, max_pixels=4_000_000)
    assert "upscale_2x" not in metrics.preprocessing_applied


def test_csv_row_limit_enforced(tmp_path: Path) -> None:
    csv_path = tmp_path / "rows.csv"
    lines = ["invoice_no,total"] + [f"INV-{i},10.00" for i in range(1, 40)]
    csv_path.write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(ValueError, match="max row limit"):
        parse_csv_file(csv_path, "doc_rows", max_rows=30)


def test_hybrid_pdf_extracts_image_bboxes(tmp_path: Path) -> None:
    pdf_path = tmp_path / "hybrid.pdf"
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    page = doc.new_page(width=600, height=800)
    page.insert_text(
        (40, 40),
        "INVOICE INV-H1 Supplier Acme Supplies Ltd Customer Care Guide Total 999.00 USD",
    )
    img = Image.new("RGB", (400, 400), (220, 220, 220))
    buf_path = tmp_path / "embed.png"
    img.save(buf_path)
    page.insert_image(
        pymupdf.Rect(50, 150, 500, 600),  # type: ignore[no-untyped-call]
        filename=str(buf_path),
    )
    doc.save(str(pdf_path))  # type: ignore[no-untyped-call]
    doc.close()  # type: ignore[no-untyped-call]

    opened = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
    try:
        cls = classify_pdf_page(opened[0])
        assert cls.state == "hybrid"
        assert len(cls.image_bboxes) == 1
    finally:
        opened.close()  # type: ignore[no-untyped-call]


def test_vision_fallback_safe_without_api_key() -> None:
    img = Image.new("RGB", (200, 80), (255, 255, 255))
    bgr, _ = preprocess_conditionally(img)
    assert run_vision_ocr_fallback(bgr, _settings(anthropic_api_key="")) is None


def test_rapidocr_reads_rendered_invoice_text() -> None:
    img = Image.new("RGB", (800, 200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 60), "INVOICE INV-2026-888 TOTAL 450.00 USD", fill=(0, 0, 0))
    bgr, _ = preprocess_conditionally(img)
    result = run_rapidocr(bgr)
    assert result.text.strip() != ""
    assert "INVOICE" in result.text.upper() or "450" in result.text


class _StubStorage:
    def __init__(self, fail_on_upload: bool = False) -> None:
        self.uploaded: dict[str, str] = {}
        self.deleted: list[str] = []
        self.fail_on_upload = fail_on_upload

    def upload_file(self, local_path: Path, key: str, content_type: str) -> None:
        if self.fail_on_upload:
            raise RuntimeError("R2 boom")
        self.uploaded[key] = content_type

    def download_file(self, key: str, local_path: Path) -> None:
        raise NotImplementedError

    def generate_presigned_get_url(self, key: str, expires_in: int = 600) -> str:
        return f"https://r2-private.example/{key}"

    def delete_object(self, key: str) -> None:
        self.deleted.append(key)
        self.uploaded.pop(key, None)


class _FailingPool:
    async def enqueue_job(self, name: str, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("Redis queue down")


class _StubRepo(DocumentRepository):
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.docs: dict[str, dict[str, Any]] = {}

    async def create_job(self, owner_id: str, total_documents: int) -> dict[str, Any]:
        oid = ObjectId()
        job = {
            "_id": oid,
            "owner_id": owner_id,
            "status": "queued",
            "total_documents": total_documents,
        }
        self.jobs[str(oid)] = job
        return job

    async def update_job_status(
        self, job_id: ObjectId, status_value: str, *, total_documents: int | None = None
    ) -> None:
        job = self.jobs[str(job_id)]
        job["status"] = status_value
        if total_documents is not None:
            job["total_documents"] = total_documents

    async def find_duplicate_by_sha256(
        self, sha256_hash: str, owner_id: str
    ) -> dict[str, Any] | None:
        return None

    async def create_document(self, payload: dict[str, Any]) -> dict[str, Any]:
        oid = ObjectId()
        doc = {**payload, "_id": oid}
        self.docs[str(oid)] = doc
        return doc

    async def find_document(
        self, document_id: str, owner_id: str | None = None
    ) -> dict[str, Any] | None:
        return self.docs.get(document_id)

    async def update_document(self, document_id: str, updates: dict[str, Any]) -> None:
        self.docs[document_id].update(updates)

    async def list_pages_paginated(
        self,
        document_id: str,
        *,
        page: int = 1,
        page_size: int = 20,
        include_blocks: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        all_pages = [
            {"_id": f"p{i}", "document_id": document_id, "page_number": i, "text": f"t{i}"}
            for i in range(1, 26)
        ]
        start = (page - 1) * page_size
        return all_pages[start : start + page_size], len(all_pages)

    async def list_sheets(self, document_id: str) -> list[dict[str, Any]]:
        return []


async def test_batch_limit_rejected_job_and_paginated_pages() -> None:
    repo = _StubRepo()
    storage = _StubStorage()
    service = DocumentService(
        repository=repo,
        storage=storage,
        arq_pool=_FailingPool(),  # type: ignore[arg-type]
        redis=None,
        settings=_settings(max_files_per_batch=1),
    )
    user = UserResponse(
        id="u1",
        email="x1@yopmail.com",
        full_name="Sadim Hasan",
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )

    @asynccontextmanager
    async def noop(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop)
    app.include_router(documents_router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_document_service] = lambda: service
    app.dependency_overrides[get_document_repository] = lambda: repo

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        too_many = await client.post(
            "/api/v1/documents/upload",
            files=[
                ("files", ("a.csv", b"a,b\n1,2\n", "text/csv")),
                ("files", ("b.csv", b"a,b\n3,4\n", "text/csv")),
            ],
        )
        assert too_many.status_code == 400
        assert too_many.json()["detail"]["error_code"] == ErrorCode.BATCH_LIMIT_EXCEEDED.value

        failed_enqueue = await client.post(
            "/api/v1/documents/upload",
            files=[("files", ("a.csv", b"a,b\n1,2\n", "text/csv"))],
        )
        assert failed_enqueue.status_code == 202
        body = failed_enqueue.json()
        assert body["status"] == "rejected"
        job = repo.jobs[body["job_id"]]
        assert job["status"] == "rejected"
        assert job["total_documents"] == 0
        only_doc = next(iter(repo.docs.values()))
        assert only_doc["status"] == "failed"

        doc_id = str(only_doc["_id"])
        pages_res = await client.get(f"/api/v1/documents/{doc_id}/pages?page=2&page_size=20")
        assert pages_res.status_code == 200
        pbody = pages_res.json()
        assert pbody["page"] == 2
        assert pbody["total_pages_stored"] == 25
        assert pbody["has_more"] is False
        assert len(pbody["pages"]) == 5
