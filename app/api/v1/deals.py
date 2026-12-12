from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.config import settings
from app.domain.constants import SOURCE_DMARKET, SOURCE_SKINPORT, SOURCE_STEAM
from app.repositories.deals import deals_query

router = APIRouter(prefix="/deals", tags=["deals"])
CENT = Decimal("0.01")


class Marketplace(StrEnum):
    skinport = SOURCE_SKINPORT
    dmarket = SOURCE_DMARKET
    steam = SOURCE_STEAM


class DealOut(BaseModel):
    market_hash_name: str
    buy_price: Decimal
    sell_listing_price: Decimal
    estimated_proceeds: Decimal
    estimated_spread: Decimal
    estimated_roi_pct: Decimal
    buy_updated_at: datetime
    sell_updated_at: datetime


class DealsOut(BaseModel):
    buy_from: Marketplace
    sell_on: Marketplace
    currency: str
    sell_fee_pct: Decimal
    max_age_minutes: int
    deals: list[DealOut]


@router.get(
    "",
    summary="Сравнить цены лотов двух площадок",
    description=(
        "Показывает положительную разницу при продаже по цене самого дешёвого лота "
        "на второй площадке. Комиссию продажи задаёт вызывающий. "
        "Для Steam результат относится к Steam Wallet."
    ),
)
async def list_deals(
    session: Annotated[AsyncSession, Depends(get_session)],
    buy_from: Marketplace = Marketplace.skinport,
    sell_on: Marketplace = Marketplace.steam,
    sell_fee_pct: Annotated[Decimal, Query(ge=0, le=100, decimal_places=4)] = Decimal(0),
    max_age_minutes: Annotated[int, Query(ge=1, le=1440)] = 30,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> DealsOut:
    if buy_from == sell_on:
        raise HTTPException(status_code=422, detail="Выберите две разные площадки.")
    now = datetime.now(UTC)
    currency = settings.skinport_currency
    stmt = deals_query(
        buy_from=buy_from,
        sell_on=sell_on,
        currency=currency,
        sell_fee_pct=sell_fee_pct,
        since=now - timedelta(minutes=max_age_minutes),
        as_of=now,
        limit=limit,
    )
    deals = [
        DealOut(
            market_hash_name=name,
            buy_price=buy_price,
            sell_listing_price=sell_price,
            estimated_proceeds=proceeds.quantize(CENT),
            estimated_spread=spread.quantize(CENT),
            estimated_roi_pct=(spread * 100 / buy_price).quantize(CENT),
            buy_updated_at=buy_at,
            sell_updated_at=sell_at,
        )
        for name, buy_price, sell_price, buy_at, sell_at, proceeds, spread in (
            await session.execute(stmt)
        ).tuples()
        if buy_price is not None
        and sell_price is not None
        and proceeds is not None
        and spread is not None
    ]
    return DealsOut(
        buy_from=buy_from,
        sell_on=sell_on,
        currency=currency,
        sell_fee_pct=sell_fee_pct,
        max_age_minutes=max_age_minutes,
        deals=deals,
    )
