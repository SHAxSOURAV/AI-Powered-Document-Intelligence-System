"""Focused tests for email normalization (spaces and uppercase) on register and login."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.features.auth.dependencies import get_auth_service
from app.features.auth.router import router as auth_router
from app.features.auth.service import AuthService
from tests.features.auth.test_auth import FakeUserRepository


def _build_app() -> tuple[FastAPI, FakeUserRepository]:
    settings = Settings(
        node_env="development",
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
        jwt_algorithm="HS256",
        jwt_expires_in="15m",
        jwt_refresh_expires_in="7d",
    )
    repo = FakeUserRepository()
    service = AuthService(repository=repo, settings=settings)

    @asynccontextmanager
    async def noop(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop)
    app.include_router(auth_router)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_service] = lambda: service
    return app, repo


async def test_register_and_login_normalize_email_spaces_and_case() -> None:
    app, repo = _build_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "  X1 @YopMail.COM  ",
                "password": "  Secure123  ",
                "full_name": "  Sadim Hasan  ",
            },
        )
        assert reg.status_code == 201
        assert reg.json()["email"] == "x1@yopmail.com"
        assert reg.json()["full_name"] == "Sadim Hasan"

        dup = await client.post(
            "/api/v1/auth/register",
            json={"email": "x1@yopmail.com", "password": "OtherPassword1!"},
        )
        assert dup.status_code == 409

        # Login with different casing and spaces succeeds; password keeps exact spaces.
        ok = await client.post(
            "/api/v1/auth/login",
            json={"email": "\tX1@ yopmail.COM\n", "password": "  Secure123  "},
        )
        assert ok.status_code == 200
        assert ok.json()["access_token"]

        trimmed_pw = await client.post(
            "/api/v1/auth/login",
            json={"email": "x1@yopmail.com", "password": "Secure123"},
        )
        assert trimmed_pw.status_code == 401

        assert await repo.find_by_email("  X1@YOPMAIL.com ") is not None
