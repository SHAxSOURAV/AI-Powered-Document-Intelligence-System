"""Tests for cross-verify fixes: modes, line items, customer, fallback, tolerance, errors."""

from datetime import UTC, datetime
from decimal import Decimal

from bson import Decimal128, ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.validation.cross_verifier import reconcile_extractions
from app.features.validation.cross_verify_issues import build_cross_verify_validation_issues
from app.features.validation.router import get_validation_repository, get_validation_service
from app.features.validation.router import router as validation_router
from app.features.validation.service import ValidationService
from tests.features.validation.test_validation_api import _MemDocRepo, _MemValRepo


def _d(val: str) -> Decimal128:
    return Decimal128(val)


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


def test_compares_customer_name_and_line_items_with_amount_field() -> None:
    src = [
        {
            "extraction_id": "s1",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "PotakaIT",
                "customer_name": "Md Sadim Hasan sourav",
                "invoice_number": "INV-PDCHO-2024-003728",
                "invoice_date": "2024-11-20",
                "currency": "BDT",
                "total": _d("8222.00"),
                "line_items": [
                    {
                        "line_index": 0,
                        "description": "HP GK100F Wired Mechanical RGB Gaming Keyboard",
                        "quantity": _d("1.00"),
                        "unit_price": _d("1111.00"),
                        "amount": _d("1111.00"),
                    },
                    {
                        "line_index": 1,
                        "description": "GIGABYTE C500 PANORAMIC STEALTH Gaming Casing",
                        "quantity": _d("1.00"),
                        "unit_price": _d("7111.00"),
                        "amount": _d("7111.00"),
                    },
                ],
            },
        }
    ]
    tgt = [
        {
            "extraction_id": "t1",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "PotakaIT",
                "customer_name": "Different Buyer",
                "invoice_number": "INV-PDCHO-2024-003728",
                "invoice_date": "2024-11-20",
                "currency": "BDT",
                "total": _d("8222.00"),
                "line_items": [
                    {
                        "line_index": 0,
                        "description": "GIGABYTE C500 PANORAMIC STEALTH Gaming Casing",
                        "quantity": _d("1.00"),
                        "unit_price": _d("7111.00"),
                        "amount": _d("7111.00"),
                    },
                    {
                        "line_index": 1,
                        "description": "HP GK100F Wired Mechanical RGB Gaming Keyboard",
                        "quantity": _d("1.00"),
                        "unit_price": _d("1100.00"),
                        "amount": _d("1100.00"),
                    },
                ],
            },
        }
    ]
    status_val, _, counts, pairs = reconcile_extractions(
        src, tgt, tolerance=Decimal("0.01"), compare_missing_lines=True
    )
    assert status_val == "MISMATCH"
    assert counts["mismatch"] == 1
    bad_fields = {d.field for d in pairs[0].field_diffs if d.status == "MISMATCH"}
    assert "customer_name" in bad_fields
    assert "line_items.0.unit_price" in bad_fields
    assert "line_items.0.amount" in bad_fields

    issues = build_cross_verify_validation_issues(pairs, counterpart_doc_id="doc_t", side="source")
    assert any(i.rule_code == ErrorCode.CROSS_VERIFY_MISMATCH.value for _, i in issues)


