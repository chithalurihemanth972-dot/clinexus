from __future__ import annotations

import json
import logging

from app.core.logging import REDACTED, JsonFormatter, Redactor, request_id_ctx


def _format(redactor: Redactor, msg: str, **extra: object) -> dict:
    record = logging.LogRecord("t", logging.ERROR, __file__, 1, msg, None, None)
    for k, v in extra.items():
        setattr(record, k, v)
    return json.loads(JsonFormatter(redactor).format(record))


def test_configured_secret_values_are_redacted() -> None:
    out = _format(Redactor(["my-configured-secret"]), "value=my-configured-secret end")
    assert "my-configured-secret" not in out["message"]
    assert REDACTED in out["message"]


def test_token_patterns_are_redacted() -> None:
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl"
    msg = (
        f"Authorization: Bearer abc.def-123 jwt={jwt} "
        "key=sb_secret_abcDEF123 pub=sb_publishable_xyz "
        "g=AIzaSyA1234567890abcdefghijklmnopqrstuv "
        "dsn=postgresql://clinexus_api.ref:p4ssw0rd@host:6543/postgres"
    )
    out = _format(Redactor(), msg)["message"]
    for leaked in ("abc.def-123", jwt, "sb_secret_abcDEF123", "sb_publishable_xyz", "AIzaSyA1234567890abcdefghijklmnopqrstuv", "p4ssw0rd"):
        assert leaked not in out
    assert "clinexus_api.ref:[REDACTED]@host" in out


def test_structured_fields_and_exceptions_are_redacted() -> None:
    redactor = Redactor(["field-secret-value"])
    try:
        raise RuntimeError("boom field-secret-value")
    except RuntimeError:
        import sys

        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())
    record.fields = {"note": "field-secret-value"}
    out = json.loads(JsonFormatter(redactor).format(record))
    assert "field-secret-value" not in json.dumps(out)


def test_request_id_from_context() -> None:
    token = request_id_ctx.set("req-12345678")
    try:
        out = _format(Redactor(), "hello")
    finally:
        request_id_ctx.reset(token)
    assert out["request_id"] == "req-12345678"
    assert set(out) >= {"ts", "level", "logger", "message", "request_id"}
