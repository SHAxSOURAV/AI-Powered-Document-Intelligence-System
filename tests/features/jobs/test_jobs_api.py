"""Unit and API tests for batch job status and failed-document retry routes."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from bson import ObjectId
from fastapi.testclient import TestClient

from app.core.database import get_database
from app.core.error_codes import ErrorCode
from app.core.queue import get_arq_pool
from app.core.redis import get_optional_redis
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.events_router import get_document_repository
from app.features.documents.schemas import ReprocessResponse
from app.main import app


class _FakeCursor:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        return list(self._rows if length is None else self._rows[:length])


class _FakeCollection:
    def __init__(
        self,
        docs: list[dict[str, Any]] | None = None,
        agg_rows: list[dict[str, Any]] | None = None,
    ) -> None:
        self.docs = docs or []
        self.agg_rows = agg_rows or []
        self.updates: list[tuple[dict[str, Any], dict[str, Any]]] = []

    def _matches(self, doc: dict[str, Any], query: dict[str, Any]) -> bool:
        for key, expected in query.items():
            actual = doc.get(key)
            if isinstance(expected, dict) and "$in" in expected:
                if actual not in expected["$in"]:
                    return False
            elif actual != expected:
                return False
        return True

    async def find_one(
        self, query: dict[str, Any], projection: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, query):
                return dict(doc)
        return None

    def find(
        self, query: dict[str, Any], projection: dict[str, Any] | None = None
    ) -> _FakeCursor:
        return _FakeCursor([dict(d) for d in self.docs if self._matches(d, query)])

    async def aggregate(self, pipeline: list[dict[str, Any]]) -> _FakeCursor:
        return _FakeCursor(self.agg_rows)

    async def update_one(self, query: dict[str, Any], update: dict[str, Any]) -> SimpleNamespace:
        self.updates.append((query, update))
        return SimpleNamespace(matched_count=1, modified_count=1)


def _user(uid: str = "owner-1") -> UserResponse:
    now = datetime.now(tz=UTC)
    return UserResponse(
        id=uid,
        email="x1@yopmail.com",
        full_name="Sadim Hasan",
        role="user",
        is_active=True,
        created_at=now,
        updated_at=now,
    )


def _build_db(
    *,
    job_oid: ObjectId,
    owner_id: str = "owner-1",
    doc_failed_oid: ObjectId | None = None,
    doc_done_oid: ObjectId | None = None,
    agg_rows: list[dict[str, Any]] | None = None,
) -> dict[str, _FakeCollection]:
    now = datetime.now(tz=UTC)
    docs: list[dict[str, Any]] = []
    if doc_done_oid is not None:
        docs.append(
            {
                "_id": doc_done_oid,
                "job_id": job_oid,
                "owner_id": owner_id,
                "original_filename": "ok.pdf",
                "file_kind": "pdf",
                "status": "completed",
                "total_pages": 2,
                "processed_pages": 2,
                "failed_pages": 0,
                "error_code": None,
            }
        )
    if doc_failed_oid is not None:
        docs.append(
            {
                "_id": doc_failed_oid,
                "job_id": job_oid,
                "owner_id": owner_id,
                "original_filename": "broken.pdf",
                "file_kind": "pdf",
                "status": "partial_failure",
                "total_pages": 3,
                "processed_pages": 2,
                "failed_pages": 1,
                "error_code": "OCR_FAILED",
            }
        )
    jobs = [
        {
            "_id": job_oid,
            "owner_id": owner_id,
            "status": "partial_failure" if doc_failed_oid else "completed",
            "total_documents": len(docs),
            "completed_documents": 1 if doc_done_oid else 0,
            "failed_documents": 1 if doc_failed_oid else 0,
            "created_at": now,
            "updated_at": now,
        }
    ]
    return {
        "processing_jobs": _FakeCollection(jobs),
        "documents": _FakeCollection(docs),
        "document_pages": _FakeCollection(agg_rows=agg_rows or []),
    }


def _client_with(
    db: dict[str, _FakeCollection],
    *,
    user: UserResponse | None = None,
    arq_pool: object | None = object(),
) -> TestClient:
    app.dependency_overrides[get_database] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user or _user()
    app.dependency_overrides[get_document_repository] = lambda: object()
    app.dependency_overrides[get_arq_pool] = lambda: arq_pool
    app.dependency_overrides[get_optional_redis] = lambda: None
    return TestClient(app)


def test_get_job_status_returns_page_aggregates_and_checks_owner() -> None:
    job_oid = ObjectId()
    done_oid = ObjectId()
    fail_oid = ObjectId()
    db = _build_db(
        job_oid=job_oid,
        doc_done_oid=done_oid,
        doc_failed_oid=fail_oid,
        agg_rows=[{"_id": "completed", "count": 4}, {"_id": "failed", "count": 1}],
    )
    try:
        client = _client_with(db)
        res = client.get(f"/api/v1/jobs/{job_oid}")
        assert res.status_code == 200
        body = res.json()
        assert body["job_id"] == str(job_oid)
        assert body["total_documents"] == 2
        assert body["completed_documents"] == 1
        assert body["failed_documents"] == 1
        assert body["pages"] == {"total": 5, "completed": 4, "failed": 1, "pending": 0}
        assert body["progress_pct"] == 100.0
        assert len(body["documents"]) == 2

        bad = client.get("/api/v1/jobs/not-an-object-id")
        assert bad.status_code == 404
        assert bad.json()["error_code"] == "JOB_NOT_FOUND"

        app.dependency_overrides[get_current_user] = lambda: _user("other-owner")
        denied = client.get(f"/api/v1/jobs/{job_oid}")
        assert denied.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_reprocess_failed_queues_only_failed_and_skips_conflicts() -> None:
    job_oid = ObjectId()
    done_oid = ObjectId()
    fail_oid_1 = ObjectId()
    fail_oid_2 = ObjectId()
    db = _build_db(job_oid=job_oid, doc_done_oid=done_oid, doc_failed_oid=fail_oid_1)
    db["documents"].docs.append(
        {
            "_id": fail_oid_2,
            "job_id": job_oid,
            "owner_id": "owner-1",
            "original_filename": "busy.pdf",
            "file_kind": "pdf",
            "status": "failed",
            "total_pages": 1,
            "processed_pages": 0,
            "failed_pages": 1,
            "error_code": "OCR_FAILED",
        }
    )

    async def _fake_reprocess(**kwargs: Any) -> tuple[Any, Any]:
        if kwargs["document_id"] == str(fail_oid_1):
            return (
                ReprocessResponse(
                    document_id=str(fail_oid_1),
                    status="queued",
                    scope="failed_pages_only",
                    job_id="arq-1",
                    attempt_no=2,
                ),
                None,
            )
        return (
            None,
            (409, ErrorCode.REPROCESS_IN_PROGRESS, "Document is currently queued or processing."),
        )

    try:
        client = _client_with(db)
        with patch(
            "app.features.jobs.service.execute_reprocess",
            new=AsyncMock(side_effect=_fake_reprocess),
        ):
            res = client.post(f"/api/v1/jobs/{job_oid}/reprocess-failed")
        assert res.status_code == 202
        body = res.json()
        assert body["status"] == "queued"
        assert body["queued_count"] == 1
        assert body["queued_document_ids"] == [str(fail_oid_1)]
        assert len(body["skipped"]) == 1
        assert body["skipped"][0]["document_id"] == str(fail_oid_2)
        assert body["skipped"][0]["error_code"] == "REPROCESS_IN_PROGRESS"
        assert len(db["processing_jobs"].updates) == 1
    finally:
        app.dependency_overrides.clear()


def test_reprocess_failed_returns_503_when_queue_missing() -> None:
    job_oid = ObjectId()
    db = _build_db(job_oid=job_oid)
    try:
        client = _client_with(db, arq_pool=None)
        res = client.post(f"/api/v1/jobs/{job_oid}/reprocess-failed")
        assert res.status_code == 503
        assert res.json()["error_code"] == "QUEUE_UNAVAILABLE"
    finally:
        app.dependency_overrides.clear()
