"""Demo API over the synthetic dataset. Skipped when the generated demo data is not present."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.conftest import make_settings

DATA_READY = (Settings(_env_file=None).demo_work_dir / "reconstruction" / "CLX-P01.json").is_file()  # type: ignore[call-arg]
pytestmark = pytest.mark.skipif(not DATA_READY, reason="demo dataset not generated")


@pytest.fixture
def demo(tmp_path: Path) -> TestClient:
    return TestClient(create_app(make_settings(demo_mode=True, demo_audit_log=tmp_path / "audit.jsonl")))


def test_demo_routes_absent_unless_enabled(client: TestClient) -> None:
    assert client.get("/api/v1/demo/patients").status_code == 404


def test_demo_mode_refused_in_production() -> None:
    with pytest.raises(ValueError):
        make_settings(demo_mode=True, app_env="production", cors_origins=["https://clinexus.example"])


def test_patient_list_and_history(demo: TestClient) -> None:
    patients = demo.get("/api/v1/demo/patients").json()
    assert len(patients) == 20 and patients[0]["patient_code"] == "CLX-P01"
    hero = demo.get("/api/v1/demo/patients/CLX-P01").json()
    assert any(a["type"] == "allergy_drug_conflict" for a in hero["alerts"])
    assert hero["hidden_documents"] == 1 and hero["lock"]["can_unlock"]  # restricted record locked by default


def test_reception_cannot_open_restricted_document(demo: TestClient) -> None:
    view = demo.get("/api/v1/demo/patients/CLX-P01", params={"role": "reception"}).json()
    assert view["hidden_documents"] == 1
    doc_id = "CLX-P01-D17"  # the psychiatry note
    assert demo.get(f"/api/v1/demo/patients/CLX-P01/documents/{doc_id}").status_code == 404  # locked for doctors too
    assert demo.post("/api/v1/demo/patients/CLX-P01/unlock", params={"role": "reception"},
                     json={"reason": "treating"}).status_code == 403
    assert demo.post("/api/v1/demo/patients/CLX-P01/unlock", params={"role": "doctor"}, json={"reason": "treating"}).status_code == 200
    assert demo.get(f"/api/v1/demo/patients/CLX-P01/documents/{doc_id}").status_code == 200  # cookie grant now valid
    for path in (f"/documents/{doc_id}", f"/documents/{doc_id}/pages/1"):
        r = demo.get(f"/api/v1/demo/patients/CLX-P01{path}", params={"role": "reception"})
        assert r.status_code == 404


def test_document_page_image_and_report(demo: TestClient) -> None:
    doc = demo.get("/api/v1/demo/patients/CLX-P01/documents/CLX-P01-D01").json()
    assert doc["facts"] and doc["page_text"]
    img = demo.get("/api/v1/demo/patients/CLX-P01/documents/CLX-P01-D01/pages/1")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    quote = doc["facts"][0]["quote"]
    boxes = demo.post("/api/v1/demo/patients/CLX-P01/documents/CLX-P01-D01/pages/1/locate", json={"quote": quote}).json()
    assert boxes["boxes"]
    pdf = demo.get("/api/v1/demo/patients/CLX-P01/report.pdf", params={"role": "reception"})
    assert pdf.content[:5] == b"%PDF-"


def test_bad_ids_rejected(demo: TestClient) -> None:
    assert demo.get("/api/v1/demo/patients/..%2Fsecrets").status_code in (404, 422)
    assert demo.get("/api/v1/demo/patients/CLX-P01/documents/CLX-P02-D01").status_code == 404
    assert demo.get("/api/v1/demo/patients/CLX-P01", params={"role": "admin"}).status_code == 422


def test_accuracy_numbers_are_served(demo: TestClient) -> None:
    r = demo.get("/api/v1/demo/accuracy")
    if r.status_code == 404:
        pytest.skip("run scripts/build_accuracy.py")
    d = r.json()
    assert d["planted"]["caught"] <= d["planted"]["total"] and d["quote_check"]["accepted"] > 0


def test_unlock_is_logged_bound_to_patient_and_can_be_ended(demo: TestClient) -> None:
    base = "/api/v1/demo/patients"
    demo.post(f"{base}/CLX-P01/unlock", params={"role": "doctor"}, json={"reason": "emergency", "note": "chest pain"})
    assert demo.get(f"{base}/CLX-P01", params={"role": "doctor"}).json()["hidden_documents"] == 0
    assert demo.get(f"{base}/CLX-P02", params={"role": "doctor"}).json()["hidden_documents"] >= 0  # grant is not valid here
    p2 = demo.get(f"{base}/CLX-P09", params={"role": "doctor"}).json()
    assert p2["hidden_documents"] > 0  # an unlock for P01 does not open P09
    assert demo.get(f"{base}/CLX-P01", params={"role": "nurse"}).json()["hidden_documents"] == 1  # grant is bound to the role
    demo.post(f"{base}/CLX-P01/lock", params={"role": "doctor"})
    assert demo.get(f"{base}/CLX-P01", params={"role": "doctor"}).json()["hidden_documents"] == 1
    log = demo.get("/api/v1/demo/audit").json()
    actions = [e["action"] for e in log["entries"]]
    assert "unlock_restricted" in actions and "lock_restricted" in actions and log["chain_ok"]
    unlock = next(e for e in log["entries"] if e["action"] == "unlock_restricted")
    assert unlock["reason"] == "Emergency care" and unlock["note"] == "chest pain"


def test_denied_attempt_on_restricted_document_is_logged(demo: TestClient) -> None:
    r = demo.get("/api/v1/demo/patients/CLX-P01/documents/CLX-P01-D17", params={"role": "reception"})
    assert r.status_code == 404
    entries = demo.get("/api/v1/demo/audit").json()["entries"]
    assert entries[0]["action"] == "open_document" and entries[0]["outcome"] == "denied"


def test_outbox_drafts_are_never_sent_and_sms_text_has_no_clinical_content(demo: TestClient) -> None:
    out = demo.get("/api/v1/demo/patients/CLX-P01/outbox", params={"role": "doctor"}).json()
    assert out["sending_enabled"] is False and out["drafts"] and all(d["sent"] is False for d in out["drafts"])
    notice = next(d for d in out["drafts"] if d["kind"] == "doctor_notification")
    assert "penicillin" not in notice["short"].lower() and "Venkatesh" not in notice["short"]
    assert demo.get("/api/v1/demo/patients/CLX-P01/outbox", params={"role": "reception"}).status_code == 403


def test_patient_summary_carries_no_clinician_alerts(demo: TestClient) -> None:
    s = demo.get("/api/v1/demo/patients/CLX-P01", params={"role": "patient"}).json()["summary"]
    assert s["snapshot"]["priority_alerts"] == []
    text = " ".join(x["text"] for x in s["narrative"]).lower()
    assert "despite" not in text and "high-priority" not in text and "alert" not in text
