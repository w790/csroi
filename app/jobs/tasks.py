import asyncio
import logging
from datetime import UTC, datetime

import httpx

from app.cache.listing_prices import invalidate_listings
from app.cache.price_lock import acquire_price_lock, release_price_lock
from app.cache.redis_client import get_redis
from app.cache.steam_limit import COOLDOWN_MARKER, STEAM_REQUEST_INTERVAL_SECONDS, STEAM_SLOT_KEY
from app.collectors.dmarket import DMarketClient
from app.collectors.sources import BymykelClient, SkinportClient
from app.collectors.steam import SteamRateLimited, fetch_steam_listing
from app.core.config import settings
from app.db.session import SessionLocal
from app.domain.constants import SOURCE_DMARKET, SOURCE_STEAM, WEAPON_CASE_TYPE
from app.domain.records import CrateRecord, SkinRecord
from app.repositories.catalog import CatalogRepository
from app.repositories.prices import PriceRepository
from app.services.catalog_sync import CatalogSyncService
from app.services.price_sync import PriceSyncService

logger = logging.getLogger(__name__)
_catalog_lock = asyncio.Lock()
_price_lock = asyncio.Lock()


async def run_catalog_sync() -> dict[str, int]:
    async with _catalog_lock:
        return await _sync_catalog()


async def run_price_sync() -> None:
    async with _price_lock:
        await _sync_prices_under_redis_lock()


async def run_dmarket_sync() -> None:
    async with SessionLocal() as session:
        cases = await CatalogRepository(session).list_cases(WEAPON_CASE_TYPE)
    if not cases:
        logger.info("DMarket: ждём первичной загрузки каталога.")
        return
    async with httpx.AsyncClient(timeout=20) as client:
        dmarket = DMarketClient(
            client,
            settings.dmarket_api_key.get_secret_value(),
            settings.dmarket_secret_key.get_secret_value(),
        )
        listings = await dmarket.fetch_listings([case.market_hash_name for case in cases])
    async with SessionLocal() as session:
        await PriceRepository(session).upsert_listings(listings, datetime.now(UTC), SOURCE_DMARKET)
        await session.commit()
    logger.info(
        "DMarket: котировки есть для %s из %s кейсов.",
        sum(listing.min_price is not None for listing in listings),
        len(listings),
    )


async def run_steam_sync() -> None:
    redis = get_redis()
    if not await redis.set(STEAM_SLOT_KEY, "1", nx=True, ex=STEAM_REQUEST_INTERVAL_SECONDS):
        return
    async with SessionLocal() as session:
        name = await PriceRepository(session).case_name_to_refresh(SOURCE_STEAM, "USD")
    if name is None:
        return
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            listing = await fetch_steam_listing(client, name)
    except SteamRateLimited as exc:
        await redis.set(STEAM_SLOT_KEY, COOLDOWN_MARKER, ex=exc.cooldown_seconds)
        logger.warning("%s", exc)
        return
    async with SessionLocal() as session:
        await PriceRepository(session).upsert_listings([listing], datetime.now(UTC), SOURCE_STEAM)
        await session.commit()
    logger.info("Steam: обновлена котировка %s.", name)


async def _sync_catalog() -> dict[str, int]:
    skins, crates = await _fetch_catalog()
    async with SessionLocal() as session:
        repository = CatalogRepository(session)
        service = CatalogSyncService(repository)
        stats = await service.sync(skins, crates)
        await session.commit()
    return stats


async def _fetch_catalog() -> tuple[list[SkinRecord], list[CrateRecord]]:
    async with _http_client() as client:
        bymykel = BymykelClient(client, settings.bymykel_base_url)
        skins = await bymykel.fetch_skins()
        crates = await bymykel.fetch_crates()
    return skins, crates


async def _sync_prices_under_redis_lock() -> None:
    token = await acquire_price_lock()
    if token is None:
        logger.info("price sync skipped, another process holds the lock")
        return
    try:
        await _sync_prices()
    finally:
        await release_price_lock(token)


async def _sync_prices() -> None:
    async with _http_client() as client, SessionLocal() as session:
        skinport = SkinportClient(
            client,
            settings.skinport_base_url,
            settings.skinport_app_id,
            settings.skinport_currency,
        )
        repository = PriceRepository(session)
        service = PriceSyncService(skinport, repository, settings.skinport_currency)
        await service.sync()
        await session.commit()
        await invalidate_listings()


def _http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=settings.http_timeout_seconds, follow_redirects=True)
