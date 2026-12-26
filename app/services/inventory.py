from collections import Counter
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.batching import chunks
from app.domain.constants import SOURCE_SKINPORT, WINDOW_30D, WINDOW_90D
from app.domain.pricing import choose_listing_price
from app.models.inventory import InventorySnapshot
from app.models.item import Item
from app.models.price import Price, PriceWindow
from app.repositories.prices import PriceRepository
from app.schemas.inventory import (
    InventoryOut,
    InventoryPosition,
    InventoryValuation,
    SteamInventory,
)


async def assess_inventory(
    payload: SteamInventory, session: AsyncSession, currency: str
) -> InventoryOut:
    quantities = collect_inventory_quantities(payload)
    names = sorted(quantities)
    catalog_ids = await load_catalog_ids(session, names)
    positions = await load_inventory_positions(session, names, quantities, catalog_ids, currency)
    valuation = build_inventory_valuation(currency, quantities, positions)
    return await save_inventory_snapshot(session, valuation)


def collect_inventory_quantities(payload: SteamInventory) -> Counter[str]:
    descriptions = {
        (entry.classid, entry.instanceid): entry.market_hash_name for entry in payload.descriptions
    }
    quantities: Counter[str] = Counter()
    for asset in payload.assets:
        quantities[descriptions[(asset.classid, asset.instanceid)]] += asset.amount
    return quantities


async def load_catalog_ids(session: AsyncSession, names: list[str]) -> dict[str, int]:
    catalog_ids: dict[str, int] = {}
    for batch in chunks(names, 1000):
        query = select(Item.market_hash_name, Item.id).where(Item.market_hash_name.in_(batch))
        catalog_ids.update(
            (name, item_id) for name, item_id in (await session.execute(query)).all()
        )
    return catalog_ids


async def load_inventory_positions(
    session: AsyncSession,
    names: list[str],
    quantities: Counter[str],
    catalog_ids: dict[str, int],
    currency: str,
) -> list[InventoryPosition]:
    prices = PriceRepository(session, cache_listings=True)
    listings = await prices.listings_for(names, SOURCE_SKINPORT, currency)
    windows = await prices.windows_for(names, SOURCE_SKINPORT, currency)
    return [
        _position(
            name,
            quantities[name],
            catalog_ids.get(name),
            listings.get(name),
            windows.get((name, WINDOW_30D)),
            windows.get((name, WINDOW_90D)),
        )
        for name in names
    ]


def build_inventory_valuation(
    currency: str, quantities: Counter[str], positions: list[InventoryPosition]
) -> InventoryValuation:
    return InventoryValuation(
        currency=currency,
        price_source=SOURCE_SKINPORT,
        priced_value=sum(
            (row.value for row in positions if row.value is not None), Decimal("0.00")
        ),
        total_quantity=quantities.total(),
        unpriced_quantity=sum(row.quantity for row in positions if row.unit_price is None),
        positions=positions,
    )


async def save_inventory_snapshot(
    session: AsyncSession, valuation: InventoryValuation
) -> InventoryOut:
    snapshot = InventorySnapshot(valuation=valuation.model_dump(mode="json"))
    session.add(snapshot)
    await session.flush()
    return InventoryOut(
        **valuation.model_dump(), snapshot_id=snapshot.id, captured_at=snapshot.captured_at
    )


def _position(
    name: str,
    quantity: int,
    catalog_id: int | None,
    listing: Price | None,
    sales_30d: PriceWindow | None,
    sales_90d: PriceWindow | None,
) -> InventoryPosition:
    row = InventoryPosition(
        market_hash_name=name,
        quantity=quantity,
        catalog_item_id=catalog_id,
        unit_price=None,
        value=None,
        price_kind=None,
    )
    if sales_30d is not None and sales_30d.median_price is not None:
        row.unit_price, row.price_kind = sales_30d.median_price, "sales_30d"
    elif sales_90d is not None and sales_90d.median_price is not None:
        row.unit_price, row.price_kind = sales_90d.median_price, "sales_90d"
    elif listing is not None:
        row.unit_price = choose_listing_price(
            listing.suggested_price, listing.median_price, listing.min_price
        )
        if row.unit_price is not None:
            row.price_kind = "listing"
    if row.unit_price is not None:
        row.value = row.unit_price * quantity
    return row
