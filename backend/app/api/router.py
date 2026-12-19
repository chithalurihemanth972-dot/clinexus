"""Versioned API router.

Phase 1 exposes only the health endpoint. Clinical routes (patients, documents,
timeline) are deliberately NOT mounted: they stay unavailable until
authentication, authorization and persistence exist (Phase 1 prompt §7, §9).
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import health

api_router = APIRouter()
api_router.include_router(health.router)
