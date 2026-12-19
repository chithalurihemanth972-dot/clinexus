"""Error-format tests.

Phase 1 exposes no endpoint with a request body. To test validation handling,
these tests mount TEST-ONLY routes on an app instance created inside the test.
They are never part of the real application.
"""

from __future__ import annotations

import logging
import uuid

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.core.exceptions import AppError
from app.main import create_app
from tests.conftest import FAKE_SECRETS


class _SyntheticPayload(BaseModel):
    name: str = Field(min_length=1, max_length=20)
    count: int = Field(ge=0)


def _client_with_test_routes(settings) -> TestClient:
    app = create_app(settings)
    router = APIRouter()

    @router.post("/_test/echo")
    async def echo(payload: _SyntheticPayload) -> dict:
        return payload.model_dump()

    @router.get("/_test/crash")
    async def crash() -> dict:
        raise RuntimeError(f"internal failure with secret {FAKE_SECRETS['supabase_service_role_key']}")

    @router.get("/_test/app-error")
    async def app_error() -> dict:
        raise AppError("Synthetic conflict.", code="CONFLICT", status_code=409)

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


def _assert_error_envelope(response, status: int, code: str) -> dict:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    err = body["error"]
    assert err["code"] == code
    assert isinstance(err["message"], str) and err["message"]
    assert err["request_id"] == response.headers["x-request-id"]
    uuid.UUID(err["request_id"])
    return err


def test_unknown_route_returns_controlled_404(client: TestClient) -> None:
    err = _assert_error_envelope(client.get("/api/v1/does-not-exist"), 404, "NOT_FOUND")
    assert set(err) == {"code", "message", "request_id"}


def test_wrong_method_returns_405_with_allow_header(client: TestClient) -> None:
    response = client.post("/api/v1/health")
    _assert_error_envelope(response, 405, "METHOD_NOT_ALLOWED")
    assert "GET" in response.headers.get("allow", "")


def test_invalid_payload_uses_standard_validation_format(settings) -> None:
    client = _client_with_test_routes(settings)
    response = client.post("/_test/echo", json={"name": "", "count": -1, "unused": "x"})
    err = _assert_error_envelope(response, 422, "VALIDATION_ERROR")
    assert err["message"] == "The request is invalid."
    locs = {tuple(d["loc"]) for d in err["details"]}
    assert ("body", "name") in locs and ("body", "count") in locs
    for detail in err["details"]:
        assert set(detail) == {"loc", "msg", "type"}  # the submitted input is never echoed


def test_malformed_json_uses_standard_validation_format(settings) -> None:
    client = _client_with_test_routes(settings)
    response = client.post("/_test/echo", content=b"{not json", headers={"content-type": "application/json"})
    _assert_error_envelope(response, 422, "VALIDATION_ERROR")


def test_app_error_is_reported_with_its_code(settings) -> None:
    client = _client_with_test_routes(settings)
    err = _assert_error_envelope(client.get("/_test/app-error"), 409, "CONFLICT")
    assert err["message"] == "Synthetic conflict."


def test_unhandled_exception_hides_details_and_logs_redacted(secret_settings, capsys: pytest.CaptureFixture[str]) -> None:
    client = _client_with_test_routes(secret_settings)
    response = client.get("/_test/crash")
    err = _assert_error_envelope(response, 500, "INTERNAL_ERROR")
    assert err["message"] == "An unexpected error occurred."
    assert "Traceback" not in response.text and "RuntimeError" not in response.text
    for value in FAKE_SECRETS.values():
        assert value not in response.text

    logged = capsys.readouterr().out
    assert "unhandled exception" in logged  # diagnostics are kept server-side
    assert err["request_id"] in logged  # and correlated
    for value in FAKE_SECRETS.values():
        assert value not in logged  # with secrets redacted


def test_error_responses_never_contain_secrets(secret_settings) -> None:
    client = _client_with_test_routes(secret_settings)
    responses = [
        client.get("/api/v1/nope"),
        client.post("/api/v1/health"),
        client.post("/_test/echo", json={}),
        client.get("/_test/crash"),
    ]
    for response in responses:
        for value in FAKE_SECRETS.values():
            assert value not in response.text
            assert value not in str(response.headers)


def test_access_log_omits_query_string(settings, capsys: pytest.CaptureFixture[str]) -> None:
    with TestClient(create_app(settings)) as client:
        client.get("/api/v1/health?patient=SYNTHETIC-ID-123")
    logged = capsys.readouterr().out
    assert '"path": "/api/v1/health"' in logged
    assert "SYNTHETIC-ID-123" not in logged
