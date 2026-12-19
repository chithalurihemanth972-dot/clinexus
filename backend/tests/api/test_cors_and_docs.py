from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import ALLOWED_ORIGIN, make_settings


def _preflight(client: TestClient, origin: str):
    return client.options(
        "/api/v1/health",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )


def test_cors_allows_configured_origin(client: TestClient) -> None:
    response = _preflight(client, ALLOWED_ORIGIN)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"

    simple = client.get("/api/v1/health", headers={"Origin": ALLOWED_ORIGIN})
    assert simple.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert "x-request-id" in simple.headers["access-control-expose-headers"].lower()


def test_cors_rejects_unlisted_origin(client: TestClient) -> None:
    response = _preflight(client, "https://evil.example.test")
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers

    simple = client.get("/api/v1/health", headers={"Origin": "https://evil.example.test"})
    assert "access-control-allow-origin" not in simple.headers


def test_cors_never_wildcards(client: TestClient) -> None:
    for origin in (ALLOWED_ORIGIN, "https://evil.example.test"):
        response = client.get("/api/v1/health", headers={"Origin": origin})
        assert response.headers.get("access-control-allow-origin") != "*"


def test_cors_uses_the_configured_allowlist_not_a_default() -> None:
    other = "https://app.example.test"
    with TestClient(create_app(make_settings(cors_origins=[other]))) as client:
        assert _preflight(client, other).headers["access-control-allow-origin"] == other
        assert "access-control-allow-origin" not in _preflight(client, ALLOWED_ORIGIN).headers


def test_docs_and_openapi_available_in_development() -> None:
    with TestClient(create_app(make_settings(app_env="development"))) as client:
        assert client.get("/docs").status_code == 200
        schema = client.get("/openapi.json")
        assert schema.status_code == 200
        assert "/api/v1/health" in schema.json()["paths"]
        # only the health endpoint is live in Phase 1
        assert list(schema.json()["paths"]) == ["/api/v1/health"]


def test_docs_and_openapi_disabled_in_production() -> None:
    settings = make_settings(app_env="production", cors_origins=["https://app.example.test"])
    with TestClient(create_app(settings)) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/api/v1/health").status_code == 200
