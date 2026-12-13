import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from typing import cast
from unittest.mock import AsyncMock, Mock

from pytest import MonkeyPatch
from redis.exceptions import ConnectionError
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import listing_prices
from app.models.price import Price
from app.repositories.prices import PriceRepository


def test_listing_cache_reuses_prices_until_invalidated_and_handles_outage(
    monkeypatch: MonkeyPatch,
) -> None:
    async def check() -> None:
        values: dict[str, str | bytes] = {}

        async def cache_set(key: str, data: str | bytes, *, ex: int | None = None) -> None:
            if isinstance(data, bytes):
                assert ex == 60
            values[key] = data

        redis = Mock(get=AsyncMock(side_effect=values.get), set=AsyncMock(side_effect=cache_set))
        monkeypatch.setattr(listing_prices, "get_redis", lambda: redis)
        name = "Prisma Case"
        timestamp = datetime.now(UTC)
        row = Price(
            id=1,
            market_hash_name=name,
            source="skinport",
            currency="USD",
            min_price=Decimal("0.83"),
            updated_at=timestamp,
        )
        session = Mock(scalars=AsyncMock(return_value=[row]))
        repository = PriceRepository(cast(AsyncSession, session), cache_listings=True)

        await listing_prices.invalidate_listings()
        await repository.listings_for([name], "skinport", "USD")
        hit = await repository.listings_for([name, name], "skinport", "USD")
        assert session.scalars.await_count == 1
        assert hit[name].min_price == Decimal("0.83")
        assert hit[name].updated_at == timestamp

        row.min_price = Decimal("0.90")
        await listing_prices.invalidate_listings()
        refreshed = await repository.listings_for([name], "skinport", "USD")
        assert refreshed[name].min_price == Decimal("0.90")
        assert session.scalars.await_count == 2

        redis.get.side_effect = ConnectionError("Redis unavailable")
        fallback = await repository.listings_for([name], "skinport", "USD")
        assert fallback[name].min_price == Decimal("0.90")
        assert session.scalars.await_count == 3

    asyncio.run(check())
