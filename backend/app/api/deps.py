"""Shared FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from app.core.config import Settings


def get_app_settings(request: Request) -> Settings:
    """The Settings instance this app was created with (see app.main.create_app)."""
    return request.app.state.settings
