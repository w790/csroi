from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

SteamId = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,20}$")]
MarketName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


class SteamAsset(BaseModel):
    appid: Literal[730] = 730
    contextid: Literal["2"] = "2"
    assetid: SteamId
    classid: SteamId
    instanceid: SteamId
    amount: Annotated[int, Field(gt=0, le=1_000_000)]


class SteamDescription(BaseModel):
    classid: SteamId
    instanceid: SteamId
    market_hash_name: MarketName


class SteamInventory(BaseModel):
    success: Literal[1]
    total_inventory_count: Annotated[int, Field(ge=0, le=20_000)]
    more_items: bool = False
    assets: list[SteamAsset] = Field(default_factory=list, max_length=20_000)
    descriptions: list[SteamDescription] = Field(default_factory=list, max_length=20_000)

    @model_validator(mode="after")
    def validate_inventory(self) -> Self:
        if self.more_items or len(self.assets) != self.total_inventory_count:
            raise ValueError("Неполный инвентарь. Объедините все страницы Steam перед импортом.")
        if len({asset.assetid for asset in self.assets}) != len(self.assets):
            raise ValueError("В инвентаре повторяются assetid.")
        descriptions = {(entry.classid, entry.instanceid) for entry in self.descriptions}
        if len(descriptions) != len(self.descriptions):
            raise ValueError("В инвентаре повторяются описания одного варианта предмета.")
        if any((asset.classid, asset.instanceid) not in descriptions for asset in self.assets):
            raise ValueError("Для одного или нескольких предметов отсутствует описание.")
        return self


class InventoryPosition(BaseModel):
    market_hash_name: str
    quantity: int
    catalog_item_id: int | None
    unit_price: Decimal | None
    value: Decimal | None
    price_kind: Literal["sales_30d", "sales_90d", "listing"] | None


class InventoryValuation(BaseModel):
    currency: str
    price_source: str
    priced_value: Decimal
    total_quantity: int
    unpriced_quantity: int
    positions: list[InventoryPosition]


class InventoryOut(InventoryValuation):
    snapshot_id: int
    captured_at: datetime
