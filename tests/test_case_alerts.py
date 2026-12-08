from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.jobs.telegram import _parse_watch
from app.models.alert import CaseAlert
from app.services.case_alerts import alert_text
from app.services.case_query import CaseView

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)
CASE = CaseView(
    id=1,
    name="Test Case",
    image_url=None,
    market_hash_name="Test Case",
    crate_type="Case",
    case_price=Decimal("2.50"),
    key_price=Decimal("2.49"),
    expected_value=None,
    unboxing_roi=Decimal("-0.45"),
    roi_7d=None,
    roi_30d=None,
    roi_60d=None,
    roi_90d=None,
    odds_valid=True,
    missing_prices=0,
    prices_updated_at=NOW,
    drops=(),
)


def test_alert_thresholds_and_stale_price() -> None:
    price = CaseAlert(metric="price", threshold=Decimal("2.50"))
    roi = CaseAlert(metric="roi", threshold=Decimal("-45"))
    assert "$2.50" in (alert_text(price, CASE, NOW) or "")
    assert "-45.00%" in (alert_text(roi, CASE, NOW) or "")
    assert alert_text(price, CASE, NOW + timedelta(minutes=31)) is None
    assert alert_text(roi, replace(CASE, unboxing_roi=Decimal("-0.46")), NOW) is None


def test_watch_parses_percent_and_rejects_nonfinite_or_excess_precision() -> None:
    assert _parse_watch("277 roi -45,25") == (277, "roi", Decimal("-45.25"))
    for args in ("0 price 2", "277 price 0", "277 price 1.001", "277 roi NaN", "277 roi -101"):
        with pytest.raises(ValueError):
            _parse_watch(args)
