"""Pydantic v2 DTOs for Task 3 validation issues, edits, revisions, and cross-verification."""

from datetime import datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Severity = Literal["ERROR", "WARNING", "INFO"]
ReviewStatus = Literal["verified", "needs_review", "resolved", "skipped_non_invoice"]
CrossVerifyMode = Literal["PDF_TO_PDF", "PDF_TO_EXCEL", "DOC_TO_DOC", "DOC_TO_SHEET"]
CrossVerifyStatus = Literal["MATCHED", "MISMATCH", "PARTIAL", "INCONCLUSIVE"]
EXAMPLE_DOC_ID = "6767a1b2c3d4e5f60718293a"
EXAMPLE_EXT_ID = "6767a1b2c3d4e5f60718293c"
EXAMPLE_ERR_ID = "6767a1b2c3d4e5f60718293d"
EXAMPLE_EMAIL = "x1@yopmail.com"


class ValidationIssue(BaseModel):
    rule_code: str
    severity: Severity
    field: str | None = None
    expected: str | None = None
    actual: str | None = None
    delta: str | None = None
    candidate_doc_ids: list[str] = Field(default_factory=list)
    message: str
    auto_review: bool = True


class ValidationReport(BaseModel):
    document_id: str
    extraction_id: str
    review_status: ReviewStatus
    needs_review: bool
    error_count: int
    warning_count: int
    issues: list[ValidationIssue] = Field(default_factory=list)


class ValidationErrorDTO(BaseModel):
    error_id: str = Field(..., examples=[EXAMPLE_ERR_ID])
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    extraction_id: str | None = Field(default=None, examples=[EXAMPLE_EXT_ID])
    rule_code: str = Field(..., examples=["TOTAL_MISMATCH"])
    severity: Severity = "ERROR"
    field: str | None = None
    expected: str | None = None
    actual: str | None = None
    delta: str | None = None
    candidate_doc_ids: list[str] = Field(default_factory=list)
    message: str
    auto_review: bool = True
    resolution_status: Literal["OPEN", "RESOLVED", "DISMISSED"] = "OPEN"
    resolved_by: str | None = None
    resolution_reason: str | None = None
    created_at: datetime | None = None
    resolved_at: datetime | None = None


class ValidationErrorListResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    review_status: str = "verified"
    needs_review: bool = False
    open_errors: int = 0
    open_warnings: int = 0
    items: list[ValidationErrorDTO] = Field(default_factory=list)


class ExtractionEditRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(
        ...,
        min_length=1,
        max_length=300,
        examples=["Corrected OCR digit misread on total"],
    )
    changes: dict[str, Any] = Field(
        ...,
        examples=[{"total": "1150.00", "tax": "150.00"}],
    )
    version: int | None = Field(default=None, ge=1, examples=[1])


class ExtractionEditResponse(BaseModel):
    extraction_id: str = Field(..., examples=[EXAMPLE_EXT_ID])
    version: int = 1
    revisions_created: int
    review_status: ReviewStatus
    needs_review: bool
    remaining_errors: int
    remaining_warnings: int
    effective_data: dict[str, Any] = Field(default_factory=dict)


class ResolveErrorRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    action: Literal["RESOLVED", "DISMISSED"] = Field(..., examples=["DISMISSED"])
    reason: str = Field(
        ...,
        min_length=1,
        max_length=300,
        examples=["Verified reissue with supplier"],
    )


class RevisionDTO(BaseModel):
    revision_id: str
    extraction_id: str
    document_id: str
    field_path: str
    old_value: Any = None
    new_value: Any = None
    edited_by: str = Field(..., examples=[EXAMPLE_EMAIL])
    reason: str
    created_at: datetime | None = None


class RevisionListResponse(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    items: list[RevisionDTO] = Field(default_factory=list)


class CrossVerifyRequest(BaseModel):
    mode: CrossVerifyMode = Field(..., examples=["PDF_TO_EXCEL"])
    source_document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    target_document_id: str = Field(..., examples=["6767a1b2c3d4e5f60718294f"])
    tolerance: str = Field(default="0.01", examples=["0.01"])

    @model_validator(mode="after")
    def check_distinct_documents(self) -> Self:
        if self.source_document_id == self.target_document_id:
            raise ValueError("Source and target documents must be different.")
        return self


class CrossVerifyCandidateDTO(BaseModel):
    document_id: str = Field(..., examples=[EXAMPLE_DOC_ID])
    original_filename: str = Field(..., examples=["invoice_1042.pdf"])
    file_kind: str = Field(..., examples=["pdf"])
    status: str = Field(..., examples=["completed"])
    review_status: str | None = None
    extraction_count: int = 0
    invoice_count: int = 0
    document_group: Literal["document", "sheet"] = "document"
    ready: bool = False


class CrossVerifyCandidatesResponse(BaseModel):
    items: list[CrossVerifyCandidateDTO] = Field(default_factory=list)


class FieldDiffDTO(BaseModel):
    field: str
    source_value: str | None = None
    target_value: str | None = None
    delta: str | None = None
    status: Literal["MATCH", "ROUNDING_WARNING", "MISMATCH", "MISSING"]


class CrossVerifySideSummary(BaseModel):
    invoice_number: str | None = None
    supplier_name: str | None = None
    invoice_date: str | None = None
    currency: str | None = None
    total: str | None = None


class CrossVerifyPairDTO(BaseModel):
    pair_key: str
    outcome: Literal[
        "MATCHED",
        "MISMATCH",
        "INCONCLUSIVE",
        "MISSING_IN_TARGET",
        "MISSING_IN_SOURCE",
        "AMBIGUOUS_MATCH",
    ]
    source_extraction_id: str | None = None
    target_extraction_id: str | None = None
    source_summary: CrossVerifySideSummary | None = None
    target_summary: CrossVerifySideSummary | None = None
    match_score: str = "0.0000"
    field_diffs: list[FieldDiffDTO] = Field(default_factory=list)


class CrossVerifyResultDTO(BaseModel):
    verification_id: str
    mode: CrossVerifyMode
    source_document_id: str
    target_document_id: str
    status: CrossVerifyStatus
    tolerance: str
    match_score: str
    summary: dict[str, int] = Field(default_factory=dict)
    pairs: list[CrossVerifyPairDTO] = Field(default_factory=list)
    created_at: datetime | None = None


class CrossVerifyListResponse(BaseModel):
    items: list[CrossVerifyResultDTO] = Field(default_factory=list)
