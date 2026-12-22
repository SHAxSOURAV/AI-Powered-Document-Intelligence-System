"""SSE endpoints for multiplexed owner updates and single-document progress streams."""

from collections.abc import AsyncIterable
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from redis.asyncio import Redis

from app.core.database import MongoDatabaseType, get_database
from app.core.redis import get_optional_redis
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.events import stream_document_events, stream_owner_events
from app.features.documents.repository import DocumentRepository

events_router = APIRouter()


def get_document_repository(
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> DocumentRepository:
    return DocumentRepository(database)


@events_router.get("/events", response_class=EventSourceResponse)
async def get_owner_document_events(
    request: Request,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    repository: Annotated[DocumentRepository, Depends(get_document_repository)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> AsyncIterable[ServerSentEvent]:
    async for event in stream_owner_events(
        request=request,
        owner_id=current_user.id,
        repo=repository,
        redis=redis,
        last_event_id=last_event_id,
    ):
        yield event


@events_router.get("/{document_id}/events", response_class=EventSourceResponse)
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
