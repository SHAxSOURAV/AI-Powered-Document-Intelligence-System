"""Atomic Redis progress tracking and Pub/Sub updates for ingestion jobs."""

import json
import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

PROGRESS_TTL_SECONDS = 86_400


def progress_key(document_id: str) -> str:
    return f"docintel:documents:progress:{document_id}"


def progress_channel(document_id: str) -> str:
    return f"docintel:documents:events:{document_id}"


async def init_progress(
    redis: Redis,
    document_id: str,
    total_units: int,
    *,
    already_processed: int = 0,
    already_failed: int = 0,
) -> None:
    """Initialize progress hash while preserving already-completed units on retry."""
    key = progress_key(document_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(
                key,
                mapping={
                    "total_units": str(total_units),
                    "processed_units": str(max(0, already_processed)),
                    "failed_units": str(max(0, already_failed)),
                    "status": "processing",
                },
            )
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            await pipe.execute()
    except RedisError as exc:
        logger.warning("Redis init_progress failed for %s: %s", document_id, exc)


async def increment_progress(
    redis: Redis,
    document_id: str,
    *,
    processed_delta: int = 0,
    failed_delta: int = 0,
    status: str | None = None,
) -> None:
    key = progress_key(document_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            if processed_delta:
                pipe.hincrby(key, "processed_units", processed_delta)
            if failed_delta:
                pipe.hincrby(key, "failed_units", failed_delta)
            if status:
                pipe.hset(key, "status", status)
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            await pipe.execute()
        payload = json.dumps(
            {
                "document_id": document_id,
                "processed_delta": processed_delta,
                "failed_delta": failed_delta,
                "status": status,
            }
        )
        await redis.publish(progress_channel(document_id), payload)
    except RedisError as exc:
        logger.warning("Redis increment_progress failed for %s: %s", document_id, exc)


async def read_progress(redis: Redis, document_id: str) -> dict[str, str]:
    try:
        result = await redis.hgetall(progress_key(document_id))  # type: ignore[misc]
        return dict(result)
    except RedisError as exc:
        logger.warning("Redis read_progress failed for %s: %s", document_id, exc)
        return {}
