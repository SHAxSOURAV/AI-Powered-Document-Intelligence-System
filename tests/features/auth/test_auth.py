from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.features.auth.dependencies import get_auth_service
from app.features.auth.repository import DuplicateEmailError, UserRepository
from app.features.auth.router import router as auth_router
from app.features.auth.service import AuthService


def _test_settings() -> Settings:
    return Settings(
        node_env="development",
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
        jwt_algorithm="HS256",
        jwt_expires_in="15m",
        jwt_refresh_expires_in="7d",
    )


class FakeUserRepository(UserRepository):
    def __init__(self) -> None:
        self._users: dict[str, dict[str, Any]] = {}

    async def ensure_indexes(self) -> None:
        return None

    async def find_by_email(self, email: str) -> dict[str, Any] | None:
        normalized = email.strip().lower()
        return next((doc for doc in self._users.values() if doc["email"] == normalized), None)

    async def find_by_id(self, user_id: str) -> dict[str, Any] | None:
        return self._users.get(user_id)

    async def create_user(
        self,
        email: str,
        password_hash: str,
        full_name: str | None = None,
    ) -> dict[str, Any]:
        normalized = email.strip().lower()
        if await self.find_by_email(normalized) is not None:
            raise DuplicateEmailError("Email is already registered.")
        oid = ObjectId()
        now = datetime.now(tz=UTC)
        doc: dict[str, Any] = {
            "_id": oid,
            "email": normalized,
            "full_name": full_name.strip() if full_name else None,
            "password_hash": password_hash,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        self._users[str(oid)] = doc
        return doc

    async def delete_by_id(self, user_id: str) -> bool:
        return self._users.pop(user_id, None) is not None


@pytest.fixture
def auth_context() -> tuple[FastAPI, FakeUserRepository, Settings]:
    settings = _test_settings()
    repo = FakeUserRepository()
    service = AuthService(repository=repo, settings=settings)

    @asynccontextmanager
    async def noop_lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop_lifespan)
    app.include_router(auth_router)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_service] = lambda: service
    return app, repo, settings


@pytest.fixture
async def client(
    auth_context: tuple[FastAPI, FakeUserRepository, Settings],
) -> AsyncIterator[AsyncClient]:
    app, _, _ = auth_context
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def test_register_success_hashes_password(
    client: AsyncClient,
    auth_context: tuple[FastAPI, FakeUserRepository, Settings],
) -> None:
    _, repo, _ = auth_context
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": "Alice@Example.com", "password": "StrongPassword1!", "full_name": "Alice"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == "alice@example.com"
    assert body["full_name"] == "Alice"
    assert body["is_active"] is True
    assert "password_hash" not in body
    assert "password" not in body
    stored = await repo.find_by_email("alice@example.com")
    assert stored is not None
    assert stored["password_hash"].startswith("$argon2id$")


async def test_register_duplicate_email_returns_409(client: AsyncClient) -> None:
    payload = {"email": "dup@example.com", "password": "StrongPassword1!"}
    first = await client.post("/api/v1/auth/register", json=payload)
    second = await client.post(
        "/api/v1/auth/register",
        json={"email": "DUP@example.com", "password": "StrongPassword1!"},
    )
    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["detail"]["error_code"] == "EMAIL_ALREADY_EXISTS"


async def test_login_sets_httponly_cookie_and_rotates_on_refresh(
    client: AsyncClient,
    auth_context: tuple[FastAPI, FakeUserRepository, Settings],
) -> None:
    _, _, settings = auth_context
    await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "StrongPassword1!"},
    )
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "StrongPassword1!"},
    )
    assert login_res.status_code == 200
    body = login_res.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert "refresh_token" not in body

    set_cookie = login_res.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "path=/api/v1/auth" in set_cookie
    refresh_cookie = login_res.cookies.get(settings.refresh_cookie_name)
    assert refresh_cookie

    refresh_res = await client.post("/api/v1/auth/refresh")
    assert refresh_res.status_code == 200
    assert refresh_res.json()["access_token"]
    assert refresh_res.json()["token_type"] == "bearer"
    assert refresh_res.cookies.get(settings.refresh_cookie_name)

    logout_res = await client.post("/api/v1/auth/logout")
    assert logout_res.status_code == 200
    after_logout = await client.post("/api/v1/auth/refresh")
    assert after_logout.status_code == 401
    assert after_logout.json()["detail"]["error_code"] == "INVALID_TOKEN"


