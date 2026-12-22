"""Pydantic v2 schemas for Task 5 hybrid search and filtering."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SearchMode = Literal["hybrid", "keyword", "semantic", "filter"]
SearchSortField = Literal["relevance", "invoice_date", "total", "created_at"]
EXAMPLE_DOC_ID = "6767a1b2c3d4e5f60718293a"


class SearchHitDTO(BaseModel):
    chunk_id: str | None = None
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    extraction_id: str | None = None
    chunk_type: str = Field(default="invoice_summary", examples=["invoice_summary"])
    page_number: int | None = Field(default=None, examples=[1])
    score: float | None = Field(default=None, examples=[0.032])
    invoice_number: str | None = Field(default=None, examples=["INV-2026-0041"])
    supplier: str | None = Field(default=None, examples=["Acme Supplies Ltd"])
    customer: str | None = Field(default=None, examples=["Sadim Hasan"])
    currency: str | None = Field(default=None, examples=["USD"])
    status: str | None = Field(default=None, examples=["verified"])
    document_type: str | None = Field(default=None, examples=["invoice"])
    invoice_date: str | None = Field(default=None, examples=["2026-03-01"])
    total: str | None = Field(default=None, examples=["1150.00"])
    snippet: str = Field(default="", examples=["Acme Supplies Ltd invoice INV-2026-0041"])
    highlights: list[str] = Field(default_factory=list)
    created_at: datetime | None = None


class PaginatedSearchResponse(BaseModel):
    items: list[SearchHitDTO] = Field(default_factory=list)
    mode_used: SearchMode = "filter"
    cached: bool = False
    index_status: Literal["ready", "not_required", "not_ready"] = "not_required"
    next_cursor: str | None = None
    returned: int = 0
