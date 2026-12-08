from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.alert import CaseAlert
from app.repositories.catalog import CatalogRepository
from app.repositories.prices import PriceRepository
from app.services.case_query import CaseQueryService, CaseView

PRICE_MAX_AGE = timedelta(minutes=30)


def alert_text(alert: CaseAlert, case: CaseView, now: datetime) -> str | None:
    updated_at = case.prices_updated_at
    if updated_at is None or not now - PRICE_MAX_AGE <= updated_at <= now:
        return None
    if alert.metric == "price":
        price = case.case_price
        if price is not None and price <= alert.threshold:
            return f"{case.name}: цена ${price:.2f} достигла порога ${alert.threshold:.2f}."
    elif case.unboxing_roi is not None:
        roi_pct = case.unboxing_roi * 100
        if roi_pct >= alert.threshold:
            return f"{case.name}: ROI открытия {roi_pct:.2f}% достиг порога {alert.threshold:.2f}%."
    return None


async def deliver_alerts(send: Callable[[int, str], Awaitable[bool]]) -> None:
    async with SessionLocal() as session:
        pending = (await session.execute(select(CaseAlert.id, CaseAlert.case_id))).all()
        if not pending:
            return
        query = CaseQueryService(
            CatalogRepository(session),
            PriceRepository(session),
            currency=settings.skinport_currency,
            key_price=settings.key_price_usd,
        )
        cases = {case.id: case for case in await query.list_cases()}
    for alert_id, case_id in pending:
        case = cases.get(case_id)
        if case is None:
            continue
        async with SessionLocal() as session:
            alert = await session.get(CaseAlert, alert_id, with_for_update={"skip_locked": True})
            if (
                alert is not None
                and (text := alert_text(alert, case, datetime.now(UTC)))
                and await send(alert.chat_id, text)
            ):
                await session.delete(alert)
                await session.commit()


def threshold_text(metric: str, threshold: Decimal) -> str:
    if metric == "price":
        return f"цена ≤ ${threshold:.2f}"
    return f"ROI открытия ≥ {threshold:.2f}%"
