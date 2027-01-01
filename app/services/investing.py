from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.domain.constants import SOURCE_SKINPORT
from app.domain.pricing import investing_roi
from app.repositories.prices import PriceRepository

PERIODS = (7, 30, 60, 90)


@dataclass(frozen=True)
class InvestingPrices:
    as_of: date
    prices: dict[tuple[str, date], Decimal]

    def price(self, name: str, days_ago: int = 0) -> Decimal | None:
        return self.prices.get((name, self.as_of - timedelta(days=days_ago)))

    def roi(self, name: str, days: int) -> Decimal | None:
        return investing_roi(self.price(name), self.price(name, days))


async def load_investing_prices(
    repository: PriceRepository, names: list[str], currency: str, *, as_of: date | None = None
) -> InvestingPrices:
    end_date = as_of or datetime.now(UTC).date()
    dates = [end_date - timedelta(days=days) for days in (0, *PERIODS)]
    prices = await repository.snapshots_on_dates(names, SOURCE_SKINPORT, currency, dates)
    return InvestingPrices(end_date, prices)
