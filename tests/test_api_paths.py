from fastapi.testclient import TestClient

from app.main import app


def test_assignment_paths_match_versioned_api() -> None:
    client = TestClient(app)
    paths = client.get("/openapi.json").json()["paths"]
    for path, method in [("cases", "get"), ("deals", "get"), ("inventory", "post")]:
        short = paths[f"/api/{path}"][method]
        versioned = paths[f"/api/v1/{path}"][method]
        for field in ("parameters", "requestBody"):
            assert short.get(field) == versioned.get(field)
        assert short["responses"].keys() == versioned["responses"].keys()
        for status, response in short["responses"].items():
            other = versioned["responses"][status]
            schema = response["content"]["application/json"]["schema"]
            original = other["content"]["application/json"]["schema"]
            # FastAPI derives the response title from the route path.
            assert {**schema, "title": ""} == {**original, "title": ""}

    assert client.get("/api/cases?sort=unknown").status_code == 422
    assert client.get("/api/deals?sell_fee_pct=-1").status_code == 422
    assert client.post("/api/inventory", json={}).status_code == 422
