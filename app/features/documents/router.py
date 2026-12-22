"""HTTP routes for upload, status, SSE events, pages, downloads, and reprocess."""

from collections.abc import AsyncIterable
from typing import Annotated

from arq.connections import ArqRedis
from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.sse import EventSourceResponse, ServerSentEvent
from redis.asyncio import Redis

from app.core.config import Settings, get_settings
from app.core.database import MongoDatabaseType, get_database
from app.core.queue import get_arq_pool
from app.core.redis import get_optional_redis
from app.core.storage import ObjectStorage, R2ObjectStorage
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.cascade import DocumentActiveError, cascade_delete_document
from app.features.documents.events import TERMINAL_STATUSES, stream_document_events
from app.features.documents.repository import DocumentRepository
from app.features.documents.schemas import (
    DocumentDeleteResponse,
    DocumentListResponse,
    DocumentPagesResponse,
    DocumentStatusResponse,
    DownloadUrlResponse,
    ReprocessRequest,
    ReprocessResponse,
    SheetRowsResponse,
    UploadBatchResponse,
)
from app.features.documents.service import DocumentService, DocumentServiceError

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


def _get_storage(settings: Settings) -> ObjectStorage | None:
    if not (
        settings.aws_s3_bucket_name
        and settings.s3_endpoint_url
        and settings.aws_access_key_id
        and settings.aws_secret_access_key
    ):
        return None
    return R2ObjectStorage(
        bucket_name=settings.aws_s3_bucket_name,
        endpoint_url=settings.s3_endpoint_url,
        access_key_id=settings.aws_access_key_id,
        secret_access_key=settings.aws_secret_access_key,
        region_name=settings.aws_region,
    )


def get_document_repository(
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> DocumentRepository:
    return DocumentRepository(database)


def get_document_service(
    repository: Annotated[DocumentRepository, Depends(get_document_repository)],
    arq_pool: Annotated[ArqRedis | None, Depends(get_arq_pool)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentService:
    return DocumentService(
        repository=repository,
        storage=_get_storage(settings),
        arq_pool=arq_pool,
        redis=redis,
        settings=settings,
    )


def _to_http(exc: DocumentServiceError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"error_code": exc.error_code.value, "message": exc.message},
    )


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> DocumentListResponse:
    return await service.list_for_owner(owner_id=current_user.id, limit=limit)


@router.post("/upload", response_model=UploadBatchResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_documents(
    files: Annotated[list[UploadFile], File(...)],
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> UploadBatchResponse:
    try:
        return await service.upload_batch(
            files=files, owner_id=current_user.id, idempotency_key=idempotency_key
        )
    except DocumentServiceError as exc:
        raise _to_http(exc) from exc


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
async def get_document_status(
    document_id: str,
    response: Response,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> DocumentStatusResponse:
    try:
        result = await service.get_status(document_id=document_id, owner_id=current_user.id)
    except DocumentServiceError as exc:
        raise _to_http(exc) from exc
    if result.status not in TERMINAL_STATUSES:
        response.headers["Retry-After"] = "2"
    return result


@router.get("/{document_id}/events", response_class=EventSourceResponse)
async def get_document_events(
    document_id: str,
    request: Request,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    repository: Annotated[DocumentRepository, Depends(get_document_repository)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> AsyncIterable[ServerSentEvent]:
    doc = await repository.find_document(document_id, owner_id=current_user.id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "DOCUMENT_NOT_FOUND", "message": "Document not found."},
        )
    async for event in stream_document_events(
        request=request,
        document_id=document_id,
        owner_id=current_user.id,
        doc=doc,
        repo=repository,
        redis=redis,
        last_event_id=last_event_id,
    ):
        yield event


@router.get("/{document_id}/download-url", response_model=DownloadUrlResponse)
async def get_document_download_url(
    document_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> DownloadUrlResponse:
    try:
        return await service.get_download_url(document_id=document_id, owner_id=current_user.id)
    except DocumentServiceError as exc:
        raise _to_http(exc) from exc


@router.get("/{document_id}/pages", response_model=DocumentPagesResponse)
async def get_document_pages(
    document_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    repository: Annotated[DocumentRepository, Depends(get_document_repository)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
    include_blocks: Annotated[bool, Query()] = False,
) -> DocumentPagesResponse:
    doc = await repository.find_document(document_id, owner_id=current_user.id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "DOCUMENT_NOT_FOUND", "message": "Document not found."},
        )
    pages, total_stored = await repository.list_pages_paginated(
        document_id, page=page, page_size=page_size, include_blocks=include_blocks
    )
    sheets = await repository.list_sheets(document_id) if page == 1 else []
    has_more = (page * page_size) < total_stored
    return DocumentPagesResponse(
        document_id=document_id,
        page=page,
        page_size=page_size,
        total_pages_stored=total_stored,
        has_more=has_more,
        pages=pages,
        sheets=sheets,
    )


@router.get("/{document_id}/sheets/{sheet_index}/rows", response_model=SheetRowsResponse)
async def get_sheet_rows(
    document_id: str,
    sheet_index: int,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    repository: Annotated[DocumentRepository, Depends(get_document_repository)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> SheetRowsResponse:
    doc = await repository.find_document(document_id, owner_id=current_user.id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "DOCUMENT_NOT_FOUND", "message": "Document not found."},
        )
    sheet = await repository.find_sheet(document_id, sheet_index)
    if sheet is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "DOCUMENT_NOT_FOUND", "message": "Sheet not found."},
        )
    rows, total_rows = await repository.list_sheet_rows_paginated(
        document_id, sheet_index, page=page, page_size=page_size
    )
    return SheetRowsResponse(
        document_id=document_id,
        sheet_index=sheet_index,
        sheet_name=str(sheet.get("sheet_name", "")),
        columns=list(sheet.get("columns", [])),
        page=page,
        page_size=page_size,
        total_rows=total_rows,
        has_more=(page * page_size) < total_rows,
        rows=rows,
    )


@router.post(
    "/{document_id}/reprocess",
    response_model=ReprocessResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reprocess_document(
    document_id: str,
    payload: ReprocessRequest,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[DocumentService, Depends(get_document_service)],
) -> ReprocessResponse:
    try:
        return await service.reprocess(
            document_id=document_id,
            owner_id=current_user.id,
            payload=payload,
            triggered_by=str(current_user.email),
        )
    except DocumentServiceError as exc:
        raise _to_http(exc) from exc


@router.delete("/{document_id}", response_model=DocumentDeleteResponse)
async def delete_document(
    document_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    database: Annotated[MongoDatabaseType, Depends(get_database)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentDeleteResponse:
    try:
        deleted = await cascade_delete_document(
            database=database,
            storage=_get_storage(settings),
            redis=redis,
            owner_id=current_user.id,
            document_id=document_id,
        )
    except DocumentActiveError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error_code": "REPROCESS_IN_PROGRESS", "message": str(exc)},
        ) from exc
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "DOCUMENT_NOT_FOUND", "message": "Document not found."},
        )
    return DocumentDeleteResponse(document_id=document_id, deleted=True)
