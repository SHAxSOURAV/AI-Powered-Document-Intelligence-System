"""Focused tests for Task 4 P0/P1 validation fixes: Decimal128, ETag lock, ambiguity."""

from datetime import UTC, datetime

from bson import Decimal128, ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.validation.cross_verifier import reconcile_extractions
from app.features.validation.router import get_validation_repository, get_validation_service
from app.features.validation.router import router as validation_router
from app.features.validation.service import ValidationService
from tests.features.validation.test_validation_api import _MemDocRepo, _MemValRepo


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


async def test_patch_nested_decimal_etag_conflict_and_auto_review_warnings() -> None:
    pdf_id = str(ObjectId())
    ext_id = str(ObjectId())
    docs = {pdf_id: {"_id": ObjectId(pdf_id), "owner_id": "u1", "file_kind": "pdf"}}
    extractions = {
        ext_id: {
            "_id": ObjectId(ext_id),
            "document_id": ObjectId(pdf_id),
            "owner_id": "u1",
            "version": 1,
            "document_type": "invoice",
            "raw_extraction": {},
            "effective_data": {
                "invoice_number": "INV-7",
                "supplier_name": "Acme",
                "invoice_date": "2026-03-01",
                "currency": "USD",
                "subtotal_raw": "100.00",
                "subtotal": Decimal128("100.00"),
                "tax_raw": "10.00",
                "tax": Decimal128("10.00"),
                "total_raw": "110.00",
                "total": Decimal128("110.00"),
                "line_items": [{"description": "A", "amount": Decimal128("100.00")}],
            },
        }
    }
    doc_repo = _MemDocRepo(docs, {})
    val_repo = _MemValRepo(extractions)
    val_repo.errors.append(
        {
            "error_id": str(ObjectId()),
            "owner_id": "u1",
            "document_id": pdf_id,
            "extraction_id": ext_id,
            "rule_code": "AMBIGUOUS_DATE_FORMAT",
            "severity": "WARNING",
            "message": "Ambiguous date",
            "auto_review": True,
            "resolution_status": "OPEN",
        }
    )
    svc = ValidationService(doc_repo=doc_repo, val_repo=val_repo, settings=_settings())  # type: ignore[arg-type]

    app = FastAPI()
    app.include_router(validation_router)
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_validation_repository] = lambda: val_repo
    app.dependency_overrides[get_validation_service] = lambda: svc

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        errs = await client.get(f"/api/v1/documents/{pdf_id}/validation-errors")
        assert errs.status_code == 200
        assert errs.json()["needs_review"] is True
        assert errs.json()["review_status"] == "needs_review"

        ok = await client.patch(
            f"/api/v1/documents/{pdf_id}/extractions/{ext_id}",
            headers={"If-Match": '"1"'},
            json={"reason": "Verify", "changes": {"total": "110.00"}},
        )
        assert ok.status_code == 200
        assert ok.headers["etag"] == '"2"'
        assert ok.json()["effective_data"]["line_items"][0]["amount"] == "100.00"
        assert docs[pdf_id]["review_status"] == "verified"

        stale = await client.patch(
            f"/api/v1/documents/{pdf_id}/extractions/{ext_id}",
            headers={"If-Match": '"1"'},
            json={"reason": "Stale edit", "changes": {"total": "99.00"}},
        )
        assert stale.status_code == 409


def test_cross_verifier_flags_ambiguous_duplicate_targets() -> None:
    src = [
        {
            "extraction_id": "s1",
            "document_type": "invoice",
            "effective_data": {
                "normalized_supplier_name": "acme",
                "normalized_invoice_number": "INV1",
                "total": "100.00",
            },
        }
    ]
    tgt = [
        {
            "extraction_id": "t1",
            "document_type": "invoice",
            "effective_data": {
                "normalized_supplier_name": "acme",
                "normalized_invoice_number": "INV1",
                "total": "100.00",
            },
        },
        {
            "extraction_id": "t2",
            "document_type": "invoice",
            "effective_data": {
                "normalized_supplier_name": "acme",
                "normalized_invoice_number": "INV1",
                "total": "100.00",
            },
        },
    ]
    _, _, counts, pairs = reconcile_extractions(src, tgt)
    assert counts["ambiguous"] == 1
    assert pairs[0].outcome == "AMBIGUOUS_MATCH"
