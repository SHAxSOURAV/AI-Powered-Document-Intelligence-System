"""REST endpoints for validation, manual edits with revisions, and cross-verification."""

from typing import Annotated

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from redis.asyncio import Redis

from app.core.config import Settings, get_settings
from app.core.database import MongoDatabaseType, get_database
from app.core.error_codes import ErrorCode
from app.core.queue import get_arq_pool
from app.core.redis import get_optional_redis
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.repository import DocumentRepository
from app.features.validation.cross_verify_repo import list_cross_verify_candidates
from app.features.validation.repository import ValidationRepository
from app.features.validation.schemas import (
    CrossVerifyCandidatesResponse,
    CrossVerifyListResponse,
    CrossVerifyRequest,
    CrossVerifyResultDTO,
    ExtractionEditRequest,
    ExtractionEditResponse,
    ResolveErrorRequest,
    RevisionDTO,
    RevisionListResponse,
    ValidationErrorDTO,
    ValidationErrorListResponse,
    ValidationReport,
)
from app.features.validation.service import ValidationService, ValidationServiceError

router = APIRouter(prefix="/api/v1", tags=["validation"])


def get_validation_repository(
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> ValidationRepository:
    return ValidationRepository(database)


def get_validation_service(
    database: Annotated[MongoDatabaseType, Depends(get_database)],
    val_repo: Annotated[ValidationRepository, Depends(get_validation_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    arq_pool: Annotated[ArqRedis | None, Depends(get_arq_pool)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
) -> ValidationService:
    return ValidationService(
        doc_repo=DocumentRepository(database),
        val_repo=val_repo,
        settings=settings,
        arq_pool=arq_pool,
        redis=redis,
        database=database,
    )


def _to_http(exc: ValidationServiceError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"error_code": exc.error_code.value, "message": exc.message},
    )


def _parse_if_match(raw: str | None) -> int | None:
    if not raw:
        return None
    cleaned = raw.strip().removeprefix("W/").strip('"')
    if not cleaned:
        return None
    if not cleaned.isdigit() or int(cleaned) < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": ErrorCode.BAD_REQUEST.value,
                "message": "If-Match header must be a positive integer version or quoted ETag.",
            },
        )
    return int(cleaned)


@router.post("/documents/{document_id}/validate", response_model=list[ValidationReport])
async def validate_document(
    document_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[ValidationService, Depends(get_validation_service)],
) -> list[ValidationReport]:
    try:
        return await service.validate_document(owner_id=current_user.id, document_id=document_id)
    except ValidationServiceError as exc:
        raise _to_http(exc) from exc


@router.get(
    "/documents/{document_id}/validation-errors",
    response_model=ValidationErrorListResponse,
)
async def list_validation_errors(
    document_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    val_repo: Annotated[ValidationRepository, Depends(get_validation_repository)],
) -> ValidationErrorListResponse:
    rows = await val_repo.list_errors(current_user.id, document_id)
    items = [ValidationErrorDTO(**row) for row in rows]
    open_errors = sum(1 for i in items if i.resolution_status == "OPEN" and i.severity == "ERROR")
    open_warnings = sum(
        1 for i in items if i.resolution_status == "OPEN" and i.severity == "WARNING"
    )
    needs_review = any(
        i.resolution_status == "OPEN" and (i.severity == "ERROR" or i.auto_review) for i in items
    )
    if needs_review:
        review_status = "needs_review"
    else:
        extractions = await val_repo.list_extractions_for_doc(current_user.id, document_id)
        statuses = [str(e.get("review_status") or "") for e in extractions]
        if statuses and all(s == "skipped_non_invoice" for s in statuses):
            review_status = "skipped_non_invoice"
        elif any(i.resolution_status in ("RESOLVED", "DISMISSED") for i in items):
            review_status = "resolved"
        else:
            review_status = "verified"
    return ValidationErrorListResponse(
        document_id=document_id,
        review_status=review_status,
        needs_review=needs_review,
        open_errors=open_errors,
        open_warnings=open_warnings,
        items=items,
    )


@router.post(
    "/documents/{document_id}/validation-errors/{error_id}/resolve",
    response_model=ValidationErrorDTO,
)
async def resolve_validation_error(
    document_id: str,
    error_id: str,
    payload: ResolveErrorRequest,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[ValidationService, Depends(get_validation_service)],
) -> ValidationErrorDTO:
    try:
        updated = await service.resolve_validation_error(
            owner_id=current_user.id,
            resolved_by=str(current_user.email),
            document_id=document_id,
            error_id=error_id,
            payload=payload,
        )
        return ValidationErrorDTO(**updated)
    except ValidationServiceError as exc:
        raise _to_http(exc) from exc


@router.patch(
    "/documents/{document_id}/extractions/{extraction_id}",
    response_model=ExtractionEditResponse,
)
async def edit_extraction(
    document_id: str,
    extraction_id: str,
    payload: ExtractionEditRequest,
    response: Response,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[ValidationService, Depends(get_validation_service)],
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> ExtractionEditResponse:
    expected_version = _parse_if_match(if_match)
    try:
        result = await service.edit_extraction(
            owner_id=current_user.id,
            edited_by=str(current_user.email),
            document_id=document_id,
            extraction_id=extraction_id,
            payload=payload,
            expected_version=expected_version,
        )
    except ValidationServiceError as exc:
        raise _to_http(exc) from exc
    response.headers["ETag"] = f'"{result.version}"'
    return result


@router.get("/documents/{document_id}/revisions", response_model=RevisionListResponse)
async def list_revisions(
    document_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    val_repo: Annotated[ValidationRepository, Depends(get_validation_repository)],
) -> RevisionListResponse:
    rows = await val_repo.list_revisions(current_user.id, document_id)
    return RevisionListResponse(document_id=document_id, items=[RevisionDTO(**r) for r in rows])


@router.get("/cross-verify/candidates", response_model=CrossVerifyCandidatesResponse)
async def get_cross_verify_candidates(
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> CrossVerifyCandidatesResponse:
    items = await list_cross_verify_candidates(database, current_user.id)
    return CrossVerifyCandidatesResponse(items=items)


@router.post("/cross-verify", response_model=CrossVerifyResultDTO, status_code=status.HTTP_200_OK)
async def run_cross_verify(
    payload: CrossVerifyRequest,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[ValidationService, Depends(get_validation_service)],
) -> CrossVerifyResultDTO:
    try:
        return await service.cross_verify(owner_id=current_user.id, payload=payload)
    except ValidationServiceError as exc:
        raise _to_http(exc) from exc


@router.get("/cross-verifications", response_model=CrossVerifyListResponse)
async def list_cross_verifications(
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    val_repo: Annotated[ValidationRepository, Depends(get_validation_repository)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> CrossVerifyListResponse:
    rows = await val_repo.list_cross_verifications(current_user.id, limit=limit)
    return CrossVerifyListResponse(items=[CrossVerifyResultDTO(**r) for r in rows])
