import re
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from math import ceil

import httpx
from pydantic import BaseModel, ValidationError

from app.collectors.sources import CollectorError
from app.domain.records import Listing

STEAM_PRICE_URL = "https://steamcommunity.com/market/priceoverview/"
DEFAULT_COOLDOWN_SECONDS = 900
_USD_PRICE = re.compile(r"\$(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)\.[0-9]{2}")


class SteamRateLimited(CollectorError):
    def __init__(self, retry_after: str | None) -> None:
        self.cooldown_seconds = _cooldown_seconds(retry_after)
        super().__init__(f"Steam: HTTP 429, пауза {self.cooldown_seconds} с.")


class _Overview(BaseModel):
    success: bool
    lowest_price: str | None = None


async def fetch_steam_listing(client: httpx.AsyncClient, name: str) -> Listing:
    response = await client.get(
        STEAM_PRICE_URL,
        params={"appid": "730", "currency": "1", "country": "US", "market_hash_name": name},
    )
    if response.status_code == 429:
        raise SteamRateLimited(response.headers.get("Retry-After"))
    if response.status_code != 200:
        raise CollectorError(f"Steam: HTTP {response.status_code}.")
    try:
        overview = _Overview.model_validate_json(response.content)
    except ValidationError:
        raise CollectorError("Steam: неожиданный формат котировки.") from None
    price = _parse_price(overview.lowest_price) if overview.success else None
    return Listing(
        market_hash_name=name,
        currency="USD",
        suggested_price=None,
        min_price=price,
        max_price=None,
        mean_price=None,
        median_price=None,
        quantity=None if price is not None else 0,
    )


def _parse_price(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    clean = raw.strip()
    if not _USD_PRICE.fullmatch(clean):
        raise CollectorError("Steam: ожидалась цена в USD.")
    value = Decimal(clean[1:].replace(",", ""))
    if not 0 < value < Decimal(10**12):
        raise CollectorError("Steam: цена вне допустимого диапазона.")
    return value


def _cooldown_seconds(value: str | None) -> int:
    if value:
        if value.isascii() and value.isdigit() and len(value) <= 10:
            return max(DEFAULT_COOLDOWN_SECONDS, int(value))
        try:
            retry_at = parsedate_to_datetime(value)
            retry_at = retry_at.replace(tzinfo=UTC) if retry_at.tzinfo is None else retry_at
            return max(
                DEFAULT_COOLDOWN_SECONDS, ceil((retry_at - datetime.now(UTC)).total_seconds())
            )
        except (ValueError, OverflowError):
            pass
    return DEFAULT_COOLDOWN_SECONDS
