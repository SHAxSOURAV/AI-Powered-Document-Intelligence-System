from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.core.config import Settings, get_settings
from app.features.auth.dependencies import get_auth_service, get_current_user
from app.features.auth.schemas import (
    AccessTokenResponse,
    DeleteAccountRequest,
    DeleteAccountResponse,
    LoginRequest,
    LogoutResponse,
    RegisterRequest,
    UserResponse,
)
from app.features.auth.service import AuthError, AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _to_http_exception(exc: AuthError) -> HTTPException:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
    return HTTPException(
        status_code=exc.status_code,
        detail={"error_code": exc.error_code, "message": exc.message},
        headers=headers,
    )


def _set_refresh_cookie(response: Response, refresh_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=int(settings.refresh_token_ttl.total_seconds()),
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.is_cookie_secure,
        samesite=settings.cookie_samesite,
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.is_cookie_secure,
        samesite=settings.cookie_samesite,
    )


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    try:
        return await service.register(payload)
    except AuthError as exc:
        raise _to_http_exception(exc) from exc


@router.post("/login", response_model=AccessTokenResponse, status_code=status.HTTP_200_OK)
async def login(
    payload: LoginRequest,
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AccessTokenResponse:
    try:
        tokens = await service.login(payload)
    except AuthError as exc:
        raise _to_http_exception(exc) from exc
    _set_refresh_cookie(response, tokens.refresh_token, settings)
    return AccessTokenResponse(access_token=tokens.access_token)


def _verify_origin(request: Request, settings: Settings) -> None:
    origin = request.headers.get("origin")
    if not origin:
        return
    allowed = {item.rstrip("/") for item in settings.cors_origin_list}
    if origin.rstrip("/") not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error_code": "UNTRUSTED_ORIGIN", "message": "Request origin is not allowed."},
        )


def _extract_bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
        return token or None
    return None


@router.post("/refresh", response_model=AccessTokenResponse, status_code=status.HTTP_200_OK)
async def refresh(
    request: Request,
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AccessTokenResponse:
    _verify_origin(request, settings)
    refresh_token = request.cookies.get(settings.refresh_cookie_name)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "INVALID_TOKEN", "message": "Refresh token cookie is missing."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        tokens = await service.refresh(refresh_token)
    except AuthError as exc:
        _clear_refresh_cookie(response, settings)
        raise _to_http_exception(exc) from exc
    _set_refresh_cookie(response, tokens.refresh_token, settings)
    return AccessTokenResponse(access_token=tokens.access_token)


@router.post("/logout", response_model=LogoutResponse, status_code=status.HTTP_200_OK)
async def logout(
    request: Request,
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LogoutResponse:
    _verify_origin(request, settings)
    access_token = _extract_bearer_token(request)
    refresh_token = request.cookies.get(settings.refresh_cookie_name)
    await service.revoke_tokens(access_token=access_token, refresh_token=refresh_token)
    _clear_refresh_cookie(response, settings)
    return LogoutResponse()


@router.get("/me", response_model=UserResponse, status_code=status.HTTP_200_OK)
async def read_me(
    current_user: Annotated[UserResponse, Depends(get_current_user)],
) -> UserResponse:
    return current_user


@router.delete("/me", response_model=DeleteAccountResponse, status_code=status.HTTP_200_OK)
async def delete_me(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    current_user: Annotated[UserResponse, Depends(get_current_user)],
    service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DeleteAccountResponse:
    try:
        await service.delete_account(current_user.id, payload.password)
    except AuthError as exc:
        raise _to_http_exception(exc) from exc
    access_token = _extract_bearer_token(request)
    refresh_token = request.cookies.get(settings.refresh_cookie_name)
    await service.revoke_tokens(access_token=access_token, refresh_token=refresh_token)
    _clear_refresh_cookie(response, settings)
    return DeleteAccountResponse()
