"""Typed, environment-driven configuration.

Values come from environment variables (and an optional, git-ignored ``.env``
file in the working directory). Phase 1 boots with no Supabase or Gemini
credentials; those fields are reserved for later phases and are optional.

Secrets are held as ``SecretStr`` so they never appear in ``repr()``, logs or
tracebacks by accident.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnv = Literal["development", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

# scheme://host[:port], without path, query or trailing slash (what browsers send in Origin)
_ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?$")
_LOCAL_HOSTS = ("localhost", "127.0.0.1")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "clinexus-backend"
    app_env: AppEnv = "development"
    app_version: str = "0.1.0"
    api_v1_prefix: str = "/api/v1"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    log_level: LogLevel = "INFO"

    # Reserved for later phases. Not required to boot Phase 1.
    supabase_url: AnyHttpUrl | None = None
    supabase_anon_key: SecretStr | None = None
    supabase_service_role_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    # Gemini model id for clinical extraction, e.g. as listed in Google AI Studio. Unset = extraction disabled.
    gemini_model: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    # Comma-separated models tried in order when the primary is rate limited (same key and project).
    gemini_fallback_models: str | None = Field(default=None, max_length=300, pattern=r"^[A-Za-z0-9._,\s-]+$")

    # Demo-only read API over the SYNTHETIC dataset (datasets/demo + datasets/demo_work). Off by default and
    # refused in production: it has no authentication, its role parameter only selects a role view.
    demo_mode: bool = False
    demo_data_dir: Path = Path(__file__).resolve().parents[3] / "datasets" / "demo"
    demo_work_dir: Path = Path(__file__).resolve().parents[3] / "datasets" / "demo_work"
    # Access log for the demo API (JSON lines). Default: <demo_work_dir>/audit/access_log.jsonl
    demo_audit_log: Path | None = None
    # Public demos: the most documents that can be added across all records in one hour (protects the model quota).
    demo_uploads_per_hour: int = Field(default=30, ge=0, le=1000)

    # Document text extraction (scanned pages: LiteParse + OCRia-nano; digital pages: PyMuPDF).
    ocr_provider: Literal["liteparse"] = "liteparse"
    ocr_backend: Literal["ocria-nano"] = "ocria-nano"
    # Installed model package version the adapter requires (recorded as provenance).
    ocr_model_version: str = "1.5.2"
    ocr_output_format: Literal["markdown", "text"] = "markdown"
    # Hard per-document OCR deadline; the LiteParse worker process is killed when exceeded.
    ocr_timeout_seconds: int = Field(default=120, ge=5, le=3600)
    # Model package directory (exported to LiteParse as LITEPARSE_MODEL_DIR). Unset = library default.
    ocr_model_dir: Path | None = None
    # A PDF page counts as digital only with at least this many non-whitespace text-layer characters.
    pdf_text_min_chars: int = Field(default=50, ge=1, le=10_000)
    extraction_max_file_bytes: int = Field(default=50 * 1024 * 1024, ge=1)
    extraction_max_pages: int = Field(default=300, ge=1, le=1000)

    @property
    def gemini_fallback_list(self) -> list[str]:
        return [m.strip() for m in (self.gemini_fallback_models or "").split(",") if m.strip()]

    # ------------------------------------------------------------------ validators
    @field_validator(
        "supabase_url",
        "supabase_anon_key",
        "supabase_service_role_key",
        "gemini_api_key",
        "ocr_model_dir",
        "gemini_model",
        "gemini_fallback_models",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        # `.env.example` ships `KEY=` placeholders; treat them as "not configured".
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _validate_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            if origin == "*" or "*" in origin:
                raise ValueError("CORS_ORIGINS must list explicit origins; wildcards are not allowed")
            if not _ORIGIN_RE.match(origin):
                raise ValueError(
                    f"invalid CORS origin {origin!r}: use scheme://host[:port] with no path or trailing slash"
                )
        # de-duplicate, keep order
        return list(dict.fromkeys(origins))

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_prefix(cls, prefix: str) -> str:
        if not re.fullmatch(r"(/[A-Za-z0-9_-]+)+", prefix):
            raise ValueError("API_V1_PREFIX must look like /api/v1 (leading slash, no trailing slash)")
        return prefix

    @field_validator("app_version", "ocr_model_version")
    @classmethod
    def _validate_version(cls, version: str) -> str:
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?", version):
            raise ValueError("versions must be semantic versions such as 0.1.0")
        return version

    @field_validator("ocr_model_dir")
    @classmethod
    def _absolute_model_dir(cls, value: Path | None) -> Path | None:
        # Relative values are resolved against the working directory (run from backend/).
        return value.expanduser().resolve() if value is not None else None

    @model_validator(mode="after")
    def _production_rules(self) -> "Settings":
        if self.app_env == "production":
            for origin in self.cors_origins:
                host = origin.split("://", 1)[1].split(":", 1)[0]
                if not origin.startswith("https://") or host in _LOCAL_HOSTS:
                    raise ValueError("production CORS_ORIGINS must be https and must not include localhost")
            if self.log_level == "DEBUG":
                raise ValueError("LOG_LEVEL=DEBUG is not allowed in production")
        if self.demo_mode and self.app_env in ("staging", "production"):
            raise ValueError("DEMO_MODE is only allowed in development and test")
        return self

    # ------------------------------------------------------------------ derived
    @property
    def docs_enabled(self) -> bool:
        """Interactive docs and the OpenAPI schema are served only outside staging/production."""
        return self.app_env in ("development", "test")

    def secret_values(self) -> list[str]:
        """Raw secret values currently configured, for log redaction only. Never log this."""
        secrets = (
            self.supabase_anon_key,
            self.supabase_service_role_key,
            self.gemini_api_key,
        )
        return [s.get_secret_value() for s in secrets if s is not None and s.get_secret_value()]


@lru_cache
def get_settings() -> Settings:
    """Process-wide settings, read once from the environment."""
    return Settings()
