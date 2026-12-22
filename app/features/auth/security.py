from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError
from pydantic import ValidationError

from app.core.config import Settings
from app.features.auth.schemas import TokenPayload

TokenType = Literal["access", "refresh"]

_password_hash = PasswordHash.recommended()
_DUMMY_HASH = _password_hash.hash("docintel-timing-guard-placeholder")


class TokenError(Exception):
    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return _password_hash.verify(plain_password, hashed_password)
    except (UnknownHashError, HashVerificationError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    _password_hash.verify(plain_password, _DUMMY_HASH)


def _create_token(
    subject: str,
    token_type: TokenType,
    secret: str,
    algorithm: str,
    expires_delta: timedelta,
) -> str:
    now = datetime.now(tz=UTC)
    payload = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
        "jti": uuid4().hex,
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def create_access_token(subject: str, settings: Settings) -> str:
    return _create_token(
        subject=subject,
        token_type="access",
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
        expires_delta=settings.access_token_ttl,
    )


def create_refresh_token(subject: str, settings: Settings) -> str:
    return _create_token(
        subject=subject,
        token_type="refresh",
        secret=settings.jwt_refresh_secret,
        algorithm=settings.jwt_algorithm,
        expires_delta=settings.refresh_token_ttl,
    )


def _decode_token(
    token: str,
    expected_type: TokenType,
    secret: str,
    algorithm: str,
) -> TokenPayload:
    try:
        raw = jwt.decode(
            token,
            secret,
            algorithms=[algorithm],
            options={"require": ["sub", "type", "iat", "exp"]},
        )
        payload = TokenPayload.model_validate(raw)
    except ExpiredSignatureError as exc:
        raise TokenError("TOKEN_EXPIRED", "Token has expired.") from exc
    except (InvalidTokenError, ValidationError) as exc:
        raise TokenError("INVALID_TOKEN", "Could not validate token.") from exc
    if payload.type != expected_type:
        raise TokenError("INVALID_TOKEN", f"Expected {expected_type} token.")
    return payload


def decode_access_token(token: str, settings: Settings) -> TokenPayload:
    return _decode_token(token, "access", settings.jwt_secret, settings.jwt_algorithm)


def decode_refresh_token(token: str, settings: Settings) -> TokenPayload:
    return _decode_token(token, "refresh", settings.jwt_refresh_secret, settings.jwt_algorithm)
