"""API tests for paginated GET /api/v1/documents and owner-wide Analytics summary."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.repository import DocumentRepository
from app.features.documents.router import get_document_service
from app.features.documents.router import router as documents_router
from app.features.documents.service import DocumentService


def _settings() -> Settings:
    return Settings(
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
    )


def _user() -> UserResponse:
    return UserResponse(
        id="u1",
        email="x1@yopmail.com",
        full_name="Sadim Hasan",
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )


class _PaginatedDocRepo(DocumentRepository):
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._all = docs

    async def list_documents_paginated(
        self, owner_id: str, *, page: int = 1, page_size: int = 10
    ) -> tuple[list[dict[str, Any]], int]:
        owned = [d for d in self._all if d["owner_id"] == owner_id]
        owned.sort(key=lambda d: (d["created_at"], d["_id"]), reverse=True)
        start = max(0, (page - 1) * page_size)
        return owned[start : start + page_size], len(owned)

    async def summarize_documents(self, owner_id: str) -> dict[str, int]:
        owned = [d for d in self._all if d["owner_id"] == owner_id]
        return {
            "total": len(owned),
            "done": sum(1 for d in owned if d["status"] == "completed"),
            "active": sum(1 for d in owned if d["status"] in ("queued", "processing")),
            "issues": sum(1 for d in owned if d["status"] in ("failed", "partial_failure")),
        }


async def test_list_documents_pagination_and_owner_summary() -> None:
    base = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    statuses = [
        "completed",
        "completed",
        "completed",
        "completed",
        "completed",
        "completed",
        "completed",
        "processing",
        "queued",
        "failed",
        "partial_failure",
    ]
    docs: list[dict[str, Any]] = []
    for idx, st in enumerate(statuses):
        ts = base + timedelta(minutes=idx)
        docs.append(
            {
                "_id": ObjectId(),
                "job_id": ObjectId(),
                "owner_id": "u1",
                "original_filename": f"doc_{idx + 1}.pdf",
                "file_kind": "pdf",
                "file_size_bytes": 1024 + idx,
                "status": st,
                "total_pages": 1,
                "processed_pages": 1 if st == "completed" else 0,
                "failed_pages": 1 if st == "failed" else 0,
                "total_sheets": 0,
                "warnings": [],
                "error_code": None,
                "review_status": "verified" if st == "completed" else None,
                "created_at": ts,
                "updated_at": ts,
            }
        )
    docs.append(
        {
            **docs[0],
            "_id": ObjectId(),
            "owner_id": "u2",
            "original_filename": "other_owner.pdf",
        }
    )

    repo = _PaginatedDocRepo(docs)
    svc = DocumentService(
        repository=repo,
        storage=None,
        arq_pool=None,
        redis=None,
        settings=_settings(),
    )

    @asynccontextmanager
    async def noop(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop)
    app.include_router(documents_router)
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_document_service] = lambda: svc

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        p1 = await client.get("/api/v1/documents?page=1&page_size=5")
        assert p1.status_code == 200
        b1 = p1.json()
        assert b1["total"] == 11
        assert b1["page"] == 1
        assert b1["page_size"] == 5
        assert b1["total_pages"] == 3
        assert b1["has_more"] is True
        assert b1["has_prev"] is False
        assert len(b1["items"]) == 5
        assert b1["items"][0]["original_filename"] == "doc_11.pdf"
        assert b1["summary"] == {"total": 11, "done": 7, "active": 2, "issues": 2}

        p3 = await client.get("/api/v1/documents?page=3&page_size=5")
        assert p3.status_code == 200
        b3 = p3.json()
        assert len(b3["items"]) == 1
        assert b3["items"][0]["original_filename"] == "doc_1.pdf"
        assert b3["has_more"] is False
        assert b3["has_prev"] is True

        bad = await client.get("/api/v1/documents?page=0&page_size=5")
        assert bad.status_code == 422
