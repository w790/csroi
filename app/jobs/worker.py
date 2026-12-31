import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.cache.steam_limit import STEAM_REQUEST_INTERVAL_SECONDS
from app.core.config import settings
from app.core.logging import setup_logging
from app.jobs.tasks import (
    run_catalog_sync,
    run_dmarket_sync,
    run_price_sync,
    run_steam_sync,
)

logger = logging.getLogger(__name__)
MISFIRE_GRACE_SECONDS = 300


def create_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(
        timezone="UTC",
        job_defaults={"misfire_grace_time": MISFIRE_GRACE_SECONDS},
    )
    scheduler.add_job(
        _log_failures(run_price_sync),
        "interval",
        minutes=settings.price_refresh_minutes,
        next_run_time=datetime.now(UTC),
        id="sync_prices",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _log_failures(run_catalog_sync),
        "cron",
        hour=3,
        minute=10,
        id="sync_catalog",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _log_failures(run_catalog_sync),
        "date",
        run_date=datetime.now(UTC),
        id="sync_catalog_on_start",
        replace_existing=True,
    )
    if settings.dmarket_api_key and settings.dmarket_secret_key:
        scheduler.add_job(
            _log_failures(run_dmarket_sync),
            "interval",
            minutes=settings.dmarket_refresh_minutes,
            next_run_time=datetime.now(UTC),
            id="sync_dmarket",
            max_instances=1,
            coalesce=True,
        )
    elif settings.dmarket_api_key or settings.dmarket_secret_key:
        logger.warning("DMarket: задайте оба ключа для запуска сбора.")
    if settings.steam_prices_enabled:
        scheduler.add_job(
            _log_failures(run_steam_sync),
            "interval",
            seconds=STEAM_REQUEST_INTERVAL_SECONDS,
            next_run_time=datetime.now(UTC),
            id="sync_steam",
            max_instances=1,
            coalesce=True,
        )
    return scheduler


def _log_failures(func: Callable[[], Awaitable[object]]) -> Callable[[], Awaitable[None]]:
    async def wrapper() -> None:
        try:
            await func()
        except Exception:
            logger.exception("job %s failed", func.__name__)

    return wrapper


async def _main() -> None:
    setup_logging()
    scheduler = create_scheduler()
    scheduler.start()
    logger.info(
        "worker started, prices every %s min, catalog daily at 03:10 UTC",
        settings.price_refresh_minutes,
    )
    try:
        await asyncio.Event().wait()
    finally:
        scheduler.shutdown(wait=False)


if __name__ == "__main__":
    asyncio.run(_main())
