from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_session
from app.main import app

PATH = "/api/v1/items/investing-roi"


def test_investing_roi_reports_exact_baselines(monkeypatch: pytest.MonkeyPatch) -> None:
    name = "Prisma Case"
    rows = Mock()
    rows.all.return_value = [
        (name, date(2026, 3, 31), Decimal("12")),
        (name, date(2026, 3, 1), Decimal("10")),
        (name, date(2026, 1, 30), Decimal("15")),
        (name, date(2025, 12, 31), Decimal("8")),
    ]
    session = Mock(execute=AsyncMock(return_value=rows))
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
    client = TestClient(app)
    params = {"market_hash_name": name, "as_of": "2026-03-31"}
    response = client.get(PATH, params=params)
    assert response.status_code == 200
    data = response.json()
    assert data["snapshot_price"] == 12
    assert [data["roi_30d"], data["roi_60d"], data["roi_90d"]] == [0.2, -0.2, 0.5]
    assert data["baselines"] == [
        {"days": 30, "captured_on": "2026-03-01", "price": 10},
        {"days": 60, "captured_on": "2026-01-30", "price": 15},
        {"days": 90, "captured_on": "2025-12-31", "price": 8},
    ]

    rows.all.return_value = [
        (name, date(2026, 3, 31), Decimal("12")),
        (name, date(2026, 3, 2), Decimal("9")),
        (name, date(2026, 1, 30), Decimal("0")),
    ]
    partial = client.get(PATH, params=params).json()
    assert partial["roi_30d"] is None and partial["baselines"][0]["price"] is None
    assert partial["roi_60d"] is None and partial["baselines"][1]["price"] == 0
    assert partial["roi_90d"] is None


@pytest.mark.parametrize("as_of", ["0001-01-01", "9999-12-31", "2026-02-29"])
def test_rejects_invalid_roi_dates(as_of: str) -> None:
    params = {"market_hash_name": "Prisma Case", "as_of": as_of}
    assert TestClient(app).get(PATH, params=params).status_code == 422
