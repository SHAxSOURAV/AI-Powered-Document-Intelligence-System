"""Pydantic v2 strict extraction schemas and API DTOs for Task 2."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DocumentType = Literal["invoice", "credit_note", "receipt", "non_invoice"]
EXAMPLE_DOC_ID = "6767a1b2c3d4e5f60718293a"
EXAMPLE_EXT_ID = "6767a1b2c3d4e5f60718293c"


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LineItemExtraction(StrictSchema):
    description: str | None = Field(
        default=None, description="Printed item or service description, null if missing"
    )
    quantity: str | None = Field(
        default=None, description="Exact printed quantity string, never calculated"
    )
    unit_price: str | None = Field(
        default=None, description="Exact printed unit price string, never calculated"
    )
    amount: str | None = Field(
        default=None, description="Exact printed line total string, never calculated"
    )
    page_number: int | None = Field(
        default=None, description="1-based page number where this row appears"
    )


class FieldEvidence(StrictSchema):
    field_name: str = Field(description="Name of extracted header field")
    source_quote: str = Field(description="Short verbatim quote copied from source text")
    page_number: int = Field(description="1-based page number containing the quote")


class InvoiceExtractionOutput(StrictSchema):
    document_type: DocumentType = Field(
        description="Classify document first; return nulls and empty arrays if non_invoice"
    )
    uncertainty_notes: list[str] = Field(
        default_factory=list,
        description="Unreadable, conflicting, or ambiguous fields noted before values",
    )
    evidences: list[FieldEvidence] = Field(
        default_factory=list,
        description="Verbatim source quotes for each non-null header field",
    )
    invoice_number: str | None = None
    invoice_date: str | None = Field(default=None, description="Exact printed date string")
    supplier_name: str | None = None
    customer_name: str | None = None
    currency: str | None = Field(default=None, description="Printed currency code or symbol")
    subtotal: str | None = Field(
        default=None, description="Exact printed subtotal, never calculated"
    )
    tax: str | None = Field(default=None, description="Exact printed tax or VAT amount")
    discount: str | None = Field(
        default=None, description="Exact printed discount amount, null if absent"
    )
    total: str | None = Field(default=None, description="Exact printed final grand total")
    line_items: list[LineItemExtraction] = Field(default_factory=list)


class SpreadsheetColumnMapping(StrictSchema):
    invoice_number: str | None = None
    invoice_date: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    currency: str | None = None
    subtotal: str | None = None
    tax: str | None = None
    discount: str | None = None
    total: str | None = None
    description: str | None = None
    quantity: str | None = None
    unit_price: str | None = None
    amount: str | None = None


class BoundaryDecisionItem(StrictSchema):
    page_number: int
    starts_new_document: bool
    reason: str = Field(description="Short cue explaining boundary decision")


class BoundaryDecisionList(StrictSchema):
    decisions: list[BoundaryDecisionItem] = Field(default_factory=list)


class GroundingCheckDTO(BaseModel):
    field_name: str
    page_number: int
    source_quote: str
    match_status: Literal["exact", "normalized", "missing"]
    score: float


class ExtractTriggerResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    status: str = Field(..., examples=["queued"])
    job_id: str | None = Field(default=None, examples=["extract:6767a1b2c3d4e5f60718293a"])


class ExtractionItemDTO(BaseModel):
    extraction_id: str = Field(..., examples=[EXAMPLE_EXT_ID])
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    chunk_index: int = Field(..., examples=[0])
    start_page: int = Field(..., examples=[1])
    end_page: int = Field(..., examples=[1])
    document_type: str = Field(..., examples=["invoice"])
    status: str = Field(..., examples=["completed"])
    model_id: str = Field(..., examples=["claude-haiku-5-5"])
    prompt_version: str = Field(..., examples=["extract_invoice_v2"])
    escalated: bool = False
    composite_confidence: float | None = None
    needs_review: bool = False
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    effective_data: dict[str, Any] = Field(default_factory=dict)
    raw_extraction: dict[str, Any] = Field(default_factory=dict)
    evidences: list[dict[str, Any]] = Field(default_factory=list)
    grounding_results: list[dict[str, Any]] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    latency_ms: int = 0
    estimated_cost_usd: str = "0.000000"
    stop_reason: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ExtractionListResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    page: int = 1
    page_size: int = 20
    total: int = 0
    has_more: bool = False
    items: list[ExtractionItemDTO] = Field(default_factory=list)
