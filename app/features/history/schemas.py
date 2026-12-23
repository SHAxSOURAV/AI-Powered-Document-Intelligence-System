"""Pydantic v2 DTOs for the unified History endpoint."""

from datetime import datetime

from pydantic import BaseModel, Field


class HistoryVerificationItem(BaseModel):
    verification_id: str
    mode: str
    source_document_id: str
    target_document_id: str
    source_filename: str
    target_filename: str
    status: str
    tolerance: str
    match_score: str
    summary: dict[str, int] = Field(default_factory=dict)
    created_at: datetime | None = None


class HistoryRevisionItem(BaseModel):
    revision_id: str
    document_id: str
    document_filename: str
    field_path: str
    old_value: str | None = None
    new_value: str | None = None
    edited_by: str
    reason: str
    created_at: datetime | None = None


class HistoryJobItem(BaseModel):
    job_id: str
    status: str
    total_documents: int
    completed_documents: int
    failed_documents: int
    filenames: list[str] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class HistoryResponse(BaseModel):
    verifications: list[HistoryVerificationItem] = Field(default_factory=list)
    revisions: list[HistoryRevisionItem] = Field(default_factory=list)
    jobs: list[HistoryJobItem] = Field(default_factory=list)
