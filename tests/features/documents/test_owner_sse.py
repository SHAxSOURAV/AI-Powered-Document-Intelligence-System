"""Tests for owner-scoped multiplexed SSE stream and ARQ health-check fallback."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, patch

from bson import ObjectId
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.redis import get_optional_redis
from app.features.auth.dependencies import get_current_user
from app.features.auth.schemas import UserResponse
from app.features.documents.events_router import get_document_repository
from app.features.documents.repository import DocumentRepository
from app.features.documents.router import router as documents_router
from app.features.processing.progress import (
    ARQ_HEALTH_CHECK_KEY,
    WORKER_HEARTBEAT_KEY,
    owner_events_channel,
    progress_channel,
    update_stage,
)


class _MemRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.published: list[tuple[str, str]] = []

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def publish(self, channel: str, message: str) -> int:
        self.published.append((channel, message))
        return 1

    async def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.hashes.get(key, {}))

    def pipeline(self, transaction: bool = True) -> Any:
        store = self.kv
        hashes = self.hashes

        class _Pipe:
            def __init__(self) -> None:
                self._ops: list[tuple[str, str, Any]] = []

            async def __aenter__(self) -> "_Pipe":
                return self

            async def __aexit__(self, *_: Any) -> None:
                return None

            def incr(self, k: str) -> None:
                self._ops.append(("incr", k, 1))

            def hset(self, k: str, mapping: dict[str, str] | None = None) -> None:
                self._ops.append(("hset", k, dict(mapping or {})))

            def expire(self, k: str, s: int) -> None:
                self._ops.append(("expire", k, s))

            async def execute(self) -> list[int]:
                out: list[int] = []
                for op, k, payload in self._ops:
                    if op == "incr":
                        val = int(store.get(k, "0")) + int(payload)
                        store[k] = str(val)
                        out.append(val)
                    elif op == "hset":
                        hashes.setdefault(k, {}).update(payload)
                        out.append(1)
                    else:
                        out.append(1)
                return out

        return _Pipe()


class _FakeRepo(DocumentRepository):
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._items = docs

    async def list_documents(self, owner_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return [d for d in self._items if d.get("owner_id") == owner_id][:limit]


async def test_health_accepts_arq_native_health_check_key() -> None:
    from app.main import create_app

    app = create_app()
    app.state.database = object()
    redis = _MemRedis()
    app.state.redis = redis
    with (
        patch("app.main.ping_database", new=AsyncMock(return_value=None)),
        patch("app.main.ping_redis", new=AsyncMock(return_value=True)),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            down = await client.get("/api/v1/health")
            assert down.status_code == 503
            assert down.json()["worker"] == "unreachable"

            redis.kv[ARQ_HEALTH_CHECK_KEY] = "Dec-23 00:45:00 j_complete=1"
            up = await client.get("/api/v1/health")
            assert up.status_code == 200
            assert up.json()["worker"] == "ok"

            del redis.kv[ARQ_HEALTH_CHECK_KEY]
            redis.kv[WORKER_HEARTBEAT_KEY] = "2026-12-23T00:00:00+00:00"
            hb = await client.get("/api/v1/health")
            assert hb.status_code == 200
            assert hb.json()["worker"] == "ok"


async def test_owner_sse_route_precedence_and_fanout_publish() -> None:
    doc_id = str(ObjectId())
    other_id = str(ObjectId())
    repo = _FakeRepo(
        [
            {"_id": ObjectId(doc_id), "owner_id": "u1", "status": "completed", "total_pages": 2},
            {"_id": ObjectId(other_id), "owner_id": "u2", "status": "queued", "total_pages": 1},
        ]
    )
    redis = _MemRedis()
    await update_stage(redis, doc_id, "parsing", owner_id="u1")  # type: ignore[arg-type]
    channels = [c for c, _ in redis.published]
    assert progress_channel(doc_id) in channels
    assert owner_events_channel("u1") in channels

    @asynccontextmanager
    async def noop(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = FastAPI(lifespan=noop)
    app.include_router(documents_router)
    app.dependency_overrides[get_current_user] = lambda: UserResponse(
        id="u1",
        email="x1@yopmail.com",
        full_name="Sadim Hasan",
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )
    app.dependency_overrides[get_document_repository] = lambda: repo
    app.dependency_overrides[get_optional_redis] = lambda: None

    with patch("app.features.documents.events.MAX_STREAM_SECONDS", 0.05):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/documents/events")
            assert resp.status_code == 200
            assert "text/event-stream" in resp.headers["content-type"]
            assert "event: snapshot" in resp.text
            assert doc_id in resp.text
            assert other_id not in resp.text
