from __future__ import annotations

from types import SimpleNamespace

from app.services.qa import ADVICE_NOTICE, NOT_FOUND, answer, build_chunks, retrieve
from app.services.reconstruction import PatientReconstruction
from tests.unit.test_reconstruction import build, doc, f


class FakeLLM:
    def __init__(self, sentences: list[dict]) -> None:
        self.sentences, self.calls, self.last_user = sentences, 0, ""

    def generate_json(self, system: str, user: str, schema: dict) -> SimpleNamespace:
        self.calls += 1
        self.last_user = user
        return SimpleNamespace(data={"sentences": self.sentences}, model="fake")


def _record() -> dict:
    return build(
        doc("D1", "2018-02-05", [f("allergy", "Penicillin V", "Penicillin V - skin eruption")]),
        doc("D2", "2023-01-18", [f("medication", "Sertraline 50 mg", "Tab. Sertraline 50 mg OD")], sensitivity="mental_health"),
        doc("D3", "2024-03-02", [f("medication", "Metformin 500 mg", "Tab. Metformin 500 mg")]),
    )


def test_restricted_role_never_sends_hidden_records_to_the_model() -> None:
    view = PatientReconstruction.role_view(_record(), "reception")
    assert "sertraline" not in " ".join(c.text.lower() for c in build_chunks(view))
    llm = FakeLLM([])
    out = answer(llm, view, "Is he on an antidepressant?", "reception")
    assert "sertraline" not in llm.last_user.lower() and out["message"] == NOT_FOUND and out["answer"] == []


def test_answer_keeps_only_sentences_with_real_citations() -> None:
    view = PatientReconstruction.role_view(_record(), "doctor")
    fid = next(c.id for c in build_chunks(view) if "Penicillin" in c.text and c.kind == "fact")
    llm = FakeLLM([{"text": "Penicillin V allergy with skin eruption is recorded.", "cites": [fid]},
                   {"text": "He is also allergic to latex.", "cites": ["F999"]}])
    out = answer(llm, view, "Any penicillin reaction?", "doctor")
    assert [a["text"] for a in out["answer"]] == ["Penicillin V allergy with skin eruption is recorded."]
    assert out["answer"][0]["sources"][0]["doc_id"] == "D1" and out["dropped"][0]["reason"] == "missing or unknown citation"


def test_advice_questions_get_the_notice_and_the_model_is_told_not_to_advise() -> None:
    view = PatientReconstruction.role_view(_record(), "doctor")
    llm = FakeLLM([])
    out = answer(llm, view, "Should I stop metformin?", "doctor")
    assert out["advice_declined"] and out["notice"] == ADVICE_NOTICE and "Give none" in llm.last_user


def test_retrieval_expands_concepts_for_large_records() -> None:
    view = PatientReconstruction.role_view(_record(), "doctor")
    top = retrieve(build_chunks(view), "penicillin allergy")
    assert top and "Penicillin" in top[0][0].text
