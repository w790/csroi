from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient

from app.api.deps import get_session
from app.main import app


def test_search_returns_original_market_names_and_handles_typos() -> None:
    names = ["Prisma 2 Case", "Prisma Case", "Prisma Case Key", "Recoil Case"]
    names.append("AK-47 | Case Hardened (Factory New)")
    session = Mock(scalars=AsyncMock(return_value=names))
    app.dependency_overrides[get_session] = lambda: session
    try:
        client = TestClient(app)
        path = "/api/v1/items/search"
        result = client.get(path, params={"q": "prizma case", "limit": 1})
        assert result.status_code == 200
        assert len(result.json()) == 1
        assert result.json()[0]["market_hash_name"] == "Prisma Case"
        results = client.get(path, params={"q": "prizma case"}).json()
        assert all("Hardened" not in item["market_hash_name"] for item in results)
        assert (
            client.get(path, params={"q": "prisma"}).json()[0]["market_hash_name"] == "Prisma Case"
        )
        assert client.get(path, params={"q": "PRISMA CASE"}).json()[0]["score"] == 100
        assert client.get(path, params={"q": "zzzzzzzz"}).json() == []
        assert client.get(path, params={"q": "  "}).status_code == 422
    finally:
        app.dependency_overrides.pop(get_session)
