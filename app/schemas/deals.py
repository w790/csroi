from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class DealOut(BaseModel):
    market_hash_name: str
    buy_price: Decimal
    sell_listing_price: Decimal
    estimated_proceeds: Decimal
    estimated_spread: Decimal
    estimated_roi_pct: Decimal
    buy_updated_at: datetime
    sell_updated_at: datetime
