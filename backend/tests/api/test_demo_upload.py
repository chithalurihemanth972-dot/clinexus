"""Adding documents in demo mode: validation, ids, progress. The slow pipeline is replaced by a no-op here."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.ingest import Ingest
from tests.conftest import make_settings

DATA_READY = (Settings(_env_file=None).demo_data_dir / "patients.json").is_file()  # type: ignore[call-arg]
pytestmark = pytest.mark.skipif(not DATA_READY, reason="demo dataset not generated")
URL = "/api/v1/demo/patients/CLX-P01/uploads"


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(Ingest, "_run", lambda self, entry: None)  # no OCR or model in unit tests
    return TestClient(create_app(make_settings(demo_mode=True, demo_work_dir=tmp_path / "work", demo_audit_log=tmp_path / "audit.jsonl")))


def _pdf() -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Test report")
    return doc.tobytes()


def _post(c: TestClient, name: str, data: bytes, ack: bool = True, role: str = "doctor"):
    return c.post(URL, params={"filename": name, "synthetic_ack": str(ack).lower(), "role": role}, content=data)


def test_confirmation_is_required(demo: TestClient) -> None:
    assert _post(demo, "a.pdf", _pdf(), ack=False).status_code == 400


def test_only_real_pdf_jpg_png_are_accepted(demo: TestClient) -> None:
    assert _post(demo, "a.exe", b"MZ....").status_code == 415
    assert _post(demo, "a.pdf", b"not a pdf").status_code == 415  # content must match the extension
    assert _post(demo, "a.jpg", b"").status_code == 400
    assert _post(demo, "a.png", b"\x89PNG\r\n\x1a\n" + b"0" * 10).status_code == 202


def test_unknown_patient_and_size_limit(demo: TestClient) -> None:
    assert demo.post("/api/v1/demo/patients/CLX-P99/uploads", params={"filename": "a.pdf", "synthetic_ack": "true"}, content=_pdf()).status_code == 404
    assert _post(demo, "big.pdf", b"%PDF" + b"0" * (16 * 1024 * 1024)).status_code == 413


def test_documents_get_new_numbers_and_show_progress_and_are_logged(demo: TestClient) -> None:
    a, b = _post(demo, "a.pdf", _pdf()).json(), _post(demo, "b.pdf", _pdf(), role="reception").json()
    assert a["doc_id"] == "CLX-P01-D50" and b["doc_id"] == "CLX-P01-D51"
    listing = demo.get(URL).json()
    assert [d["status"] for d in listing] == ["queued", "queued"] and "filename" not in listing[0]
    actions = [e["action"] for e in demo.get("/api/v1/demo/audit").json()["entries"]]
    assert actions.count("add_document") == 2
    assert demo.post(f"{URL}/{a['doc_id']}/retry").status_code == 409  # only failed documents can be retried


def test_hourly_cap_stops_a_flood_of_uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Ingest, "_run", lambda self, entry: None)
    c = TestClient(create_app(make_settings(demo_mode=True, demo_work_dir=tmp_path / "w", demo_audit_log=tmp_path / "a.jsonl", demo_uploads_per_hour=2)))
    assert [_post(c, f"{i}.pdf", _pdf()).status_code for i in range(3)] == [202, 202, 429]
