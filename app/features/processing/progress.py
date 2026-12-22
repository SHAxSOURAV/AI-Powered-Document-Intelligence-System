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
ARQ_HEALTH_CHECK_KEY = "arq:queue:health-check"


def progress_key(document_id: str) -> str:
    return f"docintel:documents:progress:{document_id}"


def progress_seq_key(document_id: str) -> str:
    return f"docintel:documents:events_seq:{document_id}"


def progress_channel(document_id: str) -> str:
    return f"docintel:documents:events:{document_id}"


def owner_events_channel(owner_id: str) -> str:
    return f"docintel:user:events:{owner_id}"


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
        await redis.delete(WORKER_HEARTBEAT_KEY, ARQ_HEALTH_CHECK_KEY)
    except RedisError as exc:
        logger.warning("Redis clear_worker_heartbeat failed: %s", exc)


async def read_worker_heartbeat(redis: Redis) -> str | None:
    try:
        raw = await redis.get(WORKER_HEARTBEAT_KEY)
        if raw:
            return str(raw)
        fallback = await redis.get(ARQ_HEALTH_CHECK_KEY)
        return str(fallback) if fallback else None
    except RedisError as exc:
        logger.warning("Redis read_worker_heartbeat failed: %s", exc)
        return None


async def register_progress_owner(redis: Redis, document_id: str, owner_id: str) -> None:
    key = progress_key(document_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, "owner_id", owner_id)
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            await pipe.execute()
    except RedisError as exc:
        logger.warning("Redis register_progress_owner failed for %s: %s", document_id, exc)


async def publish_owner_event(redis: Redis, owner_id: str, payload: dict[str, object]) -> None:
    try:
        await redis.publish(owner_events_channel(owner_id), json.dumps(payload))
    except RedisError as exc:
        logger.warning("Redis publish_owner_event failed for %s: %s", owner_id, exc)


async def init_progress(
    redis: Redis,
    document_id: str,
    total_units: int,
    *,
    owner_id: str | None = None,
    already_processed: int = 0,
    already_failed: int = 0,
    current_stage: str = "parsing",
) -> None:
    """Initialize progress hash while preserving already-completed units on retry."""
    key = progress_key(document_id)
    mapping = {
        "total_units": str(total_units),
        "processed_units": str(max(0, already_processed)),
        "failed_units": str(max(0, already_failed)),
        "current_stage": current_stage,
        "status": "processing",
    }
    if owner_id:
        mapping["owner_id"] = owner_id
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping=mapping)
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            await pipe.execute()
    except RedisError as exc:
        logger.warning("Redis init_progress failed for %s: %s", document_id, exc)


async def update_stage(
    redis: Redis,
    document_id: str,
    stage: str,
    status: str = "processing",
    *,
    owner_id: str | None = None,
    extraction_status: str | None = None,
) -> None:
    key = progress_key(document_id)
    mapping = {"current_stage": stage, "status": status}
    if owner_id:
        mapping["owner_id"] = owner_id
    if extraction_status:
        mapping["extraction_status"] = extraction_status
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping=mapping)
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            pipe.incr(progress_seq_key(document_id))
            pipe.expire(progress_seq_key(document_id), PROGRESS_TTL_SECONDS)
            results = await pipe.execute()
        snap = await read_progress(redis, document_id)
        resolved_owner = owner_id or snap.get("owner_id")
        body: dict[str, object] = {
            "event_id": str(results[2]),
            "document_id": document_id,
            "total_units": int(snap.get("total_units") or 0),
            "processed_units": int(snap.get("processed_units") or 0),
            "failed_units": int(snap.get("failed_units") or 0),
            "current_stage": snap.get("current_stage") or stage,
            "status": snap.get("status") or status,
        }
        ext_st = extraction_status or snap.get("extraction_status")
        if ext_st:
            body["extraction_status"] = ext_st
        payload = json.dumps(body)
        await redis.publish(progress_channel(document_id), payload)
        if resolved_owner:
            await redis.publish(owner_events_channel(resolved_owner), payload)
    except RedisError as exc:
        logger.warning("Redis update_stage failed for %s: %s", document_id, exc)


async def increment_progress(
    redis: Redis,
    document_id: str,
    *,
    owner_id: str | None = None,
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
            if owner_id:
                pipe.hset(key, "owner_id", owner_id)
            pipe.expire(key, PROGRESS_TTL_SECONDS)
            pipe.incr(seq_key)
            pipe.expire(seq_key, PROGRESS_TTL_SECONDS)
            results = await pipe.execute()
        event_id = str(results[-2])
        snap = await read_progress(redis, document_id)
        resolved_owner = owner_id or snap.get("owner_id")
        body = {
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
        payload = json.dumps(body)
        await redis.publish(progress_channel(document_id), payload)
        if resolved_owner:
            await redis.publish(owner_events_channel(resolved_owner), payload)
    except RedisError as exc:
        logger.warning("Redis increment_progress failed for %s: %s", document_id, exc)


async def read_progress(redis: Redis, document_id: str) -> dict[str, str]:
    try:
        result = await redis.hgetall(progress_key(document_id))  # type: ignore[misc]
        return dict(result)
    except RedisError as exc:
        logger.warning("Redis read_progress failed for %s: %s", document_id, exc)
        return {}
