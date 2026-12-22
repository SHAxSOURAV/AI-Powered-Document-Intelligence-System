"""Two-layer Redis search cache with O(1) owner-version invalidation (zero KEYS *)."""

import hashlib
import json
import logging
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)
OWNER_VER_TTL_SECONDS = 86_400 * 7


def _hash_text(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def qvec_key(model_name: str, query: str) -> str:
    norm = f"{model_name}:{query.strip().lower()}"
    return f"docintel:search:qvec:{_hash_text(norm)}"


def owner_version_key(owner_id: str) -> str:
    return f"docintel:search:ver:{owner_id}"


def response_key(owner_id: str, version: int, params: dict[str, Any]) -> str:
    stable = json.dumps(params, sort_keys=True, default=str)
    return f"docintel:search:res:{owner_id}:v{version}:{_hash_text(stable)}"


async def get_cached_query_vector(
    redis: Redis | None,
    model_name: str,
    query: str,
) -> list[float] | None:
    if redis is None:
        return None
    try:
        raw = await redis.get(qvec_key(model_name, query))
        if not raw:
            return None
        decoded = json.loads(raw)
        return [float(x) for x in decoded] if isinstance(decoded, list) else None
    except (RedisError, ValueError, TypeError) as exc:
        logger.warning("Redis qvec read failed: %s", exc)
        return None


async def set_cached_query_vector(
    redis: Redis | None,
    model_name: str,
    query: str,
    vector: list[float],
    ttl_seconds: int = 3600,
) -> None:
    if redis is None:
        return
    try:
        compact = json.dumps([round(x, 6) for x in vector], separators=(",", ":"))
        await redis.set(qvec_key(model_name, query), compact, ex=ttl_seconds)
    except RedisError as exc:
        logger.warning("Redis qvec write failed: %s", exc)


async def get_owner_cache_version(redis: Redis | None, owner_id: str) -> int:
    if redis is None:
        return 0
    try:
        raw = await redis.get(owner_version_key(owner_id))
        return int(raw) if raw and str(raw).isdigit() else 0
    except (RedisError, ValueError) as exc:
        logger.warning("Redis search version read failed: %s", exc)
        return 0


async def bump_owner_cache_version(redis: Redis | None, owner_id: str) -> None:
    """O(1) invalidation for all cached responses belonging to owner_id."""
    if redis is None:
        return
    key = owner_version_key(owner_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, OWNER_VER_TTL_SECONDS)
            await pipe.execute()
    except RedisError as exc:
        logger.warning("Redis search cache invalidation failed for %s: %s", owner_id, exc)


async def get_cached_search_response(
    redis: Redis | None,
    owner_id: str,
    params: dict[str, Any],
) -> dict[str, Any] | None:
    if redis is None:
        return None
    try:
        ver = await get_owner_cache_version(redis, owner_id)
        raw = await redis.get(response_key(owner_id, ver, params))
        if not raw:
            return None
        decoded = json.loads(raw)
        return decoded if isinstance(decoded, dict) else None
    except (RedisError, ValueError) as exc:
        logger.warning("Redis search response read failed: %s", exc)
        return None


async def set_cached_search_response(
    redis: Redis | None,
    owner_id: str,
    params: dict[str, Any],
    payload: dict[str, Any],
    ttl_seconds: int = 180,
) -> None:
    if redis is None:
        return
    try:
        ver = await get_owner_cache_version(redis, owner_id)
        await redis.set(
            response_key(owner_id, ver, params),
            json.dumps(payload, separators=(",", ":"), default=str),
            ex=ttl_seconds,
        )
    except RedisError as exc:
        logger.warning("Redis search response write failed: %s", exc)
