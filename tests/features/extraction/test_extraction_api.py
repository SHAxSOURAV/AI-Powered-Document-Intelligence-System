from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.core.queue import get_arq_pool
from app.core.redis import get_optional_redis
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.extraction.protocol import ExtractionCallResult, TokenUsage
from app.features.extraction.repository import ExtractionRepository
from app.features.extraction.router import get_doc_repository, get_extraction_repository
from app.features.extraction.router import router as extraction_router
from app.features.extraction.schemas import (
    BoundaryDecisionList,
    FieldEvidence,
    InvoiceExtractionOutput,
    LineItemExtraction,
    SpreadsheetColumnMapping,
)
from app.features.extraction.service import ExtractionService


def _settings() -> Settings:
    return Settings(
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
        anthropic_api_key="test-key",
        anthropic_model="claude-haiku-5-5",
        anthropic_escalation_model="claude-sonnet-5-6",
    )


class _StubJob:
    def __init__(self, job_id: str) -> None:
        self.job_id = job_id


class _StubArq:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, str]] = []

    async def enqueue_job(self, name: str, document_id: str, **kwargs: Any) -> _StubJob:
        self.jobs.append((name, document_id))
        return _StubJob(str(kwargs.get("_job_id", "extract:test")))


class _StubDocRepo:
    def __init__(self, doc_id: str) -> None:
        self._doc = {
            "_id": ObjectId(doc_id),
            "owner_id": "u1",
            "file_kind": "pdf",
            "original_filename": "multi.pdf",
            "storage_key": "k",
        }

    async def find_document(self, document_id: str, owner_id: str | None = None) -> Any:
        return self._doc if document_id == str(self._doc["_id"]) else None

    async def update_document(self, document_id: str, updates: dict[str, Any]) -> None:
        if document_id == str(self._doc["_id"]):
            self._doc.update(updates)

    async def list_pages_paginated(self, document_id: str, **kwargs: Any) -> Any:
        return (
            [
                {"page_number": 1, "status": "completed", "text": "p1", "ocr_confidence": 0.99},
                {"page_number": 2, "status": "completed", "text": "p2", "ocr_confidence": 0.99},
            ],
            2,
        )

    async def list_sheets(self, document_id: str) -> list[dict[str, Any]]:
        return []


class _StubExtRepo(ExtractionRepository):
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    async def upsert_many(
        self, payloads: list[dict[str, Any]], *, chunk_size: int = 200
    ) -> None:
        self.items.extend(payloads)

    async def list_paginated(
        self, document_id: str, *, page: int = 1, page_size: int = 20
    ) -> tuple[list[dict[str, Any]], int]:
        rows = [
            {
                "extraction_id": str(ObjectId()),
                "document_id": document_id,
                "chunk_index": 0,
                "start_page": 1,
                "end_page": 1,
                "document_type": "invoice",
                "status": "completed",
                "model_id": "claude-haiku-5-5",
                "prompt_version": "extract_invoice_v2",
                "effective_data": {"invoice_number": "INV-1", "total": "100.00"},
            }
        ]
        return rows, 1


async def test_extract_trigger_and_list_endpoints() -> None:
    doc_id = str(ObjectId())
    arq = _StubArq()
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
    app.include_router(extraction_router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_doc_repository] = lambda: _StubDocRepo(doc_id)
    app.dependency_overrides[get_extraction_repository] = lambda: _StubExtRepo()
    app.dependency_overrides[get_arq_pool] = lambda: arq
    app.dependency_overrides[get_optional_redis] = lambda: None
    app.dependency_overrides[get_settings] = _settings

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(f"/api/v1/documents/{doc_id}/extract")
        assert res.status_code == 202
        assert res.json()["status"] == "queued"
        assert arq.jobs == [("extract_document_job", doc_id)]

        listing = await client.get(f"/api/v1/documents/{doc_id}/extractions?page=1&page_size=20")
        assert listing.status_code == 200
        assert listing.json()["total"] == 1
        assert listing.json()["items"][0]["effective_data"]["invoice_number"] == "INV-1"


class _TruncatingExtractor:
    def __init__(self) -> None:
        self.calls = 0

    async def extract_invoice(
        self,
        *,
        pages: list[tuple[int, str]],
        model_id: str,
        image_payloads: list[tuple[int, bytes]] | None = None,
        running_header: str = "",
    ) -> ExtractionCallResult:
        self.calls += 1
        if len(pages) > 1:
            return ExtractionCallResult(
                parsed=None,
                raw_text="{",
                model_id=model_id,
                stop_reason="max_tokens",
                latency_ms=10,
                error_code="LLM_TRUNCATED",
            )
        pnum = pages[0][0]
        return ExtractionCallResult(
            parsed=InvoiceExtractionOutput(
                document_type="invoice",
                evidences=[
                    FieldEvidence(
                        field_name="invoice_number", source_quote=f"p{pnum}", page_number=pnum
                    )
                ],
                invoice_number=f"p{pnum}",
                line_items=[LineItemExtraction(description=f"Item {pnum}", page_number=pnum)],
            ),
            raw_text="{}",
            model_id=model_id,
            stop_reason="end_turn",
            latency_ms=10,
            usage=TokenUsage(input_tokens=100, output_tokens=50),
        )

    async def detect_boundaries(
        self, *, summaries: list[tuple[int, str]], model_id: str
    ) -> BoundaryDecisionList | None:
        return None

    async def map_spreadsheet_columns(
        self,
        *,
        columns: list[str],
        sample_rows: list[dict[str, str | None]],
        model_id: str,
    ) -> SpreadsheetColumnMapping | None:
        return None


async def test_max_tokens_splits_multipage_unit_and_merges_items() -> None:
    doc_id = str(ObjectId())
    ext_repo = _StubExtRepo()
    extractor = _TruncatingExtractor()
    service = ExtractionService(
        doc_repo=_StubDocRepo(doc_id),  # type: ignore[arg-type]
        ext_repo=ext_repo,
        extractor=extractor,
        settings=_settings(),
    )
    out = await service.extract_document(doc_id)
    assert out == "extracted:1"
    assert extractor.calls == 3
    saved = ext_repo.items[0]
    assert len(saved["effective_data"]["line_items"]) == 2
    assert saved["needs_review"] is True
