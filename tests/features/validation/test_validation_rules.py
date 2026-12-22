from datetime import UTC, datetime
from decimal import Decimal

from bson import Decimal128

from app.core.error_codes import ErrorCode
from app.features.validation.cross_verifier import reconcile_extractions
from app.features.validation.duplicate_detector import (
    compute_fuzzy_duplicate_score,
    evaluate_duplicates,
)
from app.features.validation.engine import run_validation_engine
from app.features.validation.math_rules import check_financial_math


def _d(val: str) -> Decimal128:
    return Decimal128(val)


def test_math_rules_discount_rounding_and_credit_note() -> None:
    # Exact match with discount
    eff_ok = {
        "subtotal": _d("1000.00"),
        "tax": _d("150.00"),
        "discount": _d("50.00"),
        "total": _d("1100.00"),
        "line_items": [
            {"quantity": _d("10"), "unit_price": _d("100.00"), "amount": _d("1000.00")}
        ],
    }
    assert check_financial_math(eff_ok, document_type="invoice") == []

    # 0.01 rounding drift -> WARNING, no manual review
    eff_round = {**eff_ok, "total": _d("1100.01")}
    round_issues = check_financial_math(
        eff_round, document_type="invoice", tolerance=Decimal("0.02")
    )
    assert len(round_issues) == 1
    assert round_issues[0].rule_code == ErrorCode.ROUNDING_VARIANCE.value
    assert round_issues[0].severity == "WARNING"
    assert round_issues[0].auto_review is False

    # 10.00 total mismatch -> ERROR + auto_review
    eff_bad = {
        "subtotal": _d("1000.00"),
        "tax": _d("150.00"),
        "discount": None,
        "total": _d("1160.00"),
        "line_items": [
            {"quantity": _d("2"), "unit_price": _d("500.00"), "amount": _d("990.00")}
        ],
    }
    bad_issues = check_financial_math(eff_bad, document_type="invoice", tolerance=Decimal("0.02"))
    codes = {i.rule_code for i in bad_issues}
    assert ErrorCode.LINE_ITEM_MATH_MISMATCH.value in codes
    assert ErrorCode.SUBTOTAL_MISMATCH.value in codes
    assert ErrorCode.TOTAL_MISMATCH.value in codes

    # Tax > subtotal (>100%)
    eff_tax = {
        "subtotal": _d("100.00"),
        "tax": _d("150.00"),
        "total": _d("250.00"),
        "line_items": [],
    }
    tax_issues = check_financial_math(eff_tax, document_type="invoice")
    assert any(
        i.rule_code == ErrorCode.INVALID_NUMERIC_VALUE.value and i.field == "tax"
        for i in tax_issues
    )


def test_engine_non_invoice_credit_note_and_missing_fields() -> None:
    non_inv = run_validation_engine(
        document_id="d1",
        extraction={"_id": "e1", "document_type": "non_invoice", "effective_data": {}},
    )
    assert non_inv.review_status == "skipped_non_invoice"
    assert non_inv.needs_review is False
    assert non_inv.issues == []

    # Credit note allows negative amounts
    cn = run_validation_engine(
        document_id="d2",
        extraction={
            "_id": "e2",
            "document_type": "credit_note",
            "composite_confidence": 0.99,
            "effective_data": {
                "invoice_number": "CN-10",
                "supplier_name": "Acme Ltd",
                "normalized_supplier_name": "acme",
                "normalized_invoice_number": "CN10",
                "invoice_date": "2026-03-01",
                "currency": "USD",
                "subtotal": _d("-100.00"),
                "tax": _d("-15.00"),
                "total": _d("-115.00"),
                "line_items": [],
            },
        },
    )
    assert cn.review_status == "verified"
    assert cn.needs_review is False

    # Missing recommended date/currency = WARNING only (no forced manual review)
    minimal = run_validation_engine(
        document_id="d3",
        extraction={
            "_id": "e3",
            "document_type": "invoice",
            "composite_confidence": 0.98,
            "effective_data": {
                "invoice_number": "INV-55",
                "supplier_name": "Delta Corp",
                "normalized_supplier_name": "delta",
                "normalized_invoice_number": "INV55",
                "invoice_date": None,
                "currency": None,
                "total": _d("200.00"),
                "line_items": [],
            },
        },
    )
    assert minimal.error_count == 0
    assert minimal.warning_count == 2
    assert minimal.review_status == "verified"
    assert minimal.needs_review is False


