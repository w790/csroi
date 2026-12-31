from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.main import app
from app.models.price import Price
from app.repositories.deals import deals_query


def test_deals_join_exact_fresh_quotes_and_filter_after_fee() -> None:
    now = datetime(2026, 12, 8, 12, tzinfo=UTC)
    engine = create_engine("sqlite://")
    Price.metadata.tables["prices"].create(engine)
    with Session(engine) as session:
        for name, source, amount, age, currency, quantity in [
            ("Case A", "skinport", "80.00", 0, "USD", 1),
            ("Case A", "steam", "100.01", 0, "USD", 1),
            ("Case B", "skinport", "95.00", 0, "USD", 1),
            ("Case B", "steam", "100.00", 0, "USD", 1),
            ("Case C", "skinport", "80.00", 31, "USD", 1),
            ("Case C", "steam", "130.00", 0, "USD", 1),
            ("Case D", "skinport", "80.00", 0, "EUR", 1),
            ("Case D", "steam", "130.00", 0, "USD", 1),
            ("Case E", "skinport", "80.00", 0, "USD", 0),
            ("Case E", "steam", "130.00", 0, "USD", 1),
            ("Skin (Field-Tested)", "skinport", "80.00", 0, "USD", 1),
            ("Skin (Factory New)", "steam", "130.00", 0, "USD", 1),
        ]:
            session.add(
                Price(
                    market_hash_name=name,
                    source=source,
                    currency=currency,
                    min_price=Decimal(amount),
                    quantity=quantity,
                    updated_at=now - timedelta(minutes=age),
                )
            )
        result = session.execute(
            deals_query(
                buy_from="skinport",
                sell_on="steam",
                currency="USD",
                sell_fee_pct=Decimal(10),
                since=now - timedelta(minutes=30),
                as_of=now,
                limit=25,
            )
        ).one()
        assert result.market_hash_name == "Case A"
        assert result.estimated_proceeds == Decimal("90.00")
        assert result.estimated_spread == Decimal("10.00")
    engine.dispose()


def test_deals_response_returns_roi_after_sale_fee() -> None:
    now = datetime.now(UTC)
    session = Mock(execute=AsyncMock(return_value=Mock()))
    session.execute.return_value.tuples.return_value.all.return_value = [
        ("Case A", Decimal("80"), Decimal("100.01"), now, now, Decimal("90"), Decimal("10"))
    ]
    app.dependency_overrides[get_session] = lambda: session
    try:
        response = TestClient(app).get("/api/v1/deals?sell_on=dmarket&sell_fee_pct=10")
    finally:
        app.dependency_overrides.pop(get_session)
    assert response.status_code == 200
    assert response.json()["deals"][0]["estimated_roi_pct"] == "12.50"
    assert response.json()["empty_reason"] is None


def test_empty_deals_distinguish_missing_quotes_from_unprofitable_pairs() -> None:
    now = datetime.now(UTC)
    session = Mock(execute=AsyncMock(return_value=Mock()))
    result = session.execute.return_value.tuples.return_value.all
    app.dependency_overrides[get_session] = lambda: session
    try:
        with patch("app.api.v1.deals.steam_retry_after_seconds", return_value=650):
            client = TestClient(app)
            result.return_value = []
            missing = client.get("/api/deals").json()
            assert missing["empty_reason"] == "no_comparable_quotes"
            assert missing["steam_retry_after_seconds"] == 650
            result.return_value = [
                ("Case", Decimal("10"), Decimal("9"), now, now, Decimal("9"), Decimal("-1"))
            ]
            loss = client.get("/api/deals?sell_on=dmarket").json()
            assert loss["deals"] == []
            assert loss["empty_reason"] == "no_positive_spread"
            assert loss["steam_retry_after_seconds"] is None
    finally:
        app.dependency_overrides.pop(get_session)
