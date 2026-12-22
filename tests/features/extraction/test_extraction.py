from decimal import Decimal
from typing import Any

from bson import Decimal128, ObjectId

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.extraction.anthropic_provider import estimate_cost_usd
from app.features.extraction.boundary_detector import split_pages_deterministic
from app.features.extraction.grounding import verify_evidences
from app.features.extraction.normalizer import (
    normalize_currency,
    normalize_date,
    normalize_extraction,
    parse_decimal_money,
)
from app.features.extraction.protocol import ExtractionCallResult, TokenUsage
from app.features.extraction.repository import ExtractionRepository
from app.features.extraction.schemas import (
    BoundaryDecisionList,
    FieldEvidence,
    InvoiceExtractionOutput,
    LineItemExtraction,
    SpreadsheetColumnMapping,
)
from app.features.extraction.service import ExtractionService
from app.features.extraction.spreadsheet_mapper import (
    resolve_column_mapping,
    row_to_effective_data,
)


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "mongodb_uri": "mongodb://localhost:27017",
        "db_name": "AI_Task_Test",
        "jwt_secret": "unit-test-access-secret-key-0123456789abcdef",
        "jwt_refresh_secret": "unit-test-refresh-secret-key-fedcba9876543210",
        "anthropic_api_key": "test-key",
        "anthropic_model": "claude-haiku-5-5",
        "anthropic_escalation_model": "claude-sonnet-5-6",
    }
    base.update(overrides)
    return Settings(**base)


def test_normalizer_decimal_dates_currency_no_float() -> None:
    assert parse_decimal_money("1,250.50") == Decimal("1250.50")
    assert parse_decimal_money("1.250,50") == Decimal("1250.50")
    assert parse_decimal_money("(45.20)") == Decimal("-45.20")
    assert normalize_currency("$") == "USD"
    assert normalize_currency("৳") == "BDT"
    assert normalize_currency("Taka") == "BDT"
    assert normalize_currency("EUR") == "EUR"
    assert normalize_date("2026-03-04") == ("2026-03-04", False)
    assert normalize_date("20-Nov-2024 04:53:33 PM") == ("2024-11-20", False)
    assert normalize_date("18/03/2026") == ("2026-03-18", False)
    assert normalize_date("03/04/2026") == ("2026-04-03", True)

    out = InvoiceExtractionOutput(
        document_type="invoice",
        invoice_number="INV-2026-01",
        invoice_date="03/04/2026",
        supplier_name="Acme Ltd.",
        currency="$",
        subtotal="1,000.00",
        tax="150.00",
        total="1,150.00",
        line_items=[
            LineItemExtraction(
                description="Widget", quantity="10", unit_price="100.00", amount="1,000.00"
            )
        ],
    )
    eff, warnings = normalize_extraction(out)
    assert isinstance(eff["total"], Decimal128)
    assert str(eff["total"].to_decimal()) == "1150.00"
    assert eff["currency"] == "USD"
    assert eff["business_key"] == "acme|INV202601|2026-04-03"
    assert any(w["code"] == ErrorCode.AMBIGUOUS_DATE_FORMAT.value for w in warnings)


def test_boundary_detector_splits_multi_invoice_bundle() -> None:
    pages = [
        {"page_number": 1, "text": "TAX INVOICE\nInvoice No: INV-101\nPage 1 of 2\nAcme"},
        {"page_number": 2, "text": "Invoice No: INV-101\nContinued Page 2 of 2\nTotal 500"},
        {"page_number": 3, "text": "TAX INVOICE\nInvoice No: INV-202\nPage 1 of 1\nBeta"},
    ]
    units, _ = split_pages_deterministic(pages)
    assert len(units) == 2
    assert (units[0].start_page, units[0].end_page) == (1, 2)
    assert (units[1].start_page, units[1].end_page) == (3, 3)


def test_grounding_detects_missing_quote_and_computes_composite() -> None:
    out = InvoiceExtractionOutput(
        document_type="invoice",
        evidences=[
            FieldEvidence(field_name="invoice_number", source_quote="INV-101", page_number=1),
            FieldEvidence(field_name="total", source_quote="999.99", page_number=1),
        ],
        invoice_number="INV-101",
        total="999.99",
    )
    results, composite, escalate, warnings = verify_evidences(
        out, {1: "Invoice INV-101 Total 500.00 USD"}, {1: 1.0}
    )
    assert escalate is True
    assert results[0]["match_status"] == "exact"
    assert results[1]["match_status"] == "missing"
    assert composite < 0.8
    assert any(w["code"] == ErrorCode.GROUNDING_MISMATCH.value for w in warnings)


class _FakeExtractor:
    def __init__(self, responses: list[ExtractionCallResult]) -> None:
        self._responses = list(responses)
        self.calls: list[str] = []
        self.map_calls = 0

    async def extract_invoice(
        self,
        *,
        pages: list[tuple[int, str]],
        model_id: str,
        image_payloads: list[tuple[int, bytes]] | None = None,
        running_header: str = "",
    ) -> ExtractionCallResult:
        self.calls.append(model_id)
        return self._responses.pop(0)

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
        self.map_calls += 1
        return SpreadsheetColumnMapping(
            invoice_number="DocRef", supplier_name="Payee", total="GrandAmt"
        )


