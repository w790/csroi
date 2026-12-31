from datetime import datetime
from decimal import Decimal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import aliased

from app.models.price import Price


def deals_query(
    *,
    buy_from: str,
    sell_on: str,
    currency: str,
    sell_fee_pct: Decimal,
    since: datetime,
    as_of: datetime,
    limit: int,
    positive_only: bool = True,
) -> Select[
    str, Decimal | None, Decimal | None, datetime, datetime, Decimal | None, Decimal | None
]:
    buy = aliased(Price)
    sell = aliased(Price)
    # A percentage of a price in dollars gives the fee in cents.
    fee = func.ceil(sell.min_price * sell_fee_pct) / Decimal(100)
    proceeds = (sell.min_price - fee).label("estimated_proceeds")
    spread = (proceeds - buy.min_price).label("estimated_spread")
    stmt = (
        select(
            buy.market_hash_name,
            buy.min_price.label("buy_price"),
            sell.min_price.label("sell_listing_price"),
            buy.updated_at.label("buy_updated_at"),
            sell.updated_at.label("sell_updated_at"),
            proceeds,
            spread,
        )
        .join(sell, buy.market_hash_name == sell.market_hash_name)
        .where(
            buy.source == buy_from,
            sell.source == sell_on,
            buy.currency == currency,
            sell.currency == currency,
            buy.min_price > 0,
            sell.min_price > 0,
            or_(buy.quantity > 0, buy.quantity.is_(None)),
            or_(sell.quantity > 0, sell.quantity.is_(None)),
            buy.updated_at.between(since, as_of),
            sell.updated_at.between(since, as_of),
        )
        .order_by(spread.desc(), buy.market_hash_name)
        .limit(limit)
    )
    return stmt.where(spread > 0) if positive_only else stmt
