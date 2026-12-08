import asyncio
import json
from decimal import Decimal

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.collectors.dmarket import DMarketClient
from app.collectors.sources import CollectorError


def test_dmarket_signs_exact_body_and_converts_paginated_quotes() -> None:
    key = Ed25519PrivateKey.generate()
    public_key = key.public_key().public_bytes_raw().hex()
    cursors: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/marketplace-api/v1/aggregated-prices"
        assert request.method == "POST"
        assert request.headers["X-Api-Key"] == public_key
        signature = request.headers["X-Request-Sign"].removeprefix("dmar ed25519 ")
        key.public_key().verify(
            bytes.fromhex(signature),
            b"POST"
            + request.url.raw_path
            + request.content
            + request.headers["X-Sign-Date"].encode(),
        )
        body = json.loads(request.content)
        assert body["filter"] == {
            "game": "a8db",
            "titles": ["Case A", "Case B", "Case C"],
            "includeP2p": False,
        }
        assert body["limit"] == "50"
        cursors.append(body["cursor"])
        if body["cursor"]:
            return httpx.Response(
                200,
                json={
                    "aggregatedPrices": [
                        {
                            "title": "Case B",
                            "offerBestPrice": {"Currency": "EUR", "Amount": "99"},
                            "offerCount": "1",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "aggregatedPrices": [
                    {
                        "title": "Case A",
                        "offerBestPrice": {"Currency": "USD", "Amount": "123"},
                        "offerCount": "4",
                    }
                ],
                "nextCursor": "next",
            },
        )

    async def fetch() -> list[tuple[str, Decimal | None, int | None]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            collector = DMarketClient(http, public_key, key.private_bytes_raw().hex() + public_key)
            rows = await collector.fetch_listings(["Case B", "Case A", "Case C"])
            return [(row.market_hash_name, row.min_price, row.quantity) for row in rows]

    assert asyncio.run(fetch()) == [
        ("Case A", Decimal("1.23"), 4),
        ("Case B", None, 0),
        ("Case C", None, 0),
    ]
    assert cursors == ["", "next"]


def test_dmarket_rate_limit_stops_sync() -> None:
    key = Ed25519PrivateKey.generate()

    async def fetch() -> None:
        transport = httpx.MockTransport(lambda _: httpx.Response(429))
        async with httpx.AsyncClient(transport=transport) as http:
            await DMarketClient(
                http, key.public_key().public_bytes_raw().hex(), key.private_bytes_raw().hex()
            ).fetch_listings(["Prisma Case"])

    with pytest.raises(CollectorError, match="HTTP 429"):
        asyncio.run(fetch())
