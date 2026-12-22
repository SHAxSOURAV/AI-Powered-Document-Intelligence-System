"""HTTP route for Task 5 hybrid keyword + semantic search (mounted before /{document_id})."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from redis.asyncio import Redis

from app.core.config import Settings, get_settings
from app.core.database import MongoDatabaseType, get_database
from app.core.error_codes import ErrorCode
from app.core.redis import get_optional_redis
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.search.embedder import Embedder, FastEmbedProvider
from app.features.search.repository import SearchIndexNotReadyError, SearchRepository
from app.features.search.schemas import PaginatedSearchResponse, SearchMode, SearchSortField
from app.features.search.service import SearchService, SearchValidationError

router = APIRouter(prefix="/api/v1/documents", tags=["search"])


def get_search_repository(
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> SearchRepository:
    return SearchRepository(database)


def get_embedder(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Embedder:
    cached: Embedder | None = getattr(request.app.state, "embedder", None)
    if cached is not None:
        return cached
    provider = FastEmbedProvider(
        model_name=settings.embedding_model,
        cache_dir=settings.fastembed_cache_path or None,
    )
    request.app.state.embedder = provider
    return provider


def get_search_service(
    search_repo: Annotated[SearchRepository, Depends(get_search_repository)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SearchService:
    return SearchService(
        search_repo=search_repo,
        embedder=embedder,
        redis=redis,
        settings=settings,
    )


@router.get("/search", response_model=PaginatedSearchResponse)
async def search_documents(
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[SearchService, Depends(get_search_service)],
    q: Annotated[str | None, Query(max_length=300)] = None,
    mode: Annotated[SearchMode, Query()] = "hybrid",
    status_filter: Annotated[str | None, Query(alias="status", max_length=40)] = None,
    currency: Annotated[str | None, Query(max_length=8)] = None,
    supplier: Annotated[str | None, Query(max_length=120)] = None,
    document_type: Annotated[str | None, Query(max_length=40)] = None,
    date_from: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    date_to: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    min_total: Annotated[str | None, Query(max_length=32)] = None,
    max_total: Annotated[str | None, Query(max_length=32)] = None,
    sort_by: Annotated[SearchSortField, Query()] = "relevance",
    cursor: Annotated[str | None, Query(max_length=256)] = None,
    dedupe_by_document: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PaginatedSearchResponse:
    try:
        return await service.search(
            owner_id=current_user.id,
            q=q,
            mode=mode,
            status=status_filter,
            currency=currency,
            supplier=supplier,
            document_type=document_type,
            date_from=date_from,
            date_to=date_to,
            min_total=min_total,
            max_total=max_total,
            sort_by=sort_by,
            cursor=cursor,
            dedupe_by_document=dedupe_by_document,
            limit=limit,
        )
    except SearchValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": ErrorCode.BAD_REQUEST.value,
                "message": str(exc),
            },
        ) from exc
    except SearchIndexNotReadyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": ErrorCode.SEARCH_INDEX_NOT_READY.value,
                "message": "Atlas Search index is not ready yet. Create/wait for indexes.",
            },
        ) from exc
