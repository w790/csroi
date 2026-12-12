import argparse
import logging
import time
from pathlib import Path

import gspread
import httpx
from pydantic import TypeAdapter

from app.api.v1.deals import DealsOut, Marketplace
from app.schemas.case import CaseSummaryOut

logger = logging.getLogger(__name__)
CREDENTIALS_FILE = Path(".secrets/google-sheets.json")
SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
CASE_LIST = TypeAdapter(list[CaseSummaryOut])

type Cell = str | int | float | None
type Rows = list[list[Cell]]


def _percent(ratio: float | None) -> float | None:
    return round(ratio * 100, 6) if ratio is not None else None


def fetch_rows(
    api: httpx.Client, buy_from: str, sell_on: str, sell_fee_pct: str
) -> dict[str, Rows]:
    cases_response = api.get("/api/v1/cases")
    cases_response.raise_for_status()
    cases = CASE_LIST.validate_json(cases_response.content)
    if not cases:
        raise ValueError("Каталог кейсов пуст. Дождитесь его загрузки воркером.")

    deals_response = api.get(
        "/api/v1/deals",
        params={
            "buy_from": buy_from,
            "sell_on": sell_on,
            "sell_fee_pct": sell_fee_pct,
            "limit": 100,
        },
    )
    deals_response.raise_for_status()
    deals = DealsOut.model_validate_json(deals_response.content)
    cases_rows: Rows = [
        [
            "Кейс",
            "Цена кейса, USD",
            "Цена ключа, USD",
            "Ожидаемая стоимость дропа, USD",
            "ROI открытия, %",
            "ROI 7 дней, %",
            "ROI 30 дней, %",
            "ROI 60 дней, %",
            "ROI 90 дней, %",
            "Цены обновлены",
            "Допущения",
        ]
    ]
    for case in cases:
        cases_rows.append(
            [
                case.market_hash_name,
                case.case_price,
                case.key_price,
                case.expected_value,
                _percent(case.unboxing_roi),
                _percent(case.roi_7d),
                _percent(case.roi_30d),
                _percent(case.roi_60d),
                _percent(case.roi_90d),
                case.prices_updated_at.isoformat() if case.prices_updated_at else None,
                case.assumptions,
            ]
        )
    deals_rows: Rows = [
        [
            "Предмет",
            "Покупка",
            "Продажа",
            "Валюта",
            "Комиссия продажи, %",
            "Цена покупки",
            "Цена выставления",
            "После комиссии",
            "Расчётная прибыль",
            "Расчётный ROI, %",
            "Котировка покупки",
            "Котировка продажи",
        ]
    ]
    for deal in deals.deals:
        deals_rows.append(
            [
                deal.market_hash_name,
                deals.buy_from,
                deals.sell_on,
                deals.currency,
                float(deals.sell_fee_pct),
                float(deal.buy_price),
                float(deal.sell_listing_price),
                float(deal.estimated_proceeds),
                float(deal.estimated_spread),
                float(deal.estimated_roi_pct),
                deal.buy_updated_at.isoformat(),
                deal.sell_updated_at.isoformat(),
            ]
        )
    return {"CSROI Cases": cases_rows, "CSROI Deals": deals_rows}


def _cell(value: Cell) -> dict[str, dict[str, str | int | float]]:
    if value is None:
        return {}
    key = "stringValue" if isinstance(value, str) else "numberValue"
    return {"userEnteredValue": {key: value}}


def write_rows(spreadsheet: gspread.Spreadsheet, tables: dict[str, Rows]) -> None:
    requests = []
    for title, rows in tables.items():
        width = len(rows[0])
        try:
            sheet = spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            sheet = spreadsheet.add_worksheet(title, rows=len(rows), cols=width)
        if sheet.row_count < len(rows) or sheet.col_count < width:
            sheet.resize(rows=max(sheet.row_count, len(rows)), cols=max(sheet.col_count, width))
        requests.append(
            {
                "updateCells": {
                    "range": {"sheetId": sheet.id, "startColumnIndex": 0, "endColumnIndex": width},
                    "rows": [{"values": [_cell(value) for value in row]} for row in rows],
                    "fields": "userEnteredValue",
                }
            }
        )
    spreadsheet.batch_update({"requests": requests})


def main() -> None:
    parser = argparse.ArgumentParser(description="Экспорт аналитики CSROI в Google Sheets")
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--spreadsheet-id")
    parser.add_argument("--buy-from", choices=list(Marketplace), default=Marketplace.skinport)
    parser.add_argument("--sell-on", choices=list(Marketplace), default=Marketplace.dmarket)
    parser.add_argument("--sell-fee-pct", default="0")
    parser.add_argument("--watch-minutes", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and not args.spreadsheet_id:
        parser.error("--spreadsheet-id обязателен для записи")
    if args.buy_from == args.sell_on:
        parser.error("выберите разные площадки покупки и продажи")
    if args.watch_minutes is not None and args.watch_minutes < 1:
        parser.error("--watch-minutes должен быть положительным")
    if not args.dry_run and not CREDENTIALS_FILE.is_file():
        parser.error(f"ключ сервисного аккаунта не найден в {CREDENTIALS_FILE}")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    with httpx.Client(base_url=args.api_url, timeout=30) as api:
        google = None
        if not args.dry_run:
            google = gspread.service_account(filename=CREDENTIALS_FILE, scopes=[SHEETS_SCOPE])
            google.set_timeout(30)
        while True:
            try:
                tables = fetch_rows(api, args.buy_from, args.sell_on, args.sell_fee_pct)
                if google is not None:
                    write_rows(google.open_by_key(args.spreadsheet_id), tables)
                counts = ", ".join(f"{name} — {len(rows) - 1}" for name, rows in tables.items())
                logger.info(
                    "%s: %s", "Готово к экспорту" if args.dry_run else "Экспортировано", counts
                )
            except (httpx.HTTPError, gspread.GSpreadException, ValueError):
                if args.watch_minutes is None:
                    raise
                logger.exception("Ошибка экспорта, повторим при следующем запуске.")
            if args.watch_minutes is None:
                return
            time.sleep(args.watch_minutes * 60)


if __name__ == "__main__":
    main()
