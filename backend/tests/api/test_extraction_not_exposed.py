"""Extraction is a service, not an endpoint, until authentication and document storage exist."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_no_extraction_or_model_download_routes(client: TestClient) -> None:
    doc = "00000000-0000-4000-8000-000000000001"
    for method, path in (("POST", f"/api/v1/documents/{doc}/extract"),
                         ("POST", "/api/v1/ocr/models/pull"),
                         ("GET", f"/api/v1/documents/{doc}/extraction")):
        response = client.request(method, path)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"
