from __future__ import annotations

from app.services.concepts import lookup
from app.services.reconstruction import PatientReconstruction, SourceDoc

PATIENT = {"patient_code": "P1", "name": "Venkatesh Varma", "birth_date": "1956-07-28", "gender": "M"}


def f(fact_type: str, text: str, quote: str, **kw: object) -> dict:
    base = {"fact_type": fact_type, "text": text, "normalized": None, "subject": "patient", "polarity": "positive",
            "certainty": "documented", "status": None, "value": None, "unit": None, "event_date": None, "quote": quote,
            "page": 1, "modality": None, "body_site": None, "verification": {"status": "exact"}}
    return base | kw


def doc(doc_id: str, date: str | None, facts: list[dict], hospital: str = "H1", **kw: object) -> SourceDoc:
    header = {"document_date": date, "patient_name": kw.pop("name", "Venkatesh Varma")}
    return SourceDoc(doc_id, hospital, kw.pop("doc_type", "consultation_note"), kw.pop("sensitivity", None), header, facts, **kw)


def build(*docs: SourceDoc) -> dict:
    return PatientReconstruction(PATIENT, list(docs)).build()


def types(result: dict) -> list[str]:
    return [a["type"] for a in result["alerts"]]


def test_concept_lookup_handles_variants_and_refuses_to_guess() -> None:
    assert lookup("condition", None, "T2DM").id == "DM2"
    assert lookup("condition", "Type II Diabetes Mellitus").id == "DM2"
    assert lookup("drug", None, "Cap. Amoxycillin 500 mg").id == "AMOXICILLIN"
    assert lookup("lab", "Glycated haemoglobin").id == "HBA1C"
    assert lookup("allergen", "Penicillin'V").id == "PENICILLINV"
    assert lookup("condition", "n7w") is None


def test_penicillin_allergy_and_amoxicillin_is_critical_with_both_sources() -> None:
    r = build(doc("D1", "2018-02-05", [f("allergy", "Penicillin V", "Penicillin V - eruption of skin")]),
              doc("D2", "2024-09-05", [f("medication", "Amoxicillin 500 mg", "Cap. Amoxicillin 500 mg")], hospital="H2"))
    alert = next(a for a in r["alerts"] if a["type"] == "allergy_drug_conflict")
    assert alert["severity"] == "critical" and {s["doc_id"] for s in alert["sources"]} == {"D1", "D2"}


def test_allergy_vs_nkda_conflict() -> None:
    r = build(doc("D1", "2018-02-05", [f("allergy", "Penicillin V", "Penicillin V - rash")]),
              doc("D2", "2025-01-11", [f("allergy", "NKDA", "NKDA", polarity="negative")]))
    assert "allergy_status_conflict" in types(r)


def test_interaction_only_when_prescribed_within_a_year() -> None:
    near = build(doc("D1", "2022-02-16", [f("medication", "Clopidogrel 75 mg", "Clopidogrel 75 mg")]),
                 doc("D2", "2022-07-16", [f("medication", "Omeprazole 20 mg", "Omeprazole 20 mg")]))
    far = build(doc("D1", "2015-02-16", [f("medication", "Clopidogrel 75 mg", "Clopidogrel 75 mg")]),
                doc("D2", "2022-07-16", [f("medication", "Omeprazole 20 mg", "Omeprazole 20 mg")]))
    assert "drug_interaction" in types(near) and "drug_interaction" not in types(far)


def test_nodule_growth_across_reports() -> None:
    docs = [doc(f"D{k}", d, [f("imaging_finding", f"A {mm} mm solid nodule", f"A {mm} mm solid nodule", value=str(mm), unit="mm",
                                body_site="Chest")]) for k, (d, mm) in enumerate([("2017-12-18", 8), ("2020-04-26", 10), ("2024-01-02", 14)])]
    alert = next(a for a in build(*docs)["alerts"] if a["type"] == "imaging_size_increase")
    assert "8 mm" in alert["title"] and "14 mm" in alert["title"] and len(alert["sources"]) == 3


def test_family_history_and_rule_out_never_become_patient_conditions() -> None:
    r = build(doc("D1", "2020-01-01", [
        f("family_history", "type 2 diabetes mellitus", "Mother: type 2 diabetes mellitus.", subject="family:mother"),
        f("condition", "pneumonia", "Rule out pneumonia.", certainty="ruled_out_request")]))
    assert r["timeline"].get("conditions", []) == []
    assert r["timeline"]["family_history"] and r["timeline"]["ruled_out_or_indications"]


