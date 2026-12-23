"""HTTP route for unified owner-scoped History (cross-checks, edits, upload jobs)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.database import MongoDatabaseType, get_database
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.history.schemas import HistoryResponse
from app.features.history.service import fetch_owner_history

router = APIRouter(prefix="/api/v1", tags=["history"])


@router.get("/history", response_model=HistoryResponse)
async def get_history(
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    database: Annotated[MongoDatabaseType, Depends(get_database)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> HistoryResponse:
    return await fetch_owner_history(database, current_user.id, limit=limit)
