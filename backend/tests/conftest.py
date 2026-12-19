"""Shared test fixtures. Synthetic values only; no real patient data or credentials."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

ALLOWED_ORIGIN = "http://localhost:5173"

# Obviously fake, but realistic in shape, so the redaction patterns are exercised too.
FAKE_SECRETS = {
    "supabase_anon_key": "sb_publishable_FAKEtestvalue000000000000",
    "supabase_service_role_key": "sb_secret_FAKEtestvalue1111111111111111",
    "gemini_api_key": "AIzaFAKEtestvalue22222222222222222222222",
}


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "cors_origins": [ALLOWED_ORIGIN],
        "log_level": "INFO",
    }
    values.update(overrides)
    # _env_file=None: tests never read a developer's local .env
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def secret_settings() -> Settings:
    return make_settings(**FAKE_SECRETS)


@pytest.fixture
def app_factory() -> Callable[[Settings], FastAPI]:
    return create_app


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c
