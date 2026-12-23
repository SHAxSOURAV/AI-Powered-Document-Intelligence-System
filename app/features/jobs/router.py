"""HTTP routes for batch job status and retrying failed documents."""

from typing import Annotated

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, status
from redis.asyncio import Redis

from app.core.database import MongoDatabaseType, get_database
from app.core.queue import get_arq_pool
from app.core.redis import get_optional_redis
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.events_router import get_document_repository
from app.features.documents.repository import DocumentRepository
from app.features.jobs.schemas import JobReprocessFailedResponse, JobStatusResponse
from app.features.jobs.service import JobServiceError, get_job_status, reprocess_failed_in_job

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


def _to_http(exc: JobServiceError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"error_code": exc.error_code.value, "message": exc.message},
    )


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_job(
    job_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> JobStatusResponse:
    try:
        return await get_job_status(database, current_user.id, job_id)
    except JobServiceError as exc:
        raise _to_http(exc) from exc


@router.post(
    "/{job_id}/reprocess-failed",
    response_model=JobReprocessFailedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reprocess_failed_job_documents(
    job_id: str,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    database: Annotated[MongoDatabaseType, Depends(get_database)],
    doc_repo: Annotated[DocumentRepository, Depends(get_document_repository)],
    arq_pool: Annotated[ArqRedis | None, Depends(get_arq_pool)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
) -> JobReprocessFailedResponse:
    try:
        return await reprocess_failed_in_job(
            database=database,
            doc_repo=doc_repo,
            arq_pool=arq_pool,
            redis=redis,
            owner_id=current_user.id,
            job_id=job_id,
            triggered_by=str(current_user.email),
        )
    except JobServiceError as exc:
        raise _to_http(exc) from exc
