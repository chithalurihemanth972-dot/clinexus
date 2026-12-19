"""Draft messages that follow from a patient's alerts. DRAFTS ONLY: nothing here is ever sent.

Each draft carries a short text with no clinical content (safe for SMS) and a full text for a secure channel.
Drafts are built from one role view, so a role never gets a draft that mentions a record it cannot see.
Wording describes what the records show and asks for records or clarification; it never recommends treatment.
"""

from __future__ import annotations

NOTIFY = {"allergy_drug_conflict", "allergy_status_conflict", "drug_interaction", "imaging_size_increase",
          "discontinued_then_listed", "identity_mismatch", "imaging_label_mismatch"}
CLARIFY = {"undated_document": "has no date", "partial_date": "has only a year as its date",
           "unclear_entry": "has an entry that cannot be read", "identity_unverified": "shows a name that cannot be confirmed",
           "identity_name_variant": "spells the patient name differently"}


def _cite(sources: list[dict], n: int = 4) -> str:
    return "; ".join(f"{s['doc_id'].split('-')[-1]} p{s['page']} ({s['hospital']}, {s['date'] or 'undated'})" for s in sources[:n])


def build_outbox(view: dict) -> list[dict]:
    p = view["patient"]
    ref = p["patient_code"]
    drafts: list[dict] = []

    def add(kind: str, severity: str, recipient: str, subject: str, short: str, body: str, sources: list[dict],
            channels: list[str], identifiers: bool = False) -> None:
        drafts.append({"id": f"M{len(drafts) + 1}", "kind": kind, "severity": severity, "recipient": recipient,
                       "subject": subject, "short": short, "body": body, "channels": channels,
                       "contains_identifiers": identifiers, "sources": sources[:6], "status": "draft",
                       "sent": False})

    notify = [a for a in view["alerts"] if a["type"] in NOTIFY and a["severity"] in ("critical", "high")]
    for a in notify:
        add("doctor_notification", a["severity"], "Treating doctor (in-app first; SMS or email as a prompt only)",
            f"CLINEXUS: {a['severity']} item to review, patient {ref}",
            f"CLINEXUS: 1 {a['severity']} item to review for patient {ref}. Open the record to read it.",
            f"{a['title']}.\n\n{a['detail']}\n\nSources: {_cite(a['sources'])}.\n\n"
            "This message states what the records show. It does not recommend an action; the decision stays with the doctor.",
            a["sources"], ["In-app", "SMS (short text only)", "Secure email"])

    for a in view["alerts"]:
        if a["type"] == "missing_prior_study":
            add("records_request", "medium", "Records department of the hospital that holds the earlier study "
                "(not identified in the record)", f"Request for an earlier imaging study, patient {ref}",
                f"CLINEXUS: records request drafted for patient {ref}.",
                f"Please share the report and images of the study referred to below, for {p['name']} (born {p['birth_date']}).\n\n"
                f"{a['title']}.\nReferred to in: {_cite(a['sources'])}.\n\nSend only through an approved channel; "
                "this message contains patient identifiers.", a["sources"], ["Secure email", "Hospital records portal"], True)
        elif a["type"] in CLARIFY:
            src = a["sources"][0]
            add("clarification_request", "medium", f"Records department, {src['hospital']}",
                f"Please confirm a document, patient {ref}", f"CLINEXUS: clarification request drafted for patient {ref}.",
                f"Document {src['doc_id'].split('-')[-1]} dated {src['document_date'] or src['date'] or 'unknown'} "
                f"{CLARIFY[a['type']]}.\n\nPlease confirm the correct detail from your original copy.\n"
                f"Patient: {p['name']} (born {p['birth_date']}).\n\nSend only through an approved channel; this message "
                "contains patient identifiers.", a["sources"], ["Secure email", "Hospital records portal"], True)
        elif a["type"] == "repeated_test":
            add("team_note", "medium", "Treating team", f"Repeated test noted, patient {ref}",
                f"CLINEXUS: 1 note for patient {ref}.", f"{a['title']}.\n\n{a['detail']}\n\nSources: {_cite(a['sources'])}.",
                a["sources"], ["In-app"])
    order = {"critical": 0, "high": 1, "medium": 2}
    drafts.sort(key=lambda d: order.get(d["severity"], 3))
    for i, d in enumerate(drafts, 1):
        d["id"] = f"M{i}"
    return drafts[:14]
