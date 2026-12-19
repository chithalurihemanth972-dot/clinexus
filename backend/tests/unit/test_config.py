from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from tests.conftest import FAKE_SECRETS, make_settings


def test_boots_without_supabase_or_gemini_credentials() -> None:
    s = make_settings()
    assert s.supabase_url is None
    assert s.supabase_anon_key is None
    assert s.supabase_service_role_key is None
    assert s.gemini_api_key is None
    assert s.secret_values() == []


def test_reads_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "clinexus-backend-env")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_VERSION", "1.2.3")
    monkeypatch.setenv("API_V1_PREFIX", "/api/v1")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, https://app.example.test")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.app_name == "clinexus-backend-env"
    assert s.app_version == "1.2.3"
    assert s.cors_origins == ["http://localhost:5173", "https://app.example.test"]
    assert s.log_level == "WARNING"


def test_blank_reserved_values_are_treated_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(name, "")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.supabase_url is None and s.gemini_api_key is None


@pytest.mark.parametrize("origins", ["*", "http://*.example.test", "http://localhost:5173/", "localhost:5173", "http://x.test/path"])
def test_rejects_wildcard_or_malformed_cors_origins(origins: str) -> None:
    with pytest.raises(ValidationError):
        make_settings(cors_origins=origins)


def test_production_requires_https_non_local_origins() -> None:
    with pytest.raises(ValidationError):
        make_settings(app_env="production", cors_origins=["http://localhost:5173"])
    with pytest.raises(ValidationError):
        make_settings(app_env="production", cors_origins=["http://app.example.test"])
    s = make_settings(app_env="production", cors_origins=["https://app.example.test"])
    assert s.docs_enabled is False


def test_production_rejects_debug_logging() -> None:
    with pytest.raises(ValidationError):
        make_settings(app_env="production", cors_origins=["https://app.example.test"], log_level="DEBUG")


def test_docs_only_in_development_and_test() -> None:
    assert make_settings(app_env="development").docs_enabled
    assert make_settings(app_env="test").docs_enabled
    assert not make_settings(app_env="staging").docs_enabled


@pytest.mark.parametrize("prefix", ["api/v1", "/api/v1/", "/api v1"])
def test_rejects_bad_api_prefix(prefix: str) -> None:
    with pytest.raises(ValidationError):
        make_settings(api_v1_prefix=prefix)


def test_secrets_are_masked_in_repr_and_dump() -> None:
    s = make_settings(**FAKE_SECRETS)
    text = repr(s) + str(s.model_dump())
    for value in FAKE_SECRETS.values():
        assert value not in text
    assert sorted(s.secret_values()) == sorted(FAKE_SECRETS.values())
