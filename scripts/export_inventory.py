import argparse
import json
import re
from pathlib import Path

import httpx

from app.schemas.inventory import SteamInventory


def export_inventory(steam_id: str) -> SteamInventory:
    url = f"https://steamcommunity.com/inventory/{steam_id}/730/2"
    params: dict[str, str] = {"l": "english", "count": "2000"}
    assets = []
    descriptions = {}
    seen_cursors: set[str] = set()
    with httpx.Client(timeout=30) as client:
        while True:
            response = client.get(url, params=params)
            response.raise_for_status()
            page = response.json()
            if not isinstance(page, dict) or page.get("success") != 1:
                raise ValueError("Steam не вернул инвентарь.")
            assets.extend(page.get("assets", []))
            for entry in page.get("descriptions", []):
                descriptions[(entry["classid"], entry["instanceid"])] = entry
            if not page.get("more_items"):
                return SteamInventory.model_validate(
                    {
                        "success": 1,
                        "total_inventory_count": page["total_inventory_count"],
                        "assets": assets,
                        "descriptions": list(descriptions.values()),
                    }
                )
            cursor = str(page["last_assetid"])
            if cursor in seen_cursors or len(assets) >= 20_000:
                raise ValueError("Не удалось выгрузить полный инвентарь.")
            seen_cursors.add(cursor)
            params["start_assetid"] = cursor


def main() -> None:
    parser = argparse.ArgumentParser(description="Скачать публичный инвентарь CS2 из Steam.")
    parser.add_argument("steam_id", help="17-значный SteamID64")
    parser.add_argument("--out", type=Path, default=Path("inventory.json"))
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{17}", args.steam_id):
        parser.error("Укажите 17-значный SteamID64.")
    try:
        inventory = export_inventory(args.steam_id)
        with args.out.open("x", encoding="utf-8") as file:
            json.dump(inventory.model_dump(), file, ensure_ascii=False, indent=2)
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Не удалось сохранить инвентарь: {exc}\n")
    print(f"Сохранено в {args.out}")


if __name__ == "__main__":
    main()
