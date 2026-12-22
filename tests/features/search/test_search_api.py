"""API tests for Task 5 search routing, validation, dedup, caching, and 503 fallback."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from bson import Decimal128, ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.router import router as documents_router
from app.features.search.cache import bump_owner_cache_version, get_cached_search_response
from app.features.search.repository import SearchIndexNotReadyError, SearchRepository
from app.features.search.router import get_search_service
from app.features.search.router import router as search_router
from app.features.search.service import SearchService
from tests.features.search.test_search import _MemRedis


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


class _FakeEmbedder:
    def __init__(self) -> None:
        self.query_calls = 0

    async def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]

    async def embed_query(self, query: str) -> list[float]:
        self.query_calls += 1
        return [0.1, 0.2, 0.3]


class _FakeSearchRepo(SearchRepository):
    def __init__(self, *, raise_not_ready: bool = False) -> None:
        self.raise_not_ready = raise_not_ready
        self.shared_doc_id = ObjectId()

    async def search_filter_only(self, **kw: Any) -> tuple[list[dict[str, Any]], str | None]:
        assert kw["owner_id"] == "u1"
        assert kw["min_total"] == Decimal("500")
        return (
            [
                {
                    "_id": ObjectId(),
                    "document_id": self.shared_doc_id,
                    "start_page": 1,
                    "document_type": "invoice",
                    "review_status": "verified",
                    "effective_data": {
                        "invoice_number": "INV-120",
                        "supplier_name": "Acme Ltd",
                        "currency": "USD",
                        "invoice_date": "2026-03-01",
                        "total": Decimal128("1200.50"),
                    },
                    "created_at": datetime.now(tz=UTC),
                }
            ],
            None,
        )

    async def search_keyword(self, **kw: Any) -> list[dict[str, Any]]:
        if self.raise_not_ready:
            raise SearchIndexNotReadyError("missing index")
        return [
            {
                "_id": ObjectId(),
                "document_id": self.shared_doc_id,
                "chunk_type": "invoice_summary",
                "page_number": 1,
                "score": 4.2,
                "text": "Acme invoice INV-120",
                "currency": "USD",
                "status": "verified",
                "total": Decimal128("1200.50"),
            }
        ]

    async def search_semantic(self, **kw: Any) -> list[dict[str, Any]]:
        return await self.search_keyword(**kw)

    async def search_hybrid(self, **kw: Any) -> list[dict[str, Any]]:
        if self.raise_not_ready:
            raise SearchIndexNotReadyError("building")
        return [
            {
                "_id": ObjectId(),
                "document_id": self.shared_doc_id,
                "chunk_type": "page_chunk",
                "page_number": 2,
                "scoreDetails": {
                    "value": 0.031,
                    "details": [{"inputPipelineName": "lexical", "value": 1.2}],
                },
                "text": "Cloud hosting bill",
                "currency": "USD",
                "status": "verified",
                "total": Decimal128("1200.50"),
            },
            {
                "_id": ObjectId(),
                "document_id": self.shared_doc_id,
                "chunk_type": "invoice_summary",
                "page_number": 1,
                "scoreDetails": {
                    "value": 0.025,
                    "details": [{"inputPipelineName": "lexical", "value": 0.7}],
                },
                "text": "Duplicate chunk for same document",
                "currency": "USD",
                "status": "verified",
                "total": Decimal128("1200.50"),
            },
            {
                "_id": ObjectId(),
                "document_id": ObjectId(),
                "chunk_type": "page_chunk",
                "page_number": 1,
                "scoreDetails": {
                    "value": 0.008,
                    "details": [
                        {"inputPipelineName": "lexical", "value": 0.0},
                        {"inputPipelineName": "vector", "value": 0.77},
                    ],
                },
                "text": "Unrelated vector noise screenshot",
                "currency": "BDT",
                "status": "completed",
                "total": Decimal128("0.00"),
            },
        ]


async def test_search_validation_dedup_caching_invalidation_and_503() -> None:
    redis = _MemRedis()
    embedder = _FakeEmbedder()
    repo = _FakeSearchRepo()
    svc = SearchService(
        search_repo=repo,
        embedder=embedder,
        redis=redis,  # type: ignore[arg-type]
        settings=_settings(),
    )

    @asynccontextmanager
    async def noop(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop)
    app.include_router(search_router)
    app.include_router(documents_router)
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_search_service] = lambda: svc

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        bad_num = await client.get("/api/v1/documents/search?min_total=abc")
        assert bad_num.status_code == 400
        assert bad_num.json()["detail"]["error_code"] == "BAD_REQUEST"

        bad_range = await client.get("/api/v1/documents/search?min_total=500&max_total=100")
        assert bad_range.status_code == 400

        bad_date = await client.get(
            "/api/v1/documents/search?date_from=2026-05-01&date_to=2026-03-01"
        )
        assert bad_date.status_code == 400

        f_res = await client.get("/api/v1/documents/search?min_total=500")
        assert f_res.status_code == 200 and f_res.json()["mode_used"] == "filter"
        assert embedder.query_calls == 0

        h1 = await client.get("/api/v1/documents/search?q=cloud+hosting&mode=hybrid")
        assert h1.status_code == 200
        assert h1.json()["returned"] == 1
        assert h1.json()["cached"] is False
        assert embedder.query_calls == 1

        h_all = await client.get(
            "/api/v1/documents/search?q=cloud+hosting&mode=hybrid&dedupe_by_document=false"
        )
        assert h_all.json()["returned"] == 2
        assert embedder.query_calls == 1

        h2 = await client.get("/api/v1/documents/search?q=cloud+hosting&mode=hybrid")
        assert h2.json()["cached"] is True

        await bump_owner_cache_version(redis, "u1")  # type: ignore[arg-type]
        assert await get_cached_search_response(redis, "u1", {"q": "cloud hosting"}) is None  # type: ignore[arg-type]
        h3 = await client.get("/api/v1/documents/search?q=cloud+hosting&mode=hybrid")
        assert h3.json()["cached"] is False

        repo.raise_not_ready = True
        not_ready = await client.get("/api/v1/documents/search?q=new+query&mode=keyword")
        assert not_ready.status_code == 503
        assert not_ready.json()["detail"]["error_code"] == "SEARCH_INDEX_NOT_READY"
