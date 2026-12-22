"""Atomic Redis progress tracking, Pub/Sub snapshots, and worker heartbeat."""

import json
import logging
from datetime import UTC, datetime

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

PROGRESS_TTL_SECONDS = 86_400
HEARTBEAT_TTL_SECONDS = 120
WORKER_HEARTBEAT_KEY = "docintel:worker:heartbeat"


def progress_key(document_id: str) -> str:
    return f"docintel:documents:progress:{document_id}"


def progress_seq_key(document_id: str) -> str:
    return f"docintel:documents:events_seq:{document_id}"


def progress_channel(document_id: str) -> str:
    return f"docintel:documents:events:{document_id}"


async def set_worker_heartbeat(redis: Redis) -> None:
    try:
        await redis.set(
            WORKER_HEARTBEAT_KEY,
            datetime.now(tz=UTC).isoformat(),
            ex=HEARTBEAT_TTL_SECONDS,
        )
    except RedisError as exc:
        logger.warning("Redis set_worker_heartbeat failed: %s", exc)


async def clear_worker_heartbeat(redis: Redis) -> None:
    try:
        await redis.delete(WORKER_HEARTBEAT_KEY)
    except RedisError as exc:
        logger.warning("Redis clear_worker_heartbeat failed: %s", exc)


async def read_worker_heartbeat(redis: Redis) -> str | None:
    try:
        raw = await redis.get(WORKER_HEARTBEAT_KEY)
        return str(raw) if raw else None
    except RedisError as exc:
        logger.warning("Redis read_worker_heartbeat failed: %s", exc)
        return None


async def init_progress(
    redis: Redis,
    document_id: str,
    total_units: int,
    *,
    already_processed: int = 0,
    already_failed: int = 0,
    current_stage: str = "parsing",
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
                    "current_stage": current_stage,
                    "status": "processing",
                },
            )
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            await pipe.execute()
    except RedisError as exc:
        logger.warning("Redis init_progress failed for %s: %s", document_id, exc)


async def update_stage(
    redis: Redis,
    document_id: str,
    stage: str,
    status: str = "processing",
) -> None:
    key = progress_key(document_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping={"current_stage": stage, "status": status})
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            pipe.incr(progress_seq_key(document_id))
            pipe.expire(progress_seq_key(document_id), PROGRESS_TTL_SECONDS)
            results = await pipe.execute()
        snap = await read_progress(redis, document_id)
        payload = json.dumps({**snap, "document_id": document_id, "event_id": str(results[2])})
        await redis.publish(progress_channel(document_id), payload)
    except RedisError as exc:
        logger.warning("Redis update_stage failed for %s: %s", document_id, exc)


async def increment_progress(
    redis: Redis,
    document_id: str,
    *,
    processed_delta: int = 0,
    failed_delta: int = 0,
    status: str | None = None,
    current_stage: str | None = None,
) -> None:
    key = progress_key(document_id)
    seq_key = progress_seq_key(document_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            if processed_delta:
                pipe.hincrby(key, "processed_units", processed_delta)
            if failed_delta:
                pipe.hincrby(key, "failed_units", failed_delta)
            if status:
                pipe.hset(key, "status", status)
            if current_stage:
                pipe.hset(key, "current_stage", current_stage)
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            pipe.incr(seq_key)
            pipe.expire(seq_key, PROGRESS_TTL_SECONDS)
            results = await pipe.execute()
        event_id = str(results[-2])
        snap = await read_progress(redis, document_id)
        payload = json.dumps(
            {
                "event_id": event_id,
                "document_id": document_id,
                "processed_delta": processed_delta,
                "failed_delta": failed_delta,
                "total_units": int(snap.get("total_units") or 0),
                "processed_units": int(snap.get("processed_units") or 0),
                "failed_units": int(snap.get("failed_units") or 0),
                "current_stage": snap.get("current_stage") or current_stage,
                "status": snap.get("status") or status,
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
