from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from bson import Decimal128, ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.validation.repository import ValidationRepository
from app.features.validation.router import get_validation_repository, get_validation_service
from app.features.validation.router import router as validation_router
from app.features.validation.schemas import ValidationIssue
from app.features.validation.service import ValidationService


def _settings() -> Settings:
    return Settings(
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
    )


class _MemDocRepo:
    def __init__(self, docs: dict[str, dict[str, Any]], sheets: dict[str, Any]) -> None:
        self.docs = docs
        self.sheets = sheets

    async def find_document(self, document_id: str, owner_id: str | None = None) -> Any:
        doc = self.docs.get(document_id)
        if doc and owner_id and doc["owner_id"] != owner_id:
            return None
        return doc

    async def update_document(self, document_id: str, updates: dict[str, Any]) -> None:
        self.docs[document_id].update(updates)

    async def list_sheets(self, document_id: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = self.sheets.get(document_id, [])
        return rows

    async def list_sheet_rows_paginated(self, document_id: str, sheet_index: int, **kw: Any) -> Any:
        rows = [
            {
                "sheet_index": 0,
                "row_number": 1,
                "data": {
                    "invoice_no": "INV-100",
                    "supplier": "Acme Ltd",
                    "invoice_date": "2026-03-01",
                    "currency": "USD",
                    "subtotal": "1000.00",
                    "tax": "150.00",
                    "total": "1150.00",
                },
            }
        ]
        return rows, 1


class _MemValRepo(ValidationRepository):
    def __init__(self, extractions: dict[str, dict[str, Any]]) -> None:
        self.extractions = extractions
        self.errors: list[dict[str, Any]] = []
        self.revisions: list[dict[str, Any]] = []
        self.cross: list[dict[str, Any]] = []

    async def find_duplicate_candidates(self, **kw: Any) -> list[dict[str, Any]]:
        return []

    async def replace_open_errors(
        self,
        *,
        owner_id: str,
        document_id: str,
        extraction_id: str,
        issues: list[ValidationIssue],
    ) -> None:
        self.errors = [
            e
            for e in self.errors
            if not (e["extraction_id"] == extraction_id and e["resolution_status"] == "OPEN")
        ]
        for i in issues:
            self.errors.append(
                {
                    "error_id": str(ObjectId()),
                    "owner_id": owner_id,
                    "document_id": document_id,
                    "extraction_id": extraction_id,
                    **i.model_dump(),
                    "resolution_status": "OPEN",
                }
            )

    async def list_errors(self, owner_id: str, document_id: str) -> list[dict[str, Any]]:
        return [
            {k: v for k, v in e.items() if k != "owner_id"}
            for e in self.errors
            if e["owner_id"] == owner_id and e["document_id"] == document_id
        ]

    async def find_extraction(
        self, owner_id: str, document_id: str, extraction_id: str
    ) -> dict[str, Any] | None:
        ext = self.extractions.get(extraction_id)
        if ext and ext["owner_id"] == owner_id and str(ext["document_id"]) == document_id:
            return ext
        return None

    async def update_extraction_effective(
        self, extraction_id: str, updates: dict[str, Any]
    ) -> None:
        self.extractions[extraction_id].update(updates)

    async def compare_and_update_extraction(
        self,
        extraction_id: str,
        updates: dict[str, Any],
        *,
        expected_version: int | None = None,
    ) -> dict[str, Any] | None:
        ext = self.extractions.get(extraction_id)
        if ext is None:
            return None
        current_ver = int(ext.get("version", 1))
        if expected_version is not None and current_ver != expected_version:
            return None
        ext.update(updates)
        ext["version"] = current_ver + 1
        return ext

    async def count_open_errors_for_extraction(
        self, owner_id: str, extraction_id: str
    ) -> tuple[int, int]:
        open_items = [
            e
            for e in self.errors
            if e["owner_id"] == owner_id
            and e["extraction_id"] == extraction_id
            and e["resolution_status"] == "OPEN"
        ]
        blocking = sum(
            1 for e in open_items if e["severity"] == "ERROR" or e.get("auto_review", False)
        )
        warns = sum(1 for e in open_items if e["severity"] == "WARNING")
        return blocking, warns

    async def list_extractions_for_doc(
        self, owner_id: str, document_id: str
    ) -> list[dict[str, Any]]:
        return [
            e
            for e in self.extractions.values()
            if e["owner_id"] == owner_id and str(e["document_id"]) == document_id
        ]

    async def append_revisions(self, entries: list[dict[str, Any]]) -> None:
        for entry in entries:
            self.revisions.append(
                {
                    **entry,
                    "revision_id": str(ObjectId()),
                    "document_id": str(entry["document_id"]),
                    "extraction_id": str(entry["extraction_id"]),
                }
            )

    async def list_revisions(self, owner_id: str, document_id: str) -> list[dict[str, Any]]:
        return [
            {k: v for k, v in r.items() if k != "owner_id"}
            for r in self.revisions
            if r["owner_id"] == owner_id and r["document_id"] == document_id
        ]

    async def save_cross_verification(self, payload: dict[str, Any]) -> dict[str, Any]:
        saved = {**payload, "verification_id": str(ObjectId()), "created_at": datetime.now(tz=UTC)}
        self.cross.append(saved)
        return saved

    async def list_cross_verifications(
        self, owner_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        return [c for c in self.cross if c["owner_id"] == owner_id]


async def test_edit_revalidates_keeps_raw_immutable_and_cross_verifies_excel() -> None:
    pdf_id = str(ObjectId())
    xls_id = str(ObjectId())
    ext_id = str(ObjectId())
    docs = {
        pdf_id: {"_id": ObjectId(pdf_id), "owner_id": "u1", "file_kind": "pdf"},
        xls_id: {"_id": ObjectId(xls_id), "owner_id": "u1", "file_kind": "xlsx"},
    }
    sheets = {
        xls_id: [
            {
                "sheet_index": 0,
                "status": "completed",
                "columns": [
                    "invoice_no",
                    "supplier",
                    "invoice_date",
                    "currency",
                    "subtotal",
                    "tax",
                    "total",
                ],
            }
        ]
    }
    raw_snapshot = {"total": "1160.00"}
    extractions = {
        ext_id: {
            "_id": ObjectId(ext_id),
            "document_id": ObjectId(pdf_id),
            "owner_id": "u1",
            "document_type": "invoice",
            "raw_extraction": dict(raw_snapshot),
            "effective_data": {
                "invoice_number": "INV-100",
                "normalized_invoice_number": "INV100",
                "supplier_name": "Acme Ltd",
                "normalized_supplier_name": "acme",
                "invoice_date": "2026-03-01",
                "currency": "USD",
                "subtotal_raw": "1000.00",
                "subtotal": Decimal128("1000.00"),
                "tax_raw": "150.00",
                "tax": Decimal128("150.00"),
                "discount_raw": None,
                "discount": None,
                "total_raw": "1160.00",
                "total": Decimal128("1160.00"),
                "line_items": [],
            },
        }
    }
    doc_repo = _MemDocRepo(docs, sheets)
    val_repo = _MemValRepo(extractions)
    service = ValidationService(doc_repo=doc_repo, val_repo=val_repo, settings=_settings())  # type: ignore[arg-type]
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
    app.include_router(validation_router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_validation_repository] = lambda: val_repo
    app.dependency_overrides[get_validation_service] = lambda: service

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        v1 = await client.post(f"/api/v1/documents/{pdf_id}/validate")
        assert v1.status_code == 200
        assert v1.json()[0]["review_status"] == "needs_review"
        assert v1.json()[0]["error_count"] == 1

        patch = await client.patch(
            f"/api/v1/documents/{pdf_id}/extractions/{ext_id}",
            json={"reason": "Fix OCR digit", "changes": {"total": "1150.00"}},
        )
        assert patch.status_code == 200
        assert patch.json()["review_status"] == "verified"
        assert patch.json()["remaining_errors"] == 0
        assert extractions[ext_id]["raw_extraction"] == raw_snapshot

        revs = await client.get(f"/api/v1/documents/{pdf_id}/revisions")
        assert revs.status_code == 200
        assert len(revs.json()["items"]) == 1
        assert revs.json()["items"][0]["old_value"] == "1160.00"
        assert revs.json()["items"][0]["new_value"] == "1150.00"

        cv = await client.post(
            "/api/v1/cross-verify",
            json={
                "mode": "PDF_TO_EXCEL",
                "source_document_id": pdf_id,
                "target_document_id": xls_id,
                "tolerance": "0.02",
            },
        )
        assert cv.status_code == 200
        assert cv.json()["status"] == "MATCHED"
        assert cv.json()["match_score"] == "1.0000"
