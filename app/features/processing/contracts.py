"""Canonical Intermediate Representation (CIR) contracts for Task 1."""

from typing import Any, Literal

from pydantic import BaseModel, Field

SourceType = Literal["pdf_page", "image", "tiff_frame"]
RoutingDecision = Literal["digital_pdf", "hybrid", "ocr_tier1", "ocr_tier2_vision", "failed"]
ItemStatus = Literal["pending", "completed", "failed", "skipped_empty"]
DocumentStatus = Literal["queued", "processing", "completed", "partial_failure", "failed"]
FileKind = Literal["pdf", "image", "xlsx", "xls", "csv"]


class TextBlock(BaseModel):
    text: str
    bbox: list[float] = Field(default_factory=list)
    confidence: float | None = None


class QualityMetrics(BaseModel):
    blur_score: float = 0.0
    contrast_std: float = 0.0
    contrast_mean: float = 0.0
    skew_angle: float = 0.0
    width: int = 0
    height: int = 0
    preprocessing_applied: list[str] = Field(default_factory=list)
    is_low_quality: bool = False


class PageCIR(BaseModel):
    document_id: str
    page_number: int
    source_type: SourceType
    routing_decision: RoutingDecision
    status: ItemStatus
    text: str = ""
    tables: list[list[list[str]]] = Field(default_factory=list)
    blocks: list[TextBlock] = Field(default_factory=list)
    ocr_confidence: float | None = None
    quality_metrics: QualityMetrics | None = None
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    processing_ms: int = 0


class SheetCIR(BaseModel):
    document_id: str
    sheet_index: int
    sheet_name: str
    status: ItemStatus
    is_hidden: bool = False
    detected_header_row: int | None = None
    columns: list[str] = Field(default_factory=list)
    row_count: int = 0
    encoding: str | None = None
    delimiter: str | None = None
    warnings: list[dict[str, Any]] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    processing_ms: int = 0


class SpreadsheetRowCIR(BaseModel):
    document_id: str
    sheet_index: int
    row_number: int
    data: dict[str, str | None]