class _MemDocRepo:
    def __init__(self, doc: dict[str, Any], pages: list[dict[str, Any]]) -> None:
        self._doc = doc
        self._pages = pages

    async def find_document(self, document_id: str, owner_id: str | None = None) -> Any:
        return self._doc

    async def list_pages_paginated(self, document_id: str, **kwargs: Any) -> Any:
        return self._pages, len(self._pages)

    async def list_sheets(self, document_id: str) -> list[dict[str, Any]]:
        return []

    async def list_sheet_rows_paginated(self, document_id: str, sheet_index: int, **kw: Any) -> Any:
        return [], 0


class _MemExtRepo(ExtractionRepository):
    def __init__(self) -> None:
        self.saved: list[dict[str, Any]] = []

    async def upsert_many(
        self, payloads: list[dict[str, Any]], *, chunk_size: int = 200
    ) -> None:
        self.saved.extend(payloads)


def _doc_repo(doc_id: str, text: str) -> _MemDocRepo:
    return _MemDocRepo(
        {"_id": ObjectId(doc_id), "owner_id": "u1", "file_kind": "pdf",
         "original_filename": "inv.pdf", "storage_key": "k"},
        [{"page_number": 1, "status": "completed", "text": text, "ocr_confidence": 0.99}],
    )


async def test_service_escalates_on_ungrounded_and_handles_refusal() -> None:
    haiku_bad = ExtractionCallResult(
        parsed=InvoiceExtractionOutput(
            document_type="invoice",
            evidences=[
                FieldEvidence(field_name="invoice_number", source_quote="INV-1", page_number=1),
                FieldEvidence(field_name="total", source_quote="999.00", page_number=1),
            ],
            invoice_number="INV-1",
            total="999.00",
        ),
        raw_text="{}",
        model_id="claude-haiku-5-5",
        stop_reason="end_turn",
        latency_ms=100,
        usage=TokenUsage(input_tokens=1000, output_tokens=200),
    )
    sonnet_good = ExtractionCallResult(
        parsed=InvoiceExtractionOutput(
            document_type="invoice",
            evidences=[
                FieldEvidence(field_name="invoice_number", source_quote="INV-1", page_number=1),
                FieldEvidence(field_name="total", source_quote="500.00", page_number=1),
            ],
            invoice_number="INV-1",
            total="500.00",
        ),
        raw_text="{}",
        model_id="claude-sonnet-5-6",
        stop_reason="end_turn",
        latency_ms=250,
        usage=TokenUsage(input_tokens=1000, output_tokens=200),
    )
    doc_id = str(ObjectId())
    extractor = _FakeExtractor([haiku_bad, sonnet_good])
    ext_repo = _MemExtRepo()
    service = ExtractionService(
        doc_repo=_doc_repo(doc_id, "Invoice INV-1 Total 500.00 USD"),  # type: ignore[arg-type]
        ext_repo=ext_repo,
        extractor=extractor,
        settings=_settings(),
    )
    out = await service.extract_document(doc_id)
    assert out == "extracted:1"
    assert extractor.calls == ["claude-haiku-5-5", "claude-sonnet-5-6"]
    assert ext_repo.saved[0]["escalated"] is True
    assert str(ext_repo.saved[0]["effective_data"]["total"].to_decimal()) == "500.00"

    refusal = ExtractionCallResult(
        parsed=None, raw_text="", model_id="claude-haiku-5-5", stop_reason="refusal",
        latency_ms=50, error_code=ErrorCode.LLM_REFUSAL.value, error_message="Policy refusal",
    )
    ext_repo2 = _MemExtRepo()
    extractor2 = _FakeExtractor([refusal])
    service2 = ExtractionService(
        doc_repo=_doc_repo(doc_id, "test"),  # type: ignore[arg-type]
        ext_repo=ext_repo2, extractor=extractor2, settings=_settings(),
    )
    await service2.extract_document(doc_id)
    assert len(extractor2.calls) == 1
    assert ext_repo2.saved[0]["error_code"] == ErrorCode.LLM_REFUSAL.value


async def test_spreadsheet_synonym_and_llm_fallback() -> None:
    extractor = _FakeExtractor([])
    det_map, used_llm = await resolve_column_mapping(
        columns=["invoice_no", "supplier", "total"],
        sample_rows=[],
        extractor=extractor,
        model_id="claude-haiku-5-5",
    )
    assert used_llm is False
    assert extractor.map_calls == 0
    assert det_map.invoice_number == "invoice_no"

    llm_map, used_llm2 = await resolve_column_mapping(
        columns=["DocRef", "Payee", "GrandAmt"],
        sample_rows=[{"DocRef": "INV-9", "Payee": "Nova", "GrandAmt": "80.00"}],
        extractor=extractor,
        model_id="claude-haiku-5-5",
    )
    assert used_llm2 is True
    assert extractor.map_calls == 1
    _, eff = row_to_effective_data(
        {"DocRef": "INV-9", "Payee": "Nova", "GrandAmt": "80.00"}, llm_map
    )
    assert eff["business_key"] is not None
    assert str(eff["total"].to_decimal()) == "80.00"


def test_cost_estimation_decimal() -> None:
    cost = estimate_cost_usd(
        "claude-haiku-5-5",
        TokenUsage(input_tokens=1000, output_tokens=500, cache_read_tokens=2000),
    )
    assert cost == Decimal("0.000370")
