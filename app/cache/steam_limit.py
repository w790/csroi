import asyncio

from redis.exceptions import RedisError

from app.cache.redis_client import get_redis

STEAM_SLOT_KEY = "limits:steam-priceoverview"
STEAM_REQUEST_INTERVAL_SECONDS = 30
COOLDOWN_MARKER = "rate_limited"


async def steam_retry_after_seconds() -> int | None:
    """Only report an HTTP 429 cooldown, not the normal request interval."""
    try:
        async with asyncio.timeout(0.2):
            async with get_redis().pipeline() as pipeline:
                pipeline.get(STEAM_SLOT_KEY)
                pipeline.ttl(STEAM_SLOT_KEY)
                marker, ttl = await pipeline.execute()
    except (RedisError, TimeoutError):
        return None
    if not isinstance(ttl, int) or ttl <= 0:
        return None
    # Older workers used "1" for both the regular slot and the cooldown.
    if marker == COOLDOWN_MARKER or (marker == "1" and ttl > STEAM_REQUEST_INTERVAL_SECONDS):
        return ttl
    return None
