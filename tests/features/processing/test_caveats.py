from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pymupdf
import xlwt
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from PIL import Image

from app.core.config import Settings
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.repository import DocumentRepository
from app.features.documents.router import get_document_repository
from app.features.documents.router import router as documents_router
from app.features.documents.validator import validate_uploaded_file
from app.features.processing.contracts import PageCIR
from app.features.processing.orchestrator import process_document_pipeline
from app.features.processing.pdf.batch_runner import process_pdf_page_range
from app.features.processing.pdf_fanout import process_pdf_batch_pipeline
from app.features.processing.spreadsheets.excel_parser import parse_excel_workbook


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "mongodb_uri": "mongodb://localhost:27017",
        "db_name": "AI_Task_Test",
        "jwt_secret": "unit-test-access-secret-key-0123456789abcdef",
        "jwt_refresh_secret": "unit-test-refresh-secret-key-fedcba9876543210",
    }
    base.update(overrides)
    return Settings(**base)


def test_real_xls_validation_and_multi_sheet_calamine_parse(tmp_path: Path) -> None:
    xls_path = tmp_path / "legacy_invoices.xls"
    wb = xlwt.Workbook()
    ws1 = wb.add_sheet("Q4_Invoices")
    ws1.write(0, 0, "invoice_no")
    ws1.write(0, 1, "supplier")
    ws1.write(0, 2, "total")
    ws1.write(1, 0, "004821")
    ws1.write(1, 1, "Acme Ltd")
    ws1.write(1, 2, "125.50")
    ws2 = wb.add_sheet("Summary")
    ws2.write(0, 0, "metric")
    ws2.write(0, 1, "value")
    ws2.write(1, 0, "count")
    ws2.write(1, 1, "1")
    wb.save(str(xls_path))

    meta = validate_uploaded_file(
        xls_path, "legacy_invoices.xls", xls_path.stat().st_size, _settings()
    )
    assert meta.file_kind == "xls"

    sheets, rows = parse_excel_workbook(xls_path, "doc_xls_001")
    assert len(sheets) == 2
    assert sheets[0].sheet_name == "Q4_Invoices"
    assert sheets[0].status == "completed"
    assert sheets[0].row_count == 1
    first_row = next(r for r in rows if r.sheet_index == 0)
    assert first_row.data["invoice_no"] == "004821"
    assert first_row.data["total"] == "125.50"


def test_hybrid_pdf_extracts_digital_tables_alongside_image_ocr(tmp_path: Path) -> None:
    pdf_path = tmp_path / "hybrid_table.pdf"
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    page = doc.new_page(width=600, height=800)
    page.insert_text((40, 40), "INVOICE INV-HT1 Supplier Acme Supplies Ltd Total 250.00 USD")
    for x in (40, 220, 340, 460):
        page.draw_line((x, 70), (x, 130))
    for y in (70, 100, 130):
        page.draw_line((40, y), (460, y))
    page.insert_text((48, 90), "Description")
    page.insert_text((228, 90), "Qty")
    page.insert_text((348, 90), "Amount")
    page.insert_text((48, 120), "Widget A")
    page.insert_text((228, 120), "10")
    page.insert_text((348, 120), "250.00")

    img = Image.new("RGB", (400, 400), (245, 245, 245))
    img_path = tmp_path / "scan_attach.png"
    img.save(img_path)
    page.insert_image(
        pymupdf.Rect(50, 200, 500, 650),  # type: ignore[no-untyped-call]
        filename=str(img_path),
    )
    doc.save(str(pdf_path))  # type: ignore[no-untyped-call]
    doc.close()  # type: ignore[no-untyped-call]

    results = process_pdf_page_range(pdf_path, "doc_ht1", 1, 1, _settings())
    assert len(results) == 1
    item = results[0]
    assert item.routing_decision == "hybrid"
    assert len(item.tables) >= 1
    flattened = " ".join(" ".join(row) for tbl in item.tables for row in tbl)
    assert "Widget A" in flattened
    assert "250.00" in flattened


class _LocalStorage:
    def __init__(self, file_path: Path) -> None:
        self._file_path = file_path

    def upload_file(self, local_path: Path, key: str, content_type: str) -> None:
        raise NotImplementedError

    def download_file(self, key: str, local_path: Path) -> None:
        local_path.write_bytes(self._file_path.read_bytes())

    def generate_presigned_get_url(self, key: str, expires_in: int = 600) -> str:
        return f"https://example/{key}"

    def delete_object(self, key: str) -> None:
        return None


class _FakePool:
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    async def enqueue_job(self, name: str, *args: Any, **kwargs: Any) -> Any:
        self.enqueued.append((name, args, kwargs))
        return None