def test_reception_view_hides_sensitive_documents_everywhere() -> None:
    r = build(doc("D1", "2023-01-18", [f("medication", "Sertraline 50 mg", "Sertraline 50 mg")], sensitivity="mental_health"),
              doc("D2", "2023-02-01", [f("medication", "Metformin 500 mg", "Metformin 500 mg")]))
    view = PatientReconstruction.role_view(r, "reception")
    assert [d["doc_id"] for d in view["documents"]] == ["D2"] and view["hidden_documents"] == 1
    assert all(s["doc_id"] != "D1" for rows in view["timeline"].values() for row in rows for s in row["sources"])
    locked = PatientReconstruction.role_view(r, "doctor")
    assert locked["hidden_documents"] == 1 and locked["lock"]["can_unlock"] and locked["hidden_classes"] == ["mental_health"]
    assert view["hidden_classes"] == [] and not view["lock"]["can_unlock"]  # reception is not told the kind, cannot unlock
    open_ = PatientReconstruction.role_view(r, "doctor", unlocked=True)
    assert open_["hidden_documents"] == 0 and open_["lock"]["unlocked"]
    assert PatientReconstruction.role_view(r, "reception", unlocked=True)["hidden_documents"] == 1  # never unlockable


def test_undated_document_is_flagged_not_dated() -> None:
    r = build(doc("D1", None, [f("medication", "Glimepiride 2 mg", "Glimepiride 2 mg")]))
    assert "undated_document" in types(r)
    assert r["timeline"]["medications"][0]["first_seen"] is None


def test_name_variant_vs_different_person() -> None:
    r = build(doc("D1", "2024-01-01", [], name="Venkatesh Verma"), doc("D2", "2024-01-01", [], name="Divya Iyer"))
    assert sorted(types(r)) == ["identity_mismatch", "identity_name_variant"]


def test_summary_sentences_are_checked_against_cited_facts() -> None:
    from app.services.summary import build_summary, fact_sheet, validate_sentences

    r = build(doc("D1", "2018-02-05", [f("condition", "Type 2 diabetes mellitus", "Type 2 diabetes mellitus since 1996",
                                         event_date="1996")]),
              doc("D2", "2023-01-18", [f("medication", "Sertraline 50 mg", "Sertraline 50 mg")], sensitivity="mental_health"))
    _, items = fact_sheet(r)
    cid = next(k for k, v in items.items() if "Diabetes" in v["text"])
    kept, dropped = validate_sentences([
        {"text": "Type 2 diabetes since 1996.", "cites": [cid]},
        {"text": "Type 2 diabetes since 1994.", "cites": [cid]},           # number not in cited fact
        {"text": "Diabetes was recorded.", "cites": ["Z9"]},               # unknown citation
        {"text": "Insulin should be started.", "cites": [cid]},            # advice
    ], items)
    assert [k["text"] for k in kept] == ["Type 2 diabetes since 1996."] and kept[0]["sources"][0]["doc_id"] == "D1"
    assert [d["reason"] for d in dropped] == ["number not in cited facts", "missing or unknown citation",
                                              "advice or diagnostic wording"]
    restricted = PatientReconstruction.role_view(r, "reception")
    sheet, _ = fact_sheet(restricted)
    assert "Sertraline" not in sheet and "Sertraline" in fact_sheet(r)[0]
    assert build_summary(restricted)["narrative_source"] == "template"


def test_grants_are_signed_expiring_and_bound_to_patient_and_role() -> None:
    from app.services.access import new_secret, sign_grant, verify_grant

    key = new_secret()
    token, _ = sign_grant(key, "CLX-P01", "doctor", now=1000.0)
    assert verify_grant(key, token, "CLX-P01", "doctor", now=1100.0)
    assert not verify_grant(key, token, "CLX-P02", "doctor", now=1100.0)      # other patient
    assert not verify_grant(key, token, "CLX-P01", "nurse", now=1100.0)        # other role
    assert not verify_grant(key, token, "CLX-P01", "doctor", now=1000.0 + 16 * 60)  # expired
    assert not verify_grant(new_secret(), token, "CLX-P01", "doctor", now=1100.0)   # other key
    assert not verify_grant(key, token[:-3] + "abc", "CLX-P01", "doctor", now=1100.0)  # tampered


def test_access_log_detects_edits_to_earlier_lines(tmp_path) -> None:  # noqa: ANN001
    from app.services.access import log_event, read_log

    path = tmp_path / "log.jsonl"
    for action in ("open_record", "unlock_restricted", "open_restricted_document"):
        log_event(path, role="doctor", action=action, patient="CLX-P01")
    assert read_log(path)["chain_ok"] and read_log(path)["total"] == 3
    path.write_text(path.read_text(encoding="utf-8").replace("unlock_restricted", "open_record"), encoding="utf-8")
    assert not read_log(path)["chain_ok"]


def test_identity_ignores_titles_and_accepts_initials() -> None:
    from app.services.reconstruction import _initials_match, _name_tokens
    assert _name_tokens("Mr. LAKSHMI NARAYANA RAO") == _name_tokens("Lakshmi Narayana Rao")
    assert _initials_match("L N RAO", "lakshmi narayana rao") and _initials_match("L. Narayana Rao", "lakshmi narayana rao")
    assert not _initials_match("K N Rao", "lakshmi narayana rao") and not _initials_match("Lakshmi Naidu", "lakshmi narayana rao")
