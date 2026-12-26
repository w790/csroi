from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.config import settings
from app.domain.constants import SOURCE_SKINPORT
from app.repositories.prices import PriceRepository
from app.services.investing import load_investing_prices
from app.services.item_search import search_names

router = APIRouter(prefix="/items", tags=["items"])


class ItemMatchOut(BaseModel):
    market_hash_name: str
    score: float


@router.get(
    "/search",
    summary="Поиск по рыночным названиям Skinport с учётом опечаток",
    description="score — сходство названий от 0 до 100. Для investing-roi используйте market_hash_name.",
)
async def search_items(
    q: Annotated[str, Query(min_length=2, max_length=128, pattern=r"\w.*\w")],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[ItemMatchOut]:
    names = await PriceRepository(session).listing_names(
        SOURCE_SKINPORT, settings.skinport_currency
    )
    matches = await run_in_threadpool(search_names, q, names, limit)
    return [ItemMatchOut(market_hash_name=name, score=score) for name, score in matches]


class ItemInvestingOut(BaseModel):
    market_hash_name: str
    currency: str
    price_source: str
    as_of: date
    snapshot_price: float | None
    roi_30d: float | None
    roi_60d: float | None
    roi_90d: float | None


@router.get("/investing-roi")
async def get_investing_roi(
    market_hash_name: Annotated[str, Query(min_length=1, max_length=512, pattern=r"[^\s]")],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ItemInvestingOut:
    name = market_hash_name.strip()
    currency = settings.skinport_currency
    prices = await load_investing_prices(PriceRepository(session), [name], currency)
    current_price = prices.price(name)
    returns = [prices.roi(name, days) for days in (30, 60, 90)]
    roi_30d, roi_60d, roi_90d = [
        round(float(value), 8) if value is not None else None for value in returns
    ]
    return ItemInvestingOut(
        market_hash_name=name,
        currency=currency,
        price_source=SOURCE_SKINPORT,
        as_of=prices.as_of,
        snapshot_price=float(current_price) if current_price is not None else None,
        roi_30d=roi_30d,
        roi_60d=roi_60d,
        roi_90d=roi_90d,
    )