class _FanoutRepo(DocumentRepository):
    def __init__(self, doc_oid: ObjectId, job_oid: ObjectId) -> None:
        self.doc_oid = doc_oid
        self.job_oid = job_oid
        self.doc: dict[str, Any] = {
            "_id": doc_oid,
            "job_id": job_oid,
            "owner_id": "u1",
            "original_filename": "big.pdf",
            "storage_key": "uploads/u1/pdf/big.pdf",
            "file_kind": "pdf",
            "status": "queued",
            "total_pages": 0,
        }
        self.pages: dict[int, PageCIR] = {}
        self.job_refreshes = 0

    async def find_document(
        self, document_id: str, owner_id: str | None = None
    ) -> dict[str, Any] | None:
        return self.doc if document_id == str(self.doc_oid) else None

    async def update_document(self, document_id: str, updates: dict[str, Any]) -> None:
        self.doc.update(updates)

    async def get_completed_page_numbers(self, document_id: str) -> set[int]:
        return {n for n, p in self.pages.items() if p.status == "completed"}

    async def count_pages_by_status(self, document_id: str) -> tuple[int, int]:
        completed = sum(1 for p in self.pages.values() if p.status == "completed")
        failed = sum(1 for p in self.pages.values() if p.status == "failed")
        return completed, failed

    async def upsert_pages_bulk(self, pages: list[PageCIR]) -> None:
        for page in pages:
            self.pages[page.page_number] = page

    async def refresh_job_status(self, job_id: ObjectId) -> str:
        self.job_refreshes += 1
        return str(self.doc["status"])

    async def close_latest_history_attempt(
        self, document_id: str, status_value: str, error_code: str | None = None
    ) -> None:
        return None

    async def find_sheet(self, document_id: str, sheet_index: int) -> dict[str, Any] | None:
        if sheet_index != 0:
            return None
        return {"sheet_index": 0, "sheet_name": "Invoices", "columns": ["invoice_no", "total"]}

    async def list_sheet_rows_paginated(
        self,
        document_id: str,
        sheet_index: int,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = [
            {
                "sheet_index": 0,
                "row_number": i,
                "data": {"invoice_no": f"INV-{i}", "total": "10.00"},
            }
            for i in range(1, 6)
        ]
        start = (page - 1) * page_size
        return rows[start : start + page_size], len(rows)


async def test_pdf_parallel_fanout_and_race_free_finalization(tmp_path: Path) -> None:
    pdf_path = tmp_path / "big.pdf"
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    for i in range(1, 6):
        page = doc.new_page()
        page.insert_text((60, 60), f"Invoice page {i} digital text payload for batch fanout check.")
    doc.save(str(pdf_path))  # type: ignore[no-untyped-call]
    doc.close()  # type: ignore[no-untyped-call]

    doc_oid = ObjectId()
    job_oid = ObjectId()
    repo = _FanoutRepo(doc_oid, job_oid)
    pool = _FakePool()
    settings = _settings(pdf_batch_size=2)

    outcome = await process_document_pipeline(
        document_id=str(doc_oid),
        repo=repo,
        storage=_LocalStorage(pdf_path),
        redis=None,
        settings=settings,
        arq_pool=pool,  # type: ignore[arg-type]
    )
    assert outcome == "dispatched"
    assert len(pool.enqueued) == 3
    assert [call[0] for call in pool.enqueued] == ["process_pdf_batch_job"] * 3
    job_ids = [call[2]["_job_id"] for call in pool.enqueued]
    assert len(set(job_ids)) == 3

    for idx, call in enumerate(pool.enqueued):
        _, args, _ = call
        res = await process_pdf_batch_pipeline(
            document_id=args[0],
            start_page=args[1],
            end_page=args[2],
            repo=repo,
            storage=_LocalStorage(pdf_path),
            redis=None,
            settings=settings,
        )
        if idx < 2:
            assert res == "batch_completed"
        else:
            assert res == "completed"

    assert repo.doc["status"] == "completed"
    assert repo.doc["processed_pages"] == 5
    assert repo.job_refreshes == 1


async def test_sheet_rows_endpoint_paginates() -> None:
    doc_oid = ObjectId()
    repo = _FanoutRepo(doc_oid, ObjectId())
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
    app.dependency_overrides[get_document_repository] = lambda: repo

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get(f"/api/v1/documents/{doc_oid}/sheets/0/rows?page=1&page_size=2")
        assert res.status_code == 200
        body = res.json()
        assert body["sheet_name"] == "Invoices"
        assert body["total_rows"] == 5
        assert body["has_more"] is True
        assert len(body["rows"]) == 2
        assert body["rows"][0]["data"]["invoice_no"] == "INV-1"

        missing = await client.get(f"/api/v1/documents/{doc_oid}/sheets/9/rows")
        assert missing.status_code == 404
