"""Shared async Redis client managed in FastAPI lifespan."""

from fastapi import Request
from redis.asyncio import Redis
from redis.backoff import ExponentialBackoff
from redis.retry import Retry

from app.core.config import Settings


def create_redis_client(settings: Settings) -> Redis:
    client: Redis = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        max_connections=50,
        socket_connect_timeout=5,
        socket_timeout=5,
        health_check_interval=30,
        retry=Retry(ExponentialBackoff(), 3),
    )
    return client


async def ping_redis(client: Redis) -> bool:
    return bool(await client.ping())


async def close_redis_client(client: Redis) -> None:
    await client.aclose()


def get_redis(request: Request) -> Redis:
    client: Redis | None = getattr(request.app.state, "redis", None)
    if client is None:
        raise RuntimeError("Redis client is not initialized.")
    return client


def get_optional_redis(request: Request) -> Redis | None:
    client: Redis | None = getattr(request.app.state, "redis", None)
    return client
