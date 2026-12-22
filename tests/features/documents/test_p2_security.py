from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.core.error_codes import ErrorCode
from app.features.auth.dependencies import get_auth_service
from app.features.auth.router import router as auth_router
from app.features.auth.schemas import LoginRequest, RegisterRequest
from app.features.auth.service import AuthService
from app.features.documents.storage import sanitize_filename
from app.features.documents.validator import FileValidationError, validate_uploaded_file
from tests.features.auth.test_auth import FakeUserRepository


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.store[key] = value
        return True

    async def exists(self, key: str) -> int:
        return 1 if key in self.store else 0


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "mongodb_uri": "mongodb://localhost:27017",
        "db_name": "AI_Task_Test",
        "jwt_secret": "unit-test-access-secret-key-0123456789abcdef",
        "jwt_refresh_secret": "unit-test-refresh-secret-key-fedcba9876543210",
        "cors_origins": "http://localhost:3000",
    }
    base.update(overrides)
    return Settings(**base)


def test_sanitize_filename_strips_traversal_and_caps_length() -> None:
    assert sanitize_filename("../../etc/passwd\x00.pdf") == "passwd.pdf"
    assert sanitize_filename("..\\..\\invoices\\..\\q4.xlsx") == "q4.xlsx"
    assert sanitize_filename("   ...  ") == "unnamed"
    long_name = ("a" * 300) + ".pdf"
    cleaned = sanitize_filename(long_name)
    assert len(cleaned) == 255
    assert cleaned.endswith(".pdf")


def test_plain_txt_disguised_as_csv_rejected(tmp_path: Path) -> None:
    fake_csv = tmp_path / "notes.csv"
    fake_csv.write_text(
        "Hello world this is just a plain text paragraph with no delimiters.\n",
        encoding="utf-8",
    )
    with pytest_raises(FileValidationError) as exc:
        validate_uploaded_file(fake_csv, "notes.csv", fake_csv.stat().st_size, _settings())
    assert exc.value.error_code == ErrorCode.UNSUPPORTED_OR_SPOOFED_TYPE


async def test_jti_revocation_on_logout_and_refresh_plus_origin_check() -> None:
    settings = _settings()
    repo = FakeUserRepository()
    fake_redis = _FakeRedis()
    service = AuthService(repository=repo, settings=settings, redis=fake_redis)  # type: ignore[arg-type]

    await service.register(
        RegisterRequest(email="x1@yopmail.com", password="Secure123", full_name="Sadim Hasan")
    )
    tokens = await service.login(LoginRequest(email="x1@yopmail.com", password="Secure123"))

    @asynccontextmanager
    async def noop(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop)
    app.include_router(auth_router)
    app.dependency_overrides[get_auth_service] = lambda: service
    app.dependency_overrides[get_settings] = lambda: settings

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        bad_origin = await client.post(
            "/api/v1/auth/logout",
            headers={"Origin": "https://evil.example"},
        )
        assert bad_origin.status_code == 403
        assert bad_origin.json()["detail"]["error_code"] == "UNTRUSTED_ORIGIN"

        client.cookies.set(settings.refresh_cookie_name, tokens.refresh_token)
        logout_res = await client.post(
            "/api/v1/auth/logout",
            headers={
                "Origin": "http://localhost:3000",
                "Authorization": f"Bearer {tokens.access_token}",
            },
        )
        assert logout_res.status_code == 200

        me_after = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {tokens.access_token}"},
        )
        assert me_after.status_code == 401

        client.cookies.set(settings.refresh_cookie_name, tokens.refresh_token)
        refresh_after = await client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "http://localhost:3000"},
        )
        assert refresh_after.status_code == 401


def pytest_raises(exc_type: type[BaseException]) -> Any:
    import pytest

    return pytest.raises(exc_type)
