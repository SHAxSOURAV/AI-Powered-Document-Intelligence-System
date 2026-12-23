"""Pydantic v2 DTOs for batch job status and failed-document retry endpoints."""

from datetime import datetime

from pydantic import BaseModel, Field

EXAMPLE_JOB_ID = "6767a1b2c3d4e5f60718293a"
EXAMPLE_DOC_ID = "6767a1b2c3d4e5f60718293b"


class JobPagesSummary(BaseModel):
    total: int = Field(default=0, examples=[10])
    completed: int = Field(default=0, examples=[8])
    failed: int = Field(default=0, examples=[1])
    pending: int = Field(default=0, examples=[1])


class JobDocumentItem(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    original_filename: str = Field(..., examples=["invoice_1042.pdf"])
    file_kind: str = Field(..., examples=["pdf"])
    status: str = Field(..., examples=["completed"])
    page_count: int = Field(default=0, examples=[2])
    processed_pages: int = Field(default=0, examples=[2])
    failed_pages: int = Field(default=0, examples=[0])
    error_code: str | None = Field(default=None, examples=[None])


class JobStatusResponse(BaseModel):
    job_id: str = Field(..., examples=[EXAMPLE_JOB_ID])
    status: str = Field(..., examples=["completed"])
    total_documents: int = Field(default=0, examples=[2])
    completed_documents: int = Field(default=0, examples=[2])
    failed_documents: int = Field(default=0, examples=[0])
    pages: JobPagesSummary = Field(default_factory=JobPagesSummary)
    progress_pct: float = Field(default=0.0, examples=[100.0])
    documents: list[JobDocumentItem] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class JobReprocessSkippedItem(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    error_code: str = Field(..., examples=["REPROCESS_IN_PROGRESS"])
    message: str = Field(..., examples=["Document is currently queued or processing."])


class JobReprocessFailedResponse(BaseModel):
    job_id: str = Field(..., examples=[EXAMPLE_JOB_ID])
    status: str = Field(..., examples=["queued"])
    queued_count: int = Field(default=0, examples=[1])
    queued_document_ids: list[str] = Field(default_factory=list, examples=[[EXAMPLE_DOC_ID]])
    skipped: list[JobReprocessSkippedItem] = Field(default_factory=list)