def test_duplicate_detection_three_layers_and_rapidfuzz() -> None:
    cur = {
        "invoice_number": "INV-01043",
        "normalized_invoice_number": "INV01043",
        "supplier_name": "Acme, L.L.C.",
        "normalized_supplier_name": "acme",
        "invoice_date": "2026-03-10",
        "currency": "USD",
        "total": _d("500.00"),
    }
    near_eff: dict[str, object] = {
        "invoice_number": "1043",
        "normalized_invoice_number": "1043",
        "supplier_name": "Acme Inc.",
        "normalized_supplier_name": "acme",
        "invoice_date": "2026-03-12",
        "currency": "USD",
        "total": _d("500.00"),
    }
    near_cand: dict[str, object] = {
        "_id": "ext2",
        "document_id": "doc2",
        "document_type": "invoice",
        "effective_data": near_eff,
    }
    score = compute_fuzzy_duplicate_score(cur, near_eff)
    assert score >= 0.90

    # Subset supplier name must NOT score 1.0 under token_sort_ratio
    subset_score = compute_fuzzy_duplicate_score(
        cur, {**near_eff, "normalized_supplier_name": "acme global holdings"}
    )
    assert subset_score < score

    issues = evaluate_duplicates(
        document_id="doc1",
        extraction_id="ext1",
        document_type="invoice",
        effective_data=cur,
        sha256_duplicate_doc_id="doc0",
        candidates=[near_cand],
    )
    codes = {i.rule_code for i in issues}
    assert ErrorCode.DUPLICATE_FILE_HASH.value in codes
    assert ErrorCode.DUPLICATE_INVOICE_SUSPECTED.value in codes

    # Same supplier + invoice number with different amount -> DUPLICATE_CONFLICT
    conflict_cand = {
        "_id": "ext3",
        "document_id": "doc3",
        "document_type": "invoice",
        "effective_data": {**cur, "total": _d("650.00")},
    }
    c_issues = evaluate_duplicates(
        document_id="doc1",
        extraction_id="ext1",
        document_type="invoice",
        effective_data=cur,
        sha256_duplicate_doc_id=None,
        candidates=[conflict_cand],
    )
    assert any(i.rule_code == ErrorCode.DUPLICATE_CONFLICT.value for i in c_issues)


def test_outer_join_cross_verifier_detects_all_four_outcomes() -> None:
    src = [
        {
            "extraction_id": "s1",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Acme Ltd",
                "invoice_number": "INV-1",
                "invoice_date": "2026-03-01",
                "currency": "USD",
                "total": _d("100.00"),
            },
        },
        {
            "extraction_id": "s2",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Beta Corp",
                "invoice_number": "INV-2",
                "currency": "USD",
                "total": _d("250.00"),
            },
        },
        {
            "extraction_id": "s3",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Gamma Inc",
                "invoice_number": "INV-3",
                "currency": "USD",
                "total": _d("90.00"),
            },
        },
    ]
    tgt = [
        {
            "extraction_id": "t1",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Acme Limited",
                "invoice_number": "INV1",
                "invoice_date": "2026-03-01",
                "currency": "USD",
                "total": _d("100.01"),
            },
        },
        {
            "extraction_id": "t2",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Beta Corp",
                "invoice_number": "INV-2",
                "currency": "USD",
                "total": _d("260.00"),
            },
        },
        {
            "extraction_id": "t4",
            "document_type": "invoice",
            "effective_data": {
                "supplier_name": "Delta LLC",
                "invoice_number": "INV-4",
                "currency": "USD",
                "total": _d("40.00"),
            },
        },
    ]
    status, score, counts, pairs = reconcile_extractions(src, tgt, tolerance=Decimal("0.02"))
    assert status == "PARTIAL"
    assert counts["matched"] == 1
    assert counts["mismatch"] == 1
    assert counts["missing_in_target"] == 1
    assert counts["missing_in_source"] == 1
    assert score > Decimal("0")
    assert len(pairs) == 4
    assert datetime.now(tz=UTC) is not None


def test_supplier_customer_conflict_and_no_double_date_warning() -> None:
    report = run_validation_engine(
        document_id="d_img",
        extraction={
            "_id": "e_img",
            "document_type": "invoice",
            "composite_confidence": 0.99,
            "effective_data": {
                "invoice_number": "INV-PDCHO-2024-003728",
                "normalized_invoice_number": "INVPDCHO2024003728",
                "supplier_name": "PotakalT",
                "normalized_supplier_name": "potakalt",
                "customer_name": "POTAKA IT",
                "invoice_date_raw": "not-a-date",
                "invoice_date": None,
                "currency": "BDT",
                "total": _d("8222.00"),
                "line_items": [],
            },
        },
    )
    codes = [(i.rule_code, i.field) for i in report.issues]
    assert (ErrorCode.SUPPLIER_CUSTOMER_CONFLICT.value, "customer_name") in codes
    assert (ErrorCode.INVALID_DATE_FORMAT.value, "invoice_date") in codes
    assert (ErrorCode.MISSING_REQUIRED_FIELD.value, "invoice_date") not in codes
    assert report.needs_review is True
