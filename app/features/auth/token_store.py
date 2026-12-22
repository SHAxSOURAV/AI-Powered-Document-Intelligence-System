"""Redis JTI revocation store for logout and refresh-token rotation replay defense."""

import logging
import time

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


def revoked_jti_key(jti: str) -> str:
    return f"docintel:auth:revoked:{jti}"


async def revoke_jti(redis: Redis | None, jti: str | None, exp: int) -> None:
    """Blacklist a token JTI in Redis until its natural expiration."""
    if redis is None or not jti:
        return
    ttl = exp - int(time.time())
    if ttl <= 0:
        return
    try:
        await redis.set(revoked_jti_key(jti), "1", ex=ttl)
    except RedisError as exc:
        logger.warning("Redis revoke_jti failed for %s: %s", jti, exc)


async def is_jti_revoked(redis: Redis | None, jti: str | None) -> bool:
    """Return True if the JTI is present in the Redis revocation list."""
    if redis is None or not jti:
        return False
    try:
        return bool(await redis.exists(revoked_jti_key(jti)))
    except RedisError as exc:
        logger.warning("Redis is_jti_revoked failed for %s: %s", jti, exc)
        return False
