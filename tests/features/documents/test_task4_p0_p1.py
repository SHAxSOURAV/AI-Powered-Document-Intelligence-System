"""Focused tests for Task 4 P0/P1 API reliability: RFC 9457, SSE, idempotency, reprocess."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, patch

from bson import ObjectId
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.errors import register_exception_handlers
from app.core.middleware import RequestIDMiddleware
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.repository import DocumentRepository
from app.features.documents.router import get_document_repository, get_document_service
from app.features.documents.router import router as documents_router
from app.features.documents.service import DocumentService
from tests.features.documents.test_upload_api import FakeArqPool, FakeStorage, _build_pdf_bytes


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


class _MemRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self.kv:
            return False
        self.kv[key] = value
        return True

    async def eval(self, script: str, numkeys: int, key: str, token: str) -> int:
        if self.kv.get(key) == token:
            del self.kv[key]
            return 1
        return 0

    async def hgetall(self, key: str) -> dict[str, str]:
        return {}

    async def publish(self, channel: str, message: str) -> int:
        return 1

    def pipeline(self, transaction: bool = True) -> Any:
        store = self.kv

        class _Pipe:
            def __init__(self) -> None:
                self._ops: list[tuple[str, str, int]] = []

            async def __aenter__(self) -> "_Pipe":
                return self

            async def __aexit__(self, *_: Any) -> None:
                return None

            def incrby(self, k: str, n: int) -> None:
                self._ops.append(("incrby", k, n))

            def incr(self, k: str) -> None:
                self._ops.append(("incrby", k, 1))

            def hset(self, k: str, *args: Any, **kwargs: Any) -> None:
                self._ops.append(("noop", k, 0))

            def expire(self, k: str, s: int) -> None:
                self._ops.append(("expire", k, s))

            async def execute(self) -> list[int]:
                out: list[int] = []
                for op, k, n in self._ops:
                    if op == "incrby":
                        val = int(store.get(k, "0")) + n
                        store[k] = str(val)
                        out.append(val)
                    else:
                        out.append(1)
                return out

        return _Pipe()


class _DocRepo(DocumentRepository):
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.docs: dict[str, dict[str, Any]] = {}

    async def create_job(self, owner_id: str, total_documents: int) -> dict[str, Any]:
        oid = ObjectId()
        job = {"_id": oid, "owner_id": owner_id, "status": "queued", "total_documents": 1}
        self.jobs[str(oid)] = job
        return job

    async def update_job_status(
        self, job_id: ObjectId, status_value: str, *, total_documents: int | None = None
    ) -> None:
        self.jobs[str(job_id)]["status"] = status_value

    async def find_duplicate_by_sha256(self, sha256_hash: str, owner_id: str) -> None:
        return None

    async def create_document(self, payload: dict[str, Any]) -> dict[str, Any]:
        oid = ObjectId()
        now = datetime.now(tz=UTC)
        doc = {**payload, "_id": oid, "created_at": now, "updated_at": now}
        self.docs[str(oid)] = doc
        return doc

    async def find_document(
        self, document_id: str, owner_id: str | None = None
    ) -> dict[str, Any] | None:
        doc = self.docs.get(document_id)
        if doc and owner_id and doc["owner_id"] != owner_id:
            return None
        return doc

    async def list_documents(self, owner_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return [d for d in self.docs.values() if d.get("owner_id") == owner_id][:limit]

    async def update_document(self, document_id: str, updates: dict[str, Any]) -> None:
        self.docs[document_id].update(updates)

    async def append_processing_history(self, document_id: str, entry: dict[str, Any]) -> None:
        self.docs[document_id].setdefault("processing_history", []).append(entry)

    async def reset_pages_for_reprocess(
        self, document_id: str, page_numbers: list[int] | None = None, *, force_all: bool = False
    ) -> None:
        return None


async def test_rfc9457_errors_and_request_id_middleware() -> None:
    app = FastAPI()
    register_exception_handlers(app)
    app.add_middleware(RequestIDMiddleware)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret-db-password-leak")

    @app.get("/http-err")
    async def http_err() -> None:
        raise HTTPException(
            status_code=409,
            detail={"error_code": "VERSION_CONFLICT", "message": "Stale version."},
        )

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        r1 = await client.get("/http-err", headers={"X-Request-ID": "req-abc-123"})
        assert r1.status_code == 409
        assert r1.headers["content-type"].startswith("application/problem+json")
        assert r1.headers["x-request-id"] == "req-abc-123"
        assert r1.json()["error_code"] == "VERSION_CONFLICT"
        assert r1.json()["request_id"] == "req-abc-123"

        r2 = await client.get("/boom")
        assert r2.status_code == 500
        assert "secret-db-password-leak" not in r2.text
        assert r2.json()["error_code"] == "INTERNAL_ERROR"
        assert r2.headers["x-request-id"]


async def test_idempotency_retry_after_sse_and_reprocess_state_guard() -> None:
    repo = _DocRepo()
    redis = _MemRedis()
    pool = FakeArqPool()
    svc = DocumentService(
        repository=repo,
        storage=FakeStorage(),
        arq_pool=pool,  # type: ignore[arg-type]
        redis=redis,  # type: ignore[arg-type]
        settings=_settings(),
    )

    @asynccontextmanager
    async def noop(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop)
    app.include_router(documents_router)
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_document_service] = lambda: svc
    app.dependency_overrides[get_document_repository] = lambda: repo

    pdf = _build_pdf_bytes("Invoice INV-42 Total 20.00 USD")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        u1 = await client.post(
            "/api/v1/documents/upload",
            files=[("files", ("inv.pdf", pdf, "application/pdf"))],
            headers={"Idempotency-Key": "idem-001"},
        )
        u2 = await client.post(
            "/api/v1/documents/upload",
            files=[("files", ("inv.pdf", pdf, "application/pdf"))],
            headers={"Idempotency-Key": "idem-001"},
        )
        assert u1.status_code == 202 and u2.status_code == 202
        assert u1.json()["job_id"] == u2.json()["job_id"]
        assert len(pool.enqueued) == 1
        doc_id = u1.json()["documents"][0]["document_id"]
        assert u1.json()["documents"][0]["status_url"] == f"/api/v1/documents/{doc_id}/status"

        st = await client.get(f"/api/v1/documents/{doc_id}/status")
        assert st.status_code == 200
        assert st.headers["retry-after"] == "2"

        blocked = await client.post(
            f"/api/v1/documents/{doc_id}/reprocess",
            json={"scope": "failed_pages_only"},
        )
        assert blocked.status_code == 409

        repo.docs[doc_id]["status"] = "failed"
        rep = await client.post(
            f"/api/v1/documents/{doc_id}/reprocess",
            json={"scope": "extraction_only"},
        )
        assert rep.status_code == 202
        assert rep.json()["attempt_no"] == 1
        assert len(repo.docs[doc_id]["processing_history"]) == 1
        assert pool.enqueued[-1][0] == "extract_document_job"

        repo.docs[doc_id]["status"] = "completed"
        sse = await client.get(f"/api/v1/documents/{doc_id}/events")
        assert sse.status_code == 200
        assert "text/event-stream" in sse.headers["content-type"]
        assert "event: progress" in sse.text
        assert '"status":"completed"' in sse.text or '"status": "completed"' in sse.text


async def test_health_checks_worker_heartbeat() -> None:
    from app.main import create_app

    app = create_app()
    app.state.database = object()
    redis = _MemRedis()
    app.state.redis = redis
    with (
        patch("app.main.ping_database", new=AsyncMock(return_value=None)),
        patch("app.main.ping_redis", new=AsyncMock(return_value=True)),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            down = await client.get("/api/v1/health")
            assert down.status_code == 503
            assert down.json()["worker"] == "unreachable"

            redis.kv["docintel:worker:heartbeat"] = "2026-12-22T00:00:00+00:00"
            up = await client.get("/api/v1/health")
            assert up.status_code == 200
            assert up.json()["worker"] == "ok"


def test_worker_module_imports_without_env() -> None:
    import app.workers.worker as worker_mod

    assert worker_mod.WorkerSettings.max_jobs == 2
    assert worker_mod.WorkerSettings.health_check_interval == 60
