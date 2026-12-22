from typing import Any, NamedTuple

from fastapi import status
from redis.asyncio import Redis

from app.core.config import Settings
from app.features.auth.repository import DuplicateEmailError, UserRepository
from app.features.auth.schemas import LoginRequest, RegisterRequest, UserResponse
from app.features.auth.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
    hash_password,
    verify_dummy_password,
    verify_password,
)
from app.features.auth.token_store import is_jti_revoked, revoke_jti


class TokenPair(NamedTuple):
    access_token: str
    refresh_token: str


class AuthError(Exception):
    def __init__(self, status_code: int, error_code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


def to_user_response(doc: dict[str, Any]) -> UserResponse:
    return UserResponse(
        id=str(doc["_id"]),
        email=doc["email"],
        full_name=doc.get("full_name"),
        is_active=bool(doc.get("is_active", True)),
        created_at=doc["created_at"],
    )


class AuthService:
    def __init__(
        self,
        repository: UserRepository,
        settings: Settings,
        redis: Redis | None = None,
    ) -> None:
        self._repository = repository
        self._settings = settings
        self._redis = redis

    async def register(self, payload: RegisterRequest) -> UserResponse:
        email = str(payload.email).strip().lower()
        existing = await self._repository.find_by_email(email)
        if existing is not None:
            raise AuthError(
                status.HTTP_409_CONFLICT,
                "EMAIL_ALREADY_EXISTS",
                "An account with this email already exists.",
            )
        password_hash = hash_password(payload.password)
        try:
            doc = await self._repository.create_user(
                email=email,
                password_hash=password_hash,
                full_name=payload.full_name,
            )
        except DuplicateEmailError as exc:
            raise AuthError(
                status.HTTP_409_CONFLICT,
                "EMAIL_ALREADY_EXISTS",
                "An account with this email already exists.",
            ) from exc
        return to_user_response(doc)

    async def login(self, payload: LoginRequest) -> TokenPair:
        user = await self._repository.find_by_email(str(payload.email))
        if user is None:
            verify_dummy_password(payload.password)
            raise AuthError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_CREDENTIALS",
                "Invalid email or password.",
            )
        if not verify_password(payload.password, str(user.get("password_hash", ""))):
            raise AuthError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_CREDENTIALS",
                "Invalid email or password.",
            )
        if not user.get("is_active", True):
            raise AuthError(
                status.HTTP_403_FORBIDDEN,
                "USER_INACTIVE",
                "User account is inactive.",
            )
        user_id = str(user["_id"])
        return TokenPair(
            access_token=create_access_token(user_id, self._settings),
            refresh_token=create_refresh_token(user_id, self._settings),
        )

    async def refresh(self, refresh_token: str) -> TokenPair:
        try:
            claims = decode_refresh_token(refresh_token, self._settings)
        except TokenError as exc:
            raise AuthError(status.HTTP_401_UNAUTHORIZED, exc.error_code, exc.message) from exc
        if await is_jti_revoked(self._redis, claims.jti):
            raise AuthError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_TOKEN",
                "Token has been revoked.",
            )
        user = await self._repository.find_by_id(claims.sub)
        if user is None:
            raise AuthError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_TOKEN",
                "Could not validate token.",
            )
        if not user.get("is_active", True):
            raise AuthError(
                status.HTTP_403_FORBIDDEN,
                "USER_INACTIVE",
                "User account is inactive.",
            )
        await revoke_jti(self._redis, claims.jti, claims.exp)
        user_id = str(user["_id"])
        return TokenPair(
            access_token=create_access_token(user_id, self._settings),
            refresh_token=create_refresh_token(user_id, self._settings),
        )

    async def revoke_tokens(
        self,
        access_token: str | None,
        refresh_token: str | None,
    ) -> None:
        if access_token:
            try:
                access_claims = decode_access_token(access_token, self._settings)
                await revoke_jti(self._redis, access_claims.jti, access_claims.exp)
            except TokenError:
                pass
        if refresh_token:
            try:
                refresh_claims = decode_refresh_token(refresh_token, self._settings)
                await revoke_jti(self._redis, refresh_claims.jti, refresh_claims.exp)
            except TokenError:
                pass

    async def get_user_from_access_token(self, token: str) -> UserResponse:
        try:
            claims = decode_access_token(token, self._settings)
        except TokenError as exc:
            raise AuthError(status.HTTP_401_UNAUTHORIZED, exc.error_code, exc.message) from exc
        if await is_jti_revoked(self._redis, claims.jti):
            raise AuthError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_TOKEN",
                "Token has been revoked.",
            )
        user = await self._repository.find_by_id(claims.sub)
        if user is None:
            raise AuthError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_TOKEN",
                "Could not validate token.",
            )
        if not user.get("is_active", True):
            raise AuthError(
                status.HTTP_403_FORBIDDEN,
                "USER_INACTIVE",
                "User account is inactive.",
            )
        return to_user_response(user)

    async def delete_account(self, user_id: str, password: str) -> None:
        user = await self._repository.find_by_id(user_id)
        if user is None:
            raise AuthError(
                status.HTTP_404_NOT_FOUND,
                "USER_NOT_FOUND",
                "User account not found.",
            )
        if not verify_password(password, str(user.get("password_hash", ""))):
            raise AuthError(
                status.HTTP_401_UNAUTHORIZED,
                "INVALID_PASSWORD",
                "Incorrect password.",
            )
        deleted = await self._repository.delete_by_id(user_id)
        if not deleted:
            raise AuthError(
                status.HTTP_404_NOT_FOUND,
                "USER_NOT_FOUND",
                "User account not found.",
            )
