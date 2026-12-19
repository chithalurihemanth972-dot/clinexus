from __future__ import annotations

from pathlib import Path

import pymupdf

from app.services.reconstruction import PatientReconstruction
from app.services.report_pdf import render_pdf
from tests.unit.test_reconstruction import build, doc, f


def _text(path: Path) -> str:
    with pymupdf.open(path) as d:
        return " ".join(p.get_text() for p in d)


def test_report_shows_alerts_with_sources_and_hides_restricted_for_reception(tmp_path: Path) -> None:
    result = build(
        doc("D1", "2018-02-05", [f("allergy", "Penicillin V", "Penicillin V - rash")]),
        doc("D2", "2024-09-05", [f("medication", "Amoxicillin 500 mg", "Cap. Amoxicillin 500 mg")], hospital="H2"),
        doc("D3", "2023-01-18", [f("condition", "Moderate depressive episode", "Moderate depressive episode")],
            sensitivity="mental_health"),
    )
    doctor = _text(render_pdf(PatientReconstruction.role_view(result, "doctor", unlocked=True), "doctor", tmp_path / "d.pdf"))
    assert "Amoxicillin prescribed despite documented Penicillin V allergy" in doctor
    assert "D1 p1" in doctor and "D2 p1" in doctor and "Depressive disorder" in doctor
    assert "not a diagnosis" in doctor and "page 1 /" in doctor
    reception = _text(render_pdf(PatientReconstruction.role_view(result, "reception"), "reception", tmp_path / "r.pdf"))
    assert "Depressive disorder" not in reception and "D3" not in reception
    assert "1 restricted document(s)" in reception
