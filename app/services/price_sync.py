import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.sources import CollectorError, SkinportClient
from app.domain.constants import SOURCE_SKINPORT
from app.repositories.prices import PriceRepository

logger = logging.getLogger(__name__)


class PriceSyncError(Exception):
    pass


class PriceSyncService:
    def __init__(
        self,
        skinport: SkinportClient,
        repository: PriceRepository,
        currency_or_session: str | AsyncSession,
        currency: str | None = None,
    ) -> None:
        self._skinport = skinport
        self._repository = repository
        self._legacy_session = None if isinstance(currency_or_session, str) else currency_or_session
        resolved_currency = currency_or_session if isinstance(currency_or_session, str) else currency
        if resolved_currency is None:
            raise ValueError("currency is required")
        self._currency = resolved_currency

    async def sync(self) -> None:
        await self._save_listings_and_snapshot()
        if self._legacy_session is not None:
            await self._legacy_session.commit()
        await self._save_windows_if_available()

    async def _save_listings_and_snapshot(self) -> None:
        listings = await self._skinport.fetch_listings()
        if not listings:
            raise PriceSyncError("skinport вернул пустой список цен")
        updated_at = datetime.now(UTC)
        saved = await self._repository.upsert_listings(listings, updated_at)
        snapshots = await self._repository.capture_daily_snapshot(
            SOURCE_SKINPORT, self._currency, updated_at
        )
        logger.info("skinport listings=%s snapshots=%s", saved, snapshots)

    async def _save_windows_if_available(self) -> None:
        try:
            windows = await self._skinport.fetch_windows()
        except (CollectorError, httpx.HTTPError):
            logger.exception("skinport history skipped, listings and snapshot are already saved")
            return
        saved = await self._repository.upsert_windows(windows)
        if self._legacy_session is not None:
            await self._legacy_session.commit()
        logger.info("skinport windows=%s", saved)
