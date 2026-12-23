"""Pydantic v2 DTOs for document upload, status, paginated pages, and reprocessing."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

EXAMPLE_DOC_ID = "6767a1b2c3d4e5f60718293a"
EXAMPLE_JOB_ID = "6767a1b2c3d4e5f60718293b"
ReprocessScope = Literal["failed_pages_only", "extraction_only", "full"]


class AcceptedDocumentDTO(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    original_filename: str = Field(..., examples=["invoice_1042.pdf"])
    file_kind: str = Field(..., examples=["pdf"])
    status: str = Field(..., examples=["queued"])
    duplicate_of_document_id: str | None = Field(default=None, examples=[None])
    warnings: list[str] = Field(default_factory=list, examples=[[]])
    status_url: str | None = Field(
        default=None, examples=[f"/api/v1/documents/{EXAMPLE_DOC_ID}/status"]
    )


class RejectedDocumentDTO(BaseModel):
    original_filename: str = Field(..., examples=["fake.pdf"])
    error_code: str = Field(..., examples=["UNSUPPORTED_OR_SPOOFED_TYPE"])
    message: str = Field(..., examples=["Detected content does not match allowed document types."])


class UploadBatchResponse(BaseModel):
    job_id: str = Field(..., examples=[EXAMPLE_JOB_ID])
    status: str = Field(..., examples=["queued"])
    accepted_count: int = Field(..., examples=[1])
    rejected_count: int = Field(..., examples=[0])
    documents: list[AcceptedDocumentDTO] = Field(default_factory=list)
    rejected: list[RejectedDocumentDTO] = Field(default_factory=list)


class DocumentStatusResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    job_id: str = Field(..., examples=[EXAMPLE_JOB_ID])
    original_filename: str = Field(..., examples=["invoice_1042.pdf"])
    file_kind: str = Field(..., examples=["pdf"])
    file_size_bytes: int = Field(..., examples=[204800])
    sha256_hash: str = Field(..., examples=["e3b0c44298fc1c149afbf4c8996fb924..."])
    status: str = Field(..., examples=["completed"])
    total_pages: int = Field(default=0, examples=[2])
    processed_pages: int = Field(default=0, examples=[2])
    failed_pages: int = Field(default=0, examples=[0])
    total_sheets: int = Field(default=0, examples=[0])
    duplicate_of_document_id: str | None = None
    current_stage: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    live_progress: dict[str, Any] = Field(default_factory=dict)
    processing_history: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ReprocessRequest(BaseModel):
    scope: ReprocessScope = Field(default="failed_pages_only", examples=["failed_pages_only"])
    page_numbers: list[int] | None = Field(default=None, examples=[[14, 15]])
    enable_ocr: bool = Field(default=True, examples=[True])


class ReprocessResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    status: str = Field(..., examples=["queued"])
    scope: ReprocessScope = Field(default="failed_pages_only", examples=["failed_pages_only"])
    queued_pages: list[int] | None = Field(default=None, examples=[[14, 15]])
    job_id: str | None = Field(default=None, examples=[EXAMPLE_JOB_ID])
    attempt_no: int | None = Field(default=None, examples=[1])


class DownloadUrlResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    url: str = Field(..., examples=["https://r2.example/presigned-url"])
    expires_in: int = Field(..., examples=[600])


class DocumentListItemDTO(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    job_id: str = Field(..., examples=[EXAMPLE_JOB_ID])
    original_filename: str = Field(..., examples=["invoice_1042.pdf"])
    file_kind: str = Field(..., examples=["pdf"])
    file_size_bytes: int = Field(..., examples=[66392])
    status: str = Field(..., examples=["completed"])
    total_pages: int = 0
    processed_pages: int = 0
    failed_pages: int = 0
    total_sheets: int = 0
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    review_status: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentSummaryDTO(BaseModel):
    total: int = 0
    done: int = 0
    active: int = 0
    issues: int = 0


class DocumentListParams(BaseModel):
    page: int = Field(default=1, ge=1, examples=[1])
    page_size: int = Field(default=10, ge=1, le=100, examples=[10])


class DocumentListResponse(BaseModel):
    items: list[DocumentListItemDTO]
    total: int
    page: int = 1
    page_size: int = 10
    total_pages: int = 1
    has_more: bool = False
    has_prev: bool = False
    summary: DocumentSummaryDTO = Field(default_factory=DocumentSummaryDTO)


class DocumentPagesResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    page: int = 1
    page_size: int = 20
    total_pages_stored: int = 0
    has_more: bool = False
    pages: list[dict[str, Any]] = Field(default_factory=list)
    sheets: list[dict[str, Any]] = Field(default_factory=list)


class SheetRowsResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    sheet_index: int = Field(..., examples=[0])
    sheet_name: str = Field(..., examples=["Invoices"])
    columns: list[str] = Field(default_factory=list)
    page: int = 1
    page_size: int = 50
    total_rows: int = 0
    has_more: bool = False
    rows: list[dict[str, Any]] = Field(default_factory=list)


class DocumentDeleteResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    deleted: bool = Field(default=True, examples=[True])
