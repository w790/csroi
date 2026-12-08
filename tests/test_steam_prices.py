import asyncio
from decimal import Decimal

import httpx
import pytest

from app.collectors.sources import CollectorError
from app.collectors.steam import SteamRateLimited, fetch_steam_listing
from app.domain.records import Listing


def _fetch(response: httpx.Response) -> Listing:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.params["market_hash_name"] == "Prisma Case"
        assert request.url.params["appid"] == "730"
        assert request.url.params["currency"] == "1"
        return response

    async def get_price() -> Listing:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await fetch_steam_listing(client, "Prisma Case")

    return asyncio.run(get_price())


def test_steam_uses_lowest_listing_price_in_usd() -> None:
    row = _fetch(
        httpx.Response(
            200,
            json={
                "success": True,
                "lowest_price": "$1,234.56",
                "median_price": "$9.00",
                "volume": "50",
            },
        )
    )
    assert row.min_price == Decimal("1234.56")
    assert row.quantity is None


def test_steam_refuses_other_currencies() -> None:
    with pytest.raises(CollectorError, match="USD"):
        _fetch(httpx.Response(200, json={"success": True, "lowest_price": "1,23 EUR"}))


def test_steam_preserves_longer_retry_after() -> None:
    with pytest.raises(SteamRateLimited) as error:
        _fetch(httpx.Response(429, headers={"Retry-After": "1800"}))
    assert error.value.cooldown_seconds == 1800
