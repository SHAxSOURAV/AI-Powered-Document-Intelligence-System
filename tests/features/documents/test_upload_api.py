from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pymupdf
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.repository import DocumentRepository
from app.features.documents.router import get_document_service
from app.features.documents.router import router as documents_router
from app.features.documents.service import DocumentService


class FakeStorage:
    def __init__(self) -> None:
        self.uploaded: dict[str, str] = {}

    def upload_file(self, local_path: Path, key: str, content_type: str) -> None:
        self.uploaded[key] = content_type

    def download_file(self, key: str, local_path: Path) -> None:
        raise NotImplementedError

    def generate_presigned_get_url(self, key: str, expires_in: int = 600) -> str:
        return f"https://r2-private.example/{key}?expires={expires_in}"

    def delete_object(self, key: str) -> None:
        self.uploaded.pop(key, None)


class FakeJob:
    def __init__(self, job_id: str) -> None:
        self.job_id = job_id


class FakeArqPool:
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    async def enqueue_job(self, name: str, *args: Any, **kwargs: Any) -> FakeJob:
        self.enqueued.append((name, args, kwargs))
        return FakeJob(str(kwargs.get("_job_id", "fake-job")))


class FakeDocumentRepository(DocumentRepository):
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self.docs: dict[str, dict[str, Any]] = {}

    async def create_job(self, owner_id: str, total_documents: int) -> dict[str, Any]:
        oid = ObjectId()
        now = datetime.now(tz=UTC)
        job = {
            "_id": oid,
            "owner_id": owner_id,
            "status": "queued",
            "total_documents": total_documents,
            "created_at": now,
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

    async def update_document(self, document_id: str, updates: dict[str, Any]) -> None:
        self.docs[document_id].update(updates)

    async def find_duplicate_by_sha256(
        self, sha256_hash: str, owner_id: str
    ) -> dict[str, Any] | None:
        return next(
            (
                d
                for d in self.docs.values()
                if d["sha256_hash"] == sha256_hash and d["owner_id"] == owner_id
            ),
            None,
        )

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
        if doc and owner_id is not None and doc["owner_id"] != owner_id:
            return None
        return doc


def _build_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    page = doc.new_page()
    page.insert_text((72, 72), text)
    raw = bytes(doc.tobytes())  # type: ignore[no-untyped-call]
    doc.close()  # type: ignore[no-untyped-call]
    return raw


async def test_upload_batch_isolation_dedup_and_presigned_url() -> None:
    settings = Settings(
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
    )
    repo = FakeDocumentRepository()
    storage = FakeStorage()
    pool = FakeArqPool()
    service = DocumentService(
        repository=repo,
        storage=storage,
        arq_pool=pool,  # type: ignore[arg-type]
        redis=None,
        settings=settings,
    )
    fake_user = UserResponse(
        id="user_001",
        email="x1@yopmail.com",
        full_name="Sadim Hasan",
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )

    @asynccontextmanager
    async def noop_lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop_lifespan)
    app.include_router(documents_router)
    app.dependency_overrides[get_current_user] = lambda: fake_user
    app.dependency_overrides[get_document_service] = lambda: service

    pdf_bytes = _build_pdf_bytes("Invoice INV-9001 Acme Total 500.00 USD")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.post(
            "/api/v1/documents/upload",
            files=[
                ("files", ("inv.pdf", pdf_bytes, "application/pdf")),
                ("files", ("inv_copy.pdf", pdf_bytes, "application/pdf")),
                ("files", ("spoofed.pdf", b"<html>not a pdf</html>", "application/pdf")),
            ],
        )
        assert res.status_code == 202
        body = res.json()
        assert body["accepted_count"] == 2
        assert body["rejected_count"] == 1
        assert body["rejected"][0]["error_code"] == ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE.value
        assert body["documents"][1]["warnings"] == [ErrorCode.DUPLICATE_FILE_HASH.value]
        assert len(pool.enqueued) == 2

        doc_id = body["documents"][0]["document_id"]
        url_res = await client.get(f"/api/v1/documents/{doc_id}/download-url")
        assert url_res.status_code == 200
        assert "r2-private.example" in url_res.json()["url"]
        assert "pub-" not in url_res.json()["url"]
