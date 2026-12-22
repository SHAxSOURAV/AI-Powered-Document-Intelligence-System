"""Redis distributed locks (SET NX EX) and fixed-window upload rate limiting."""

import logging
import time
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

_RELEASE_LOCK_LUA = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


def reprocess_lock_key(document_id: str) -> str:
    return f"docintel:documents:lock:reprocess:{document_id}"


def dedup_lock_key(owner_id: str, sha256_hash: str) -> str:
    return f"docintel:documents:lock:sha256:{owner_id}:{sha256_hash}"


def upload_rate_key(owner_id: str) -> str:
    bucket = int(time.time() // 60)
    return f"docintel:documents:rl:upload:{owner_id}:{bucket}"


async def acquire_lock(redis: Redis | None, key: str, ttl_seconds: int = 300) -> str | None:
    """Acquire an atomic Redis lock. Returns token on success, None if held.

    Returns a synthetic bypass token when Redis is unconfigured so local unit tests
    without Redis still proceed explicitly.
    """
    if redis is None:
        return "no-redis"
    token = uuid4().hex
    try:
        acquired = await redis.set(key, token, nx=True, ex=ttl_seconds)
        return token if acquired else None
    except RedisError as exc:
        logger.warning("Redis lock acquire failed for %s: %s", key, exc)
        return "redis-degraded"


async def release_lock(redis: Redis | None, key: str, token: str | None) -> None:
    if redis is None or token in (None, "no-redis", "redis-degraded"):
        return
    try:
        await redis.eval(_RELEASE_LOCK_LUA, 1, key, token)  # type: ignore[misc]
    except RedisError as exc:
        logger.warning("Redis lock release failed for %s: %s", key, exc)


async def check_upload_rate_limit(
    redis: Redis | None,
    owner_id: str,
    count: int,
    limit_per_minute: int,
) -> bool:
    """Return True if within limit, False if rate limit exceeded."""
    if redis is None or limit_per_minute <= 0:
        return True
    key = upload_rate_key(owner_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incrby(key, max(1, count))
            pipe.expire(key, 120)
            results = await pipe.execute()
        current = int(results[0])
        return current <= limit_per_minute
    except RedisError as exc:
        logger.warning("Redis rate limit check failed for %s: %s", owner_id, exc)
        return True