async def test_refresh_rejects_access_token_in_cookie(
    client: AsyncClient,
    auth_context: tuple[FastAPI, FakeUserRepository, Settings],
) -> None:
    _, _, settings = auth_context
    await client.post(
        "/api/v1/auth/register",
        json={"email": "eve@example.com", "password": "StrongPassword1!"},
    )
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "eve@example.com", "password": "StrongPassword1!"},
    )
    access_token = login_res.json()["access_token"]
    client.cookies.set(settings.refresh_cookie_name, access_token, path="/api/v1/auth")
    wrong_type = await client.post("/api/v1/auth/refresh")
    assert wrong_type.status_code == 401
    assert wrong_type.json()["detail"]["error_code"] == "INVALID_TOKEN"


async def test_login_invalid_credentials_returns_401(client: AsyncClient) -> None:
    await client.post(
        "/api/v1/auth/register",
        json={"email": "carol@example.com", "password": "StrongPassword1!"},
    )
    wrong_pw = await client.post(
        "/api/v1/auth/login",
        json={"email": "carol@example.com", "password": "WrongPassword!"},
    )
    unknown_user = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword!"},
    )
    assert wrong_pw.status_code == 401
    assert wrong_pw.json()["detail"]["error_code"] == "INVALID_CREDENTIALS"
    assert unknown_user.status_code == 401
    assert unknown_user.json()["detail"]["error_code"] == "INVALID_CREDENTIALS"


async def test_me_requires_valid_bearer_access_token(
    client: AsyncClient,
    auth_context: tuple[FastAPI, FakeUserRepository, Settings],
) -> None:
    _, _, settings = auth_context
    unauth = await client.get("/api/v1/auth/me")
    assert unauth.status_code == 401

    await client.post(
        "/api/v1/auth/register",
        json={"email": "dan@example.com", "password": "StrongPassword1!"},
    )
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "dan@example.com", "password": "StrongPassword1!"},
    )
    access_token = login_res.json()["access_token"]
    refresh_cookie = login_res.cookies.get(settings.refresh_cookie_name)
    assert refresh_cookie

    me_ok = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_ok.status_code == 200
    assert me_ok.json()["email"] == "dan@example.com"

    with_refresh = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refresh_cookie}"},
    )
    assert with_refresh.status_code == 401

    expired = jwt.encode(
        {
            "sub": me_ok.json()["id"],
            "type": "access",
            "iat": datetime.now(tz=UTC) - timedelta(hours=2),
            "exp": datetime.now(tz=UTC) - timedelta(hours=1),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    me_expired = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert me_expired.status_code == 401
    assert me_expired.json()["detail"]["error_code"] == "TOKEN_EXPIRED"


async def test_delete_me_requires_password_and_clears_cookie(client: AsyncClient) -> None:
    unauth = await client.request(
        "DELETE", "/api/v1/auth/me", json={"password": "StrongPassword1!"}
    )
    assert unauth.status_code == 401

    await client.post(
        "/api/v1/auth/register",
        json={"email": "del@example.com", "password": "StrongPassword1!", "full_name": "Delete Me"},
    )
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "del@example.com", "password": "StrongPassword1!"},
    )
    access_token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}

    missing_pw = await client.delete("/api/v1/auth/me", headers=headers)
    assert missing_pw.status_code == 422

    wrong_pw = await client.request(
        "DELETE", "/api/v1/auth/me", headers=headers, json={"password": "WrongPassword!"}
    )
    assert wrong_pw.status_code == 401
    assert wrong_pw.json()["detail"]["error_code"] == "INVALID_PASSWORD"

    del_res = await client.request(
        "DELETE", "/api/v1/auth/me", headers=headers, json={"password": "StrongPassword1!"}
    )
    assert del_res.status_code == 200
    assert del_res.json()["message"] == "Account deleted successfully."

    me_after = await client.get("/api/v1/auth/me", headers=headers)
    assert me_after.status_code == 401

    refresh_after = await client.post("/api/v1/auth/refresh")
    assert refresh_after.status_code == 401
