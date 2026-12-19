from __future__ import annotations

import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import FAKE_SECRETS


def test_app_factory_builds_and_starts(settings) -> None:
    app = create_app(settings)
    assert isinstance(app, FastAPI)
    with TestClient(app) as client:  # runs the lifespan (startup + shutdown)
        assert client.get("/api/v1/health").status_code == 200


def test_health_returns_exact_schema(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"status": "ok", "service": "clinexus-backend", "version": "0.1.0"}


def test_health_sets_request_id_and_security_headers(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    uuid.UUID(response.headers["x-request-id"])  # generated, valid UUID
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


def test_valid_incoming_request_id_is_kept_invalid_is_replaced(client: TestClient) -> None:
    assert client.get("/api/v1/health", headers={"X-Request-ID": "frontend-abc12345"}).headers["x-request-id"] == "frontend-abc12345"
    injected = client.get("/api/v1/health", headers={"X-Request-ID": "bad id\nwith newline"}).headers["x-request-id"]
    uuid.UUID(injected)


def test_health_never_exposes_secrets_or_environment(secret_settings) -> None:
    with TestClient(create_app(secret_settings)) as client:
        response = client.get("/api/v1/health")
    body = response.text
    assert response.status_code == 200
    for value in FAKE_SECRETS.values():
        assert value not in body
        assert value not in str(response.headers)
    for word in ("supabase", "gemini", "test", "env", "host"):
        assert word not in body.lower()


def test_builtin_telemetry_is_disabled_even_if_env_requests_it(settings, monkeypatch) -> None:
    # FastAPI's OpenTelemetry could capture bodies/exceptions (PHI); it must stay off.
    monkeypatch.setenv("FASTAPI_OTEL_AUTO_CONFIGURE", "true")
    app = create_app(settings)
    config = app._telemetry  # FastAPI internal; asserted deliberately as a safety check
    assert not any(config[k] for k in ("tracing", "metrics", "logs", "operation_spans", "auto_configure"))
    assert app._native_telemetry.enabled() is False
