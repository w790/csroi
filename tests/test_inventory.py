from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.inventory import SteamInventory


def test_steam_inventory_rejects_partial_or_duplicate_assets() -> None:
    asset = {"assetid": "30", "classid": "10", "instanceid": "0", "amount": "2"}
    data: dict[str, Any] = {
        "success": 1,
        "total_inventory_count": 1,
        "assets": [asset],
        "descriptions": [{"classid": "10", "instanceid": "0", "market_hash_name": "Prisma Case"}],
    }

    assert SteamInventory.model_validate(data).assets[0].amount == 2
    with pytest.raises(ValidationError, match="Неполный"):
        SteamInventory.model_validate({**data, "more_items": 1})
    with pytest.raises(ValidationError, match="assetid"):
        SteamInventory.model_validate(
            {**data, "total_inventory_count": 2, "assets": [asset, asset]}
        )
