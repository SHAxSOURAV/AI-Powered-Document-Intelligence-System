"""ARQ queue settings and JSON-only serializer (zero pickle)."""

import json
from typing import Any

from arq.connections import ArqRedis, RedisSettings, create_pool
from fastapi import Request


def json_serializer(data: dict[str, Any]) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode("utf-8")


def json_deserializer(raw: bytes) -> dict[str, Any]:
    decoded = json.loads(raw.decode("utf-8"))
    if not isinstance(decoded, dict):
        raise ValueError("Expected JSON object payload for ARQ job.")
    return decoded


def get_arq_settings(redis_url: str) -> RedisSettings:
    return RedisSettings.from_dsn(redis_url)


async def create_arq_pool(redis_url: str) -> ArqRedis:
    return await create_pool(
        get_arq_settings(redis_url),
        job_serializer=json_serializer,
        job_deserializer=json_deserializer,
    )


async def close_arq_pool(pool: ArqRedis) -> None:
    await pool.aclose()


def get_arq_pool(request: Request) -> ArqRedis | None:
    pool: ArqRedis | None = getattr(request.app.state, "arq_pool", None)
    return pool
