from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis

from app.core.config import Settings, get_settings
from app.core.database import MongoDatabaseType, get_database
from app.core.redis import get_optional_redis
from app.features.auth.repository import UserRepository
from app.features.auth.schemas import UserResponse
from app.features.auth.service import AuthError, AuthService

bearer_scheme = HTTPBearer(bearerFormat="JWT", scheme_name="BearerAuth")


def get_user_repository(
    database: Annotated[MongoDatabaseType, Depends(get_database)],
) -> UserRepository:
    return UserRepository(database)


def get_auth_service(
    repository: Annotated[UserRepository, Depends(get_user_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
    redis: Annotated[Redis | None, Depends(get_optional_redis)],
) -> AuthService:
    return AuthService(repository=repository, settings=settings, redis=redis)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    try:
        return await service.get_user_from_access_token(credentials.credentials)
    except AuthError as exc:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error_code": exc.error_code, "message": exc.message},
            headers=headers,
        ) from exc
