import re
import time
from decimal import Decimal

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel, Field, ValidationError

from app.collectors.sources import CollectorError
from app.db.batching import chunks
from app.domain.records import Listing

URL = "https://api.dmarket.com/marketplace-api/v1/aggregated-prices"
TITLE_BATCH_SIZE = 50
MAX_PAGES_PER_BATCH = 5


class _OfferPrice(BaseModel):
    currency: str = Field(alias="Currency", default="")
    cents: int = Field(alias="Amount", default=0, ge=0, lt=10**14)


class _AggregatedPrice(BaseModel):
    title: str
    price: _OfferPrice | None = Field(alias="offerBestPrice", default=None)
    count: int = Field(alias="offerCount", default=0, ge=0, lt=2**31)


class _PricesPage(BaseModel):
    prices: list[_AggregatedPrice] = Field(alias="aggregatedPrices")
    cursor: str = Field(alias="nextCursor", default="")


class DMarketClient:
    def __init__(self, client: httpx.AsyncClient, api_key: str, secret_key: str) -> None:
        if not re.fullmatch(r"[a-fA-F0-9]{64}", api_key) or not re.fullmatch(
            r"[a-fA-F0-9]{64}|[a-fA-F0-9]{128}", secret_key
        ):
            raise CollectorError("DMarket: неверный формат API-ключей.")
        self._client = client
        self._api_key = api_key.lower()
        self._signing_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(secret_key[:64]))
        if self._signing_key.public_key().public_bytes_raw().hex() != self._api_key:
            raise CollectorError("DMarket: публичный и секретный ключи не образуют пару.")

    async def fetch_listings(self, titles: list[str]) -> list[Listing]:
        listings: list[Listing] = []
        for batch in chunks(sorted(set(titles)), TITLE_BATCH_SIZE):
            entries = await self._fetch_batch(list(batch))
            for title in batch:
                entry = entries.get(title)
                price = _usd_offer(entry)
                listings.append(
                    Listing(
                        market_hash_name=title,
                        currency="USD",
                        suggested_price=None,
                        min_price=price,
                        max_price=None,
                        mean_price=None,
                        median_price=None,
                        quantity=entry.count if price is not None and entry is not None else 0,
                    )
                )
        return listings

    async def _fetch_batch(self, titles: list[str]) -> dict[str, _AggregatedPrice]:
        cursor = ""
        seen_cursors: set[str] = set()
        entries: dict[str, _AggregatedPrice] = {}
        for _ in range(MAX_PAGES_PER_BATCH):
            page = await self._fetch_page(titles, cursor)
            entries.update((entry.title, entry) for entry in page.prices)
            cursor = page.cursor
            if not cursor:
                return entries
            if cursor in seen_cursors:
                break
            seen_cursors.add(cursor)
        raise CollectorError("DMarket: не удалось дочитать страницы котировок.")

    async def _fetch_page(self, titles: list[str], cursor: str) -> _PricesPage:
        request = self._client.build_request(
            "POST",
            URL,
            json={
                "filter": {"game": "a8db", "titles": titles, "includeP2p": False},
                "limit": str(TITLE_BATCH_SIZE),
                "cursor": cursor,
            },
        )
        stamp = str(int(time.time()))
        message = b"POST" + request.url.raw_path + request.content + stamp.encode("ascii")
        request.headers.update(
            {
                "X-Api-Key": self._api_key,
                "X-Sign-Date": stamp,
                "X-Request-Sign": "dmar ed25519 " + self._signing_key.sign(message).hex(),
            }
        )
        response = await self._client.send(request, follow_redirects=False)
        if response.status_code in (401, 403):
            raise CollectorError(f"DMarket: HTTP {response.status_code}, проверьте доступ и ключи.")
        if response.status_code == 429:
            raise CollectorError("DMarket: HTTP 429, лимит запросов.")
        if response.status_code != 200:
            raise CollectorError(f"DMarket: HTTP {response.status_code}.")
        try:
            return _PricesPage.model_validate_json(response.content)
        except ValidationError:
            raise CollectorError("DMarket: неожиданный формат котировок.") from None


def _usd_offer(entry: _AggregatedPrice | None) -> Decimal | None:
    if entry is None or entry.count == 0 or entry.price is None:
        return None
    if entry.price.currency != "USD" or entry.price.cents == 0:
        return None
    return Decimal(entry.price.cents).scaleb(-2)
