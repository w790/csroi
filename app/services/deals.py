from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from app.schemas.deals import DealOut


def map_deals(
    rows: Iterable[
        tuple[
            str, Decimal | None, Decimal | None, datetime, datetime, Decimal | None, Decimal | None
        ]
    ],
) -> list[DealOut]:
    deals: list[DealOut] = []
    for name, buy_price, sell_price, buy_at, sell_at, proceeds, spread in rows:
        if buy_price is None or sell_price is None or proceeds is None or spread is None:
            continue
        if spread <= 0:
            continue
        deals.append(
            DealOut(
                market_hash_name=name,
                buy_price=buy_price,
                sell_listing_price=sell_price,
                estimated_proceeds=proceeds.quantize(Decimal("0.01")),
                estimated_spread=spread.quantize(Decimal("0.01")),
                estimated_roi_pct=(spread * 100 / buy_price).quantize(Decimal("0.01")),
                buy_updated_at=buy_at,
                sell_updated_at=sell_at,
            )
        )
    return deals
