from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.deps import get_session
from app.main import app
from app.models.inventory import InventorySnapshot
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


@pytest.mark.parametrize("path", ["/api/inventory/upload", "/api/v1/inventory/upload"])
def test_upload_validates_before_saving_one_snapshot(
    path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def assign_id(snapshot: InventorySnapshot) -> None:
        snapshot.id = 7
        snapshot.captured_at = datetime.now(UTC)

    session = Mock(add=Mock(side_effect=assign_id), flush=AsyncMock(), commit=AsyncMock())
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
    client = TestClient(app)
    for data in (b"bad json", b'{"success":1,"total_inventory_count":1}'):
        assert client.post(path, files={"file": ("inventory.json", data)}).status_code == 422
    session.add.assert_not_called()
    session.commit.assert_not_awaited()

    data = b'\xef\xbb\xbf{"success":1,"total_inventory_count":0}'
    response = client.post(path, files={"file": ("inventory.json", data)})
    assert response.status_code == 201
    assert response.json()["snapshot_id"] == 7
    session.commit.assert_awaited_once()
    monkeypatch.setattr("app.api.v1.inventory.MAX_UPLOAD_BYTES", 10)
    assert client.post(path, files={"file": ("inventory.json", data)}).status_code == 413
    session.add.assert_called_once()
