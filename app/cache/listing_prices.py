import asyncio
import hashlib
import json
import logging
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError
from redis.exceptions import RedisError

from app.cache.redis_client import get_redis
from app.models.price import Price

logger = logging.getLogger(__name__)
_TTL_SECONDS = 60
_TIMEOUT_SECONDS = 0.2
_PREFIX = "cache:skinport:listings:v1"
_GENERATION_KEY = f"{_PREFIX}:generation"


class _CachedPrice(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    market_hash_name: str
    source: str
    currency: str
    suggested_price: Decimal | None
    min_price: Decimal | None
    max_price: Decimal | None
    mean_price: Decimal | None
    median_price: Decimal | None
    quantity: int | None
    updated_at: datetime


_PRICES = TypeAdapter(list[_CachedPrice])


async def read_listings(
    names: list[str], currency: str
) -> tuple[str | None, dict[str, Price] | None]:
    redis = get_redis()
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            generation = await redis.get(_GENERATION_KEY)
            if not isinstance(generation, str):
                return None, None
            identity = json.dumps([currency, sorted(set(names))], separators=(",", ":"))
            digest = hashlib.sha256(identity.encode()).hexdigest()
            key = f"{_PREFIX}:{generation}:{digest}"
            data = await redis.get(key)
    except (RedisError, TimeoutError):
        logger.debug("Кэш цен недоступен, читаем из PostgreSQL.", exc_info=True)
        return None, None
    if data is not None:
        try:
            return key, {
                row.market_hash_name: Price(**row.model_dump())
                for row in _PRICES.validate_json(data)
            }
        except ValidationError:
            logger.warning("Повреждённая запись в кэше цен, читаем из PostgreSQL.")
    return key, None


async def store_listings(key: str, prices: dict[str, Price]) -> None:
    data = _PRICES.dump_json([_CachedPrice.model_validate(price) for price in prices.values()])
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            await get_redis().set(key, data, ex=_TTL_SECONDS)
    except (RedisError, TimeoutError):
        logger.debug("Не удалось сохранить цены в Redis.", exc_info=True)


async def invalidate_listings() -> None:
    # A reader already in progress can only repopulate the old generation.
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            await get_redis().set(_GENERATION_KEY, uuid.uuid4().hex)
    except (RedisError, TimeoutError):
        logger.warning("Не удалось сбросить кэш. Старые записи истекут по TTL.")
