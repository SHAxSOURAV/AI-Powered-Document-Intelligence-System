"""REST endpoints for triggering async AI extraction and reading paginated results."""

from typing import Annotated
from uuid import uuid4

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, Query, status
from redis.asyncio import Redis

from app.core.config import Settings, get_settings
from app.core.database import MongoDatabaseType, get_database
from app.core.error_codes import ErrorCode
from app.core.queue import get_arq_pool
from app.core.redis import get_optional_redis
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.locks import acquire_lock, extract_lock_key, release_lock
from app.features.documents.repository import DocumentRepository
from app.features.extraction.repository import ExtractionRepository
from app.features.extraction.schemas import (
    ExtractionItemDTO,
    ExtractionListResponse,
    ExtractTriggerResponse,
)
from app.features.processing.progress import update_stage

router = APIRouter(prefix="/api/v1/documents", tags=["extraction"])


def get_extraction_repository(
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> ExtractionRepository:
    return ExtractionRepository(database)


def get_doc_repository(
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> DocumentRepository:
    return DocumentRepository(database)


@router.post(
    "/{document_id}/extract",
    response_model=ExtractTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_extraction(
    document_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    doc_repo: Annotated[DocumentRepository, Depends(get_doc_repository)],
    arq_pool: Annotated[ArqRedis | None, Depends(get_arq_pool)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ExtractTriggerResponse:
    if not settings.anthropic_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": ErrorCode.LLM_UNAVAILABLE.value,
                "message": "ANTHROPIC_API_KEY is not configured.",
            },
        )
    if arq_pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": ErrorCode.QUEUE_UNAVAILABLE.value,
                "message": "Background queue is unavailable.",
            },
        )
    doc = await doc_repo.find_document(document_id, owner_id=current_user.id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": ErrorCode.DOCUMENT_NOT_FOUND.value,
                "message": "Document not found.",
            },
        )
    lock_key = extract_lock_key(document_id)
    token = await acquire_lock(redis, lock_key, ttl_seconds=60)
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": ErrorCode.EXTRACTION_IN_PROGRESS.value,
                "message": "Extraction is already queued for this document.",
            },
        )
    try:
        job_id = f"extract:{document_id}:{uuid4().hex[:8]}"
        await doc_repo.update_document(
            document_id, {"extraction_status": "queued", "extraction_error_code": None}
        )
        job = await arq_pool.enqueue_job(
            "extract_document_job",
            document_id,
            lock_token=token,
            lock_key=lock_key,
            _job_id=job_id,
        )
        if job is None:
            await release_lock(redis, lock_key, token)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": ErrorCode.EXTRACTION_IN_PROGRESS.value,
                    "message": "Extraction is already queued for this document.",
                },
            )
        if redis is not None:
            await update_stage(
                redis,
                document_id,
                "extracting",
                status="processing",
                owner_id=current_user.id,
                extraction_status="queued",
            )
    except HTTPException:
        raise
    except Exception:
        await release_lock(redis, lock_key, token)
        raise
    return ExtractTriggerResponse(
        document_id=document_id,
        status="queued",
        job_id=job.job_id,
    )


@router.get("/{document_id}/extractions", response_model=ExtractionListResponse)
async def list_extractions(
    document_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    doc_repo: Annotated[DocumentRepository, Depends(get_doc_repository)],
    ext_repo: Annotated[ExtractionRepository, Depends(get_extraction_repository)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> ExtractionListResponse:
    doc = await doc_repo.find_document(document_id, owner_id=current_user.id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": ErrorCode.DOCUMENT_NOT_FOUND.value,
                "message": "Document not found.",
            },
        )
    rows, total = await ext_repo.list_paginated(document_id, page=page, page_size=page_size)
    items = [ExtractionItemDTO(**row) for row in rows]
    return ExtractionListResponse(
        document_id=document_id,
        page=page,
        page_size=page_size,
        total=total,
        has_more=(page * page_size) < total,
        items=items,
    )