def test_secondary_fallback_key_and_supplier_conflict_guard() -> None:
    # Secondary key matches on (supplier, date, total) when OCR missed invoice number.
    src_sec = [
        {
            "extraction_id": "s1",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Star Tech Ltd.",
                "invoice_number": None,
                "invoice_date": "2025-10-23",
                "currency": "BDT",
                "total": _d("1699.00"),
            },
        }
    ]
    tgt_sec = [
        {
            "extraction_id": "t1",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Star Tech",
                "invoice_number": "INV-STLEC-2025-117781",
                "invoice_date": "2025-10-23",
                "currency": "BDT",
                "total": _d("1699.00"),
            },
        }
    ]
    _, _, counts_sec, pairs_sec = reconcile_extractions(src_sec, tgt_sec)
    assert counts_sec["mismatch"] == 1
    assert pairs_sec[0].outcome == "MISMATCH"
    assert any(
        d.field == "invoice_number" and d.status == "MISSING" for d in pairs_sec[0].field_diffs
    )

    # Different suppliers sharing generic INV-001 must NOT be AMBIGUOUS_MATCH.
    src_diff = [
        {
            "extraction_id": "s2",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Alpha Corp",
                "invoice_number": "INV-001",
                "total": _d("100.00"),
            },
        }
    ]
    tgt_diff = [
        {
            "extraction_id": "t2",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Beta LLC",
                "invoice_number": "INV-001",
                "total": _d("100.00"),
            },
        },
        {
            "extraction_id": "t3",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Gamma Inc",
                "invoice_number": "INV-001",
                "total": _d("200.00"),
            },
        },
    ]
    _, _, counts_diff, pairs_diff = reconcile_extractions(src_diff, tgt_diff)
    assert counts_diff["ambiguous"] == 0
    assert counts_diff["missing_in_target"] == 1
    assert pairs_diff[0].outcome == "MISSING_IN_TARGET"
    assert pairs_diff[0].source_summary is not None
    assert pairs_diff[0].source_summary.invoice_number == "INV-001"
    assert pairs_diff[0].source_summary.supplier_name == "Alpha Corp"
    assert pairs_diff[0].source_summary.total == "100.00"


def test_inconclusive_when_no_money_fields_compared() -> None:
    eff = {"supplier_name": "Ugreen", "invoice_number": "INV-1"}
    src = [{"extraction_id": "s1", "document_type": "invoice", "effective_data": eff}]
    tgt = [{"extraction_id": "t1", "document_type": "invoice", "effective_data": eff}]
    status_val, score, counts, pairs = reconcile_extractions(src, tgt)
    assert status_val == "INCONCLUSIVE"
    assert score == Decimal("0.0000")
    assert counts["inconclusive"] == 1
    assert pairs[0].outcome == "INCONCLUSIVE"


async def test_api_rejects_mismatched_mode_and_same_document() -> None:
    pdf_id = str(ObjectId())
    img_id = str(ObjectId())
    img2_id = str(ObjectId())
    docs = {
        pdf_id: {"_id": ObjectId(pdf_id), "owner_id": "u1", "file_kind": "pdf"},
        img_id: {"_id": ObjectId(img_id), "owner_id": "u1", "file_kind": "image"},
        img2_id: {"_id": ObjectId(img2_id), "owner_id": "u1", "file_kind": "image"},
    }
    extractions = {
        str(ObjectId()): {
            "_id": ObjectId(),
            "document_id": ObjectId(img_id),
            "owner_id": "u1",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Ugreen",
                "invoice_number": "INV-1",
                "currency": "BDT",
                "total": _d("520.00"),
                "line_items": [],
            },
        },
        str(ObjectId()): {
            "_id": ObjectId(),
            "document_id": ObjectId(img2_id),
            "owner_id": "u1",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Ugreen",
                "invoice_number": "INV-1",
                "currency": "BDT",
                "total": _d("520.00"),
                "line_items": [],
            },
        },
    }
    doc_repo = _MemDocRepo(docs, {})
    val_repo = _MemValRepo(extractions)
    svc = ValidationService(doc_repo=doc_repo, val_repo=val_repo, settings=_settings())  # type: ignore[arg-type]

    app = FastAPI()
    app.include_router(validation_router)
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_validation_repository] = lambda: val_repo
    app.dependency_overrides[get_validation_service] = lambda: svc

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        same = await client.post(
            "/api/v1/cross-verify",
            json={
                "mode": "PDF_TO_PDF",
                "source_document_id": pdf_id,
                "target_document_id": pdf_id,
            },
        )
        assert same.status_code == 422

        wrong_mode = await client.post(
            "/api/v1/cross-verify",
            json={
                "mode": "PDF_TO_PDF",
                "source_document_id": img_id,
                "target_document_id": img2_id,
            },
        )
        assert wrong_mode.status_code == 400

        doc_mode = await client.post(
            "/api/v1/cross-verify",
            json={
                "mode": "DOC_TO_DOC",
                "source_document_id": img_id,
                "target_document_id": img2_id,
            },
        )
        assert doc_mode.status_code == 200
        assert doc_mode.json()["status"] == "MATCHED"
        assert doc_mode.json()["tolerance"] == "0.01"
