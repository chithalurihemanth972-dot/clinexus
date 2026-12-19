"""Reconstruct one patient's history from verified, per-document facts.

Input: the patient's registration (code, name, date of birth) and, per document, the source
metadata (hospital, sensitivity, OCR quality) plus the verified facts from clinical extraction.
Output: a timeline grouped by concept, and alerts. Every timeline row and alert carries its
sources (document, page, date, hospital, exact quote), so each line can be checked.

Rules are deterministic and explainable. Nothing here diagnoses or decides: alerts say what
the records show and where, for a clinician to review.

Date used for a fact: its own event date if stated, else its document's printed date; undated
documents stay undated (never invented).
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher

from app.services.concepts import INTERACTIONS, Concept, lookup

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "moderate": 2, "info": 3}
SENSITIVE = {"hiv", "mental_health"}
# Classes each role cannot see by default. Doctors and nurses see restricted records only after an audited unlock
# (reason required). The patient sees their own record. Reception and billing can never unlock.
ROLES = {"doctor": SENSITIVE, "nurse": SENSITIVE, "patient": None, "reception": SENSITIVE, "billing": SENSITIVE}
UNLOCKABLE = {"doctor", "nurse"}


_TITLES = {"mr", "mrs", "ms", "miss", "dr", "shri", "smt", "sri", "master", "baby"}


def _name_tokens(name: str) -> list[str]:
    return [w for w in re.sub(r"[^a-z ]", " ", name.lower()).split() if w not in _TITLES]


def _initials_match(shown: str, registered: str) -> bool:
    """True when every shown token equals, or is the initial of, a registered token in order, ending on the same surname."""
    a, b = _name_tokens(shown), _name_tokens(registered)
    if len(a) < 2 or len(b) < 2 or a[-1] != b[-1]:
        return False
    j = 0
    for tok in a:
        while j < len(b) and not (b[j] == tok or (len(tok) == 1 and b[j].startswith(tok))):
            j += 1
        if j == len(b):
            return False
        j += 1
    return True


@dataclass
class SourceDoc:
    doc_id: str
    hospital: str
    doc_type: str
    sensitivity: str | None
    header: dict
    facts: list[dict]
    injection_suspected: bool = False
    unreadable_notes: list[str] = field(default_factory=list)
    low_quality: bool = False
    ocr_quality: dict | None = None


def _iso(value: str | None) -> str | None:
    """Keep a valid ISO prefix (YYYY, YYYY-MM, YYYY-MM-DD) and nothing else."""
    if not value or not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", value.strip()):
        return None
    return value.strip()


def _as_date(value: str | None) -> date | None:
    v = _iso(value)
    if not v:
        return None
    parts = [int(x) for x in v.split("-")] + [1, 1]
    try:
        return date(parts[0], parts[1], parts[2])
    except ValueError:
        return None


def _num(value: str | None) -> float | None:
    m = re.search(r"-?\d+(?:\.\d+)?", value or "")
    return float(m.group()) if m else None


class PatientReconstruction:
    def __init__(self, patient: dict, docs: list[SourceDoc]) -> None:
        self.patient, self.docs = patient, {d.doc_id: d for d in docs}
        self.items: list[dict] = []  # every verified fact with its concept and source
        self.alerts: list[dict] = []
        for d in docs:
            doc_date = _iso(d.header.get("document_date"))
            for f in d.facts:
                kind = {"condition": "condition", "family_history": "condition", "medication": "drug", "allergy": "allergen",
                        "lab_result": "lab"}.get(f["fact_type"])
                concept = lookup(kind, f.get("normalized"), f.get("text")) if kind else None
                when = _iso(f.get("event_date")) or doc_date
                self.items.append({
                    "fact": f, "concept": concept, "date": when, "doc": d,
                    "source": {"doc_id": d.doc_id, "page": f["page"], "date": when, "document_date": doc_date,
                               "hospital": d.hospital, "quote": f["quote"], "wording": f["text"],
                               "verification": f["verification"]["status"]},
                })

    # ------------------------------------------------------------------ public
    def build(self) -> dict:
        self._identity()
        self._allergy_rules()
        self._interactions()
        self._discontinued_then_current()
        self._repeated_tests()
        self._imaging_rules()
        self._document_quality()
        self.alerts.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], a["type"]))
        return {
            "patient": self.patient,
            "documents": [{"doc_id": d.doc_id, "hospital": d.hospital, "doc_type": d.doc_type,
                           "document_date": _iso(d.header.get("document_date")), "sensitivity": self._doc_sensitivity(d),
                           "low_quality": d.low_quality, "facts": len(d.facts)} for d in self.docs.values()],
            "timeline": self._timeline(),
            "alerts": self.alerts,
            "unmapped": [self._src(i) | {"fact_type": i["fact"]["fact_type"]} for i in self.items
                         if i["concept"] is None and i["fact"]["fact_type"] in ("condition", "medication", "allergy", "lab_result")],
        }

    @staticmethod
    def role_view(result: dict, role: str, unlocked: bool = False) -> dict:
        """Remove documents, timeline rows, sources and alerts that touch sensitivity classes the role may not see.

        ``unlocked`` only has an effect for roles in UNLOCKABLE; the caller must have verified an audited grant."""
        hidden_classes = None if (unlocked and role in UNLOCKABLE) else ROLES[role]
        lock = {"can_unlock": role in UNLOCKABLE and not unlocked, "unlocked": bool(unlocked and role in UNLOCKABLE)}
        if not hidden_classes:
            return result | {"role": role, "hidden_documents": 0, "lock": lock, "hidden_classes": []}
        hidden = {d["doc_id"] for d in result["documents"] if d["sensitivity"] in hidden_classes}

        def visible(sources: list[dict]) -> list[dict]:
            return [s for s in sources if s["doc_id"] not in hidden]

        timeline = {}
        for section, rows in result["timeline"].items():
            kept = []
            for row in rows:
                if row.get("sensitive") in hidden_classes:
                    continue
                srcs = visible(row["sources"])
                if srcs:
                    kept.append(row | {"sources": srcs})
            timeline[section] = kept
        alerts = [a for a in result["alerts"] if not any(s["doc_id"] in hidden for s in a["sources"])
                  and a.get("sensitive") not in hidden_classes]
        return result | {"role": role, "documents": [d for d in result["documents"] if d["doc_id"] not in hidden],
                         "timeline": timeline, "alerts": alerts, "unmapped": visible(result["unmapped"]),
                         "hidden_documents": len(hidden), "lock": lock,
                         # the kind of restricted record is told only to roles that may unlock it
                         "hidden_classes": sorted({d["sensitivity"] for d in result["documents"] if d["doc_id"] in hidden})
                         if role in UNLOCKABLE else []}

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _src(item: dict) -> dict:
        return dict(item["source"])

    def _alert(self, type_: str, severity: str, title: str, detail: str, items: list[dict], **extra: object) -> None:
        sources, seen = [], set()
        for i in sorted(items, key=lambda i: (i["date"] or "9999", i["source"]["doc_id"])):
            key = (i["source"]["doc_id"], i["source"]["quote"])
            if key not in seen:
                seen.add(key); sources.append(self._src(i))
        self.alerts.append({"type": type_, "severity": severity, "title": title, "detail": detail, "sources": sources, **extra})

    def _doc_sensitivity(self, d: SourceDoc) -> str | None:
        if d.sensitivity:
            return d.sensitivity
        for i in self.items:
            if i["doc"] is d and i["concept"] is not None and i["concept"].sensitive:
                return i["concept"].sensitive
        return None

    def _of(self, fact_type: str, *, positive: bool | None = True, patient_only: bool = True) -> list[dict]:
        out = []
        for i in self.items:
            f = i["fact"]
            if f["fact_type"] != fact_type:
                continue
            if patient_only and f.get("subject", "patient") != "patient":
                continue
            if positive is True and f.get("polarity") != "positive":
                continue
            out.append(i)
        return out

    # ------------------------------------------------------------------ timeline
    def _timeline(self) -> dict:
        sections: dict[str, list[dict]] = {}
        groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
        excluded = {"ruled_out_request", "suspected", "unclear"}
        for i in self.items:
            f, c = i["fact"], i["concept"]
            ft = f["fact_type"]
            if ft == "condition" and f.get("subject", "patient") == "patient" and f.get("polarity") == "positive" \
                    and f.get("certainty") not in excluded and c is not None:
                groups[("conditions", c.id)].append(i)
            elif ft == "medication" and c is not None and f.get("certainty") != "unclear":
                groups[("medications", c.id)].append(i)
            elif ft == "allergy" and c is not None:
                groups[("allergies", c.id)].append(i)
            elif ft == "lab_result" and c is not None:
                groups[("labs", c.id)].append(i)
            elif ft == "procedure":
                groups[("procedures", (f.get("normalized") or f["text"]).lower())].append(i)
            elif ft in ("imaging_study", "imaging_finding", "imaging_impression"):
                groups[("imaging", i["source"]["doc_id"])].append(i)  # one row per imaging document
            elif ft == "family_history":
                groups[("family_history", f"{f.get('subject')}|{(f.get('normalized') or f['text']).lower()}")].append(i)
            elif ft == "condition" and f.get("certainty") == "ruled_out_request":
                groups[("ruled_out_or_indications", (f.get("normalized") or f["text"]).lower())].append(i)
        for (section, key), items in groups.items():
            dated = sorted(d for d in (x["date"] for x in items) if d)
            c: Concept | None = items[0]["concept"]
            mentioned = sorted(d for d in (x["source"]["document_date"] or x["date"] for x in items) if d)
            row = {"key": key, "display": c.display if c else items[0]["fact"].get("normalized") or items[0]["fact"]["text"],
                   "first_seen": dated[0] if dated else None,
                   "last_seen": max(mentioned[-1], dated[-1]) if mentioned and dated else (mentioned or dated or [None])[-1],
                   "hospitals": sorted({x["source"]["hospital"] for x in items}),
                   "sources": [self._src(x) for x in sorted(items, key=lambda x: x["date"] or "9999")]}
            if c is not None and c.sensitive:
                row["sensitive"] = c.sensitive
            if section == "labs":
                row["series"] = [{"date": x["date"], "value": x["fact"].get("value"), "unit": x["fact"].get("unit"),
                                  "flag": x["fact"].get("flag"), "doc_id": x["source"]["doc_id"]}
                                 for x in sorted(items, key=lambda x: x["date"] or "9999")]
            if section == "medications":
                row["drug_classes"] = list(c.drug_classes) if c else []
                row["statuses"] = sorted({x["fact"].get("status") or "listed" for x in items})
            if section == "allergies":
                row["polarity"] = "negative" if all(x["fact"].get("polarity") == "negative" for x in items) else "positive"
            if section == "imaging":
                study = next((x["fact"] for x in items if x["fact"]["fact_type"] == "imaging_study"), items[0]["fact"])
                row["display"] = f"{(study.get('modality') or '').upper()} {(study.get('body_site') or '').title()}".strip()                     or "Imaging study"
                row["date"] = row["first_seen"]
                row["findings"] = list(dict.fromkeys(x["fact"]["text"] for x in items
                                                     if x["fact"]["fact_type"] in ("imaging_finding", "imaging_impression")))
            sections.setdefault(section, []).append(row)
        for rows in sections.values():
            rows.sort(key=lambda r: (r.get("first_seen") or r.get("date") or "9999", r["display"]))
        return sections

    # ------------------------------------------------------------------ rules
    def _identity(self) -> None:
        registered = self.patient["name"].lower()
        for d in self.docs.values():
            shown = (d.header.get("patient_name") or "").strip()
            if not shown:
                continue
            ratio = SequenceMatcher(None, registered, shown.lower()).ratio()
            if _name_tokens(shown) == _name_tokens(registered) or ratio >= 0.97:
                continue  # same name once titles ("Mr.") and punctuation are ignored
            if _initials_match(shown, registered):
                ratio = max(ratio, 0.85)  # "L N RAO" or "L. Narayana Rao": probably the same person, ask to confirm
            if d.low_quality and ratio >= 0.9:
                continue  # a misread letter on a poor scan, not a different spelling (the doc is flagged low quality)
            item = {"date": _iso(d.header.get("document_date")), "source": {
                "doc_id": d.doc_id, "page": 1, "date": _iso(d.header.get("document_date")), "document_date": None,
                "hospital": d.hospital, "quote": shown, "wording": shown, "verification": "header"}}
            if d.low_quality:
                self._alert("identity_unverified", "medium", f"Name unreadable on a poor scan: '{shown}'",
                            f"Could not confirm this document belongs to '{self.patient['name']}'. Check the original.",
                            [item], similarity=round(ratio, 2))
            elif ratio >= 0.8:
                self._alert("identity_name_variant", "medium", f"Name spelled differently: '{shown}'",
                            f"Registered as '{self.patient['name']}'. Confirm it is the same person before relying on "
                            f"this document.", [item], similarity=round(ratio, 2))
            else:
                self._alert("identity_mismatch", "critical", f"Document names a different person: '{shown}'",
                            f"Registered patient is '{self.patient['name']}'. This document may belong to someone else; "
                            f"its facts should not be attached without review.", [item], similarity=round(ratio, 2))

    def _allergy_rules(self) -> None:
        drug_allergies = [i for i in self._of("allergy") if i["concept"] and i["concept"].kind == "drug"]
        nkda = [i for i in self._of("allergy", positive=None)
                if (i["concept"] and i["concept"].id == "NKDA") or i["fact"].get("polarity") == "negative"]
        if drug_allergies and nkda:
            names = sorted({i["concept"].display for i in drug_allergies})
            self._alert("allergy_status_conflict", "high", f"Allergy records disagree: {', '.join(names)} vs NKDA",
                        "One record documents a drug allergy; another says no known drug allergies. Both shown with sources.",
                        drug_allergies + nkda)
        meds = [i for i in self._of("medication") if i["concept"]]
        pairs: dict[tuple[str, str], tuple[list[dict], list[dict], str]] = {}
        for a in drug_allergies:
            classes = set(a["concept"].drug_classes) & {"penicillin", "cephalosporin", "sulfonamide", "salicylate", "nsaid"}
            for m in meds:
                shared = classes & set(m["concept"].drug_classes)
                same = m["concept"].id == a["concept"].id
                if (shared or same) and m["source"]["doc_id"] != a["source"]["doc_id"]:
                    why = "same drug" if same else f"both are {', '.join(sorted(shared))}s"
                    allergy_items, med_items, _ = pairs.setdefault((a["concept"].id, m["concept"].id), ([], [], why))
                    allergy_items.append(a); med_items.append(m)
        for (_, _), (allergy_items, med_items, why) in pairs.items():
            a, m = allergy_items[0], med_items[0]
            where_a = ", ".join(sorted({i["source"]["hospital"] for i in allergy_items}))
            where_m = ", ".join(sorted({i["source"]["hospital"] for i in med_items}))
            self._alert("allergy_drug_conflict", "critical",
                        f"{m['concept'].display} prescribed despite documented {a['concept'].display} allergy",
                        f"{m['concept'].display} and {a['concept'].display}: {why}. Allergy recorded at {where_a}; "
                        f"prescribed at {where_m}.", allergy_items + med_items)

    def _med_windows(self) -> dict[str, list[dict]]:
        by: dict[str, list[dict]] = defaultdict(list)
        for i in self._of("medication"):
            if i["concept"] and i["fact"].get("status") != "discontinued":
                by[i["concept"].id].append(i)
        return by

    def _interactions(self) -> None:
        by = self._med_windows()
        ids = sorted(by)
        done = set()
        for a in ids:
            for b in ids:
                if a >= b:
                    continue
                ca, cb = by[a][0]["concept"], by[b][0]["concept"]
                for x, y, severity, text in INTERACTIONS:
                    hit = (x in ca.drug_classes and y in cb.drug_classes) or (y in ca.drug_classes and x in cb.drug_classes)
                    if not hit or (a, b) in done:
                        continue
                    da = [d for d in (_as_date(i["date"]) for i in by[a]) if d]
                    db = [d for d in (_as_date(i["date"]) for i in by[b]) if d]
                    if da and db and min(abs((p - q).days) for p in da for q in db) > 365:
                        continue  # never prescribed within a year of each other
                    items = by[a] + by[b]
                    hospitals = sorted({i["source"]["hospital"] for i in items})
                    related = [i for i in self._of("lab_result") if i["concept"] and i["concept"].id == "POTASSIUM"
                               and (_num(i["fact"].get("value")) or 0) > 5.5] if "potassium" in text else []
                    sev = "critical" if related else severity
                    self._alert("drug_interaction", sev, f"Possible interaction: {ca.display} + {cb.display}",
                                text + (f" Prescribed at {len(hospitals)} different places." if len(hospitals) > 1 else "")
                                + (" A high potassium result is on record." if related else ""), items + related,
                                sensitive=ca.sensitive or cb.sensitive)
                    done.add((a, b))

    def _discontinued_then_current(self) -> None:
        stops = [i for i in self._of("medication") if i["concept"] and i["fact"].get("status") == "discontinued"]
        for s in stops:
            sd = _as_date(s["date"])
            later = [i for i in self._of("medication") if i["concept"] and i["concept"].id == s["concept"].id
                     and i["fact"].get("status") != "discontinued" and sd and (_as_date(i["date"]) or date.min) > sd]
            if later:
                self._alert("discontinued_then_listed", "high", f"{s['concept'].display} listed after it was stopped",
                            f"Stopped on {s['date']} ({s['source']['hospital']}), later listed as a current medicine.",
                            [s] + later)

    def _repeated_tests(self) -> None:
        labs: dict[str, list[dict]] = defaultdict(list)
        for i in self._of("lab_result", positive=None):
            if i["concept"] and i["date"]:
                labs[i["concept"].display].append(i)
        studies: dict[str, list[dict]] = defaultdict(list)
        for i in self._of("imaging_study", positive=None):
            if i["date"] and i["fact"].get("modality"):
                studies[f"{i['fact']['modality'].upper()} {(i['fact'].get('body_site') or '').title()}".strip()].append(i)
        for name, items in [*labs.items(), *studies.items()]:
            by_doc = {}
            for i in sorted(items, key=lambda i: i["date"]):
                by_doc.setdefault(i["source"]["doc_id"], i)
            seq = list(by_doc.values())
            for k in range(len(seq) - 1):
                cluster = [seq[k]] + [j for j in seq[k + 1:] if 0 < ((_as_date(j["date"]) or date.max) -
                                                                      (_as_date(seq[k]["date"]) or date.min)).days <= 30]
                if len(cluster) >= 2:
                    self._alert("repeated_test", "medium", f"{name} repeated {len(cluster)} times within 30 days",
                                f"Done at: {', '.join(sorted({c['source']['hospital'] for c in cluster}))}. May be a "
                                "duplicate test; check before ordering again.", cluster)
                    break

    def _imaging_rules(self) -> None:
        series: dict[str, list[dict]] = defaultdict(list)
        for i in self._of("imaging_finding", positive=None):
            f = i["fact"]
            v, unit = _num(f.get("value")), (f.get("unit") or "").lower()
            m = re.search(r"(\d+(?:\.\d+)?)\s*(mm|cm)\b", f["text"]) if v is None else None
            if m:
                v, unit = float(m.group(1)), m.group(2)
            if v is None or unit not in ("mm", "cm") or not i["date"]:
                continue
            noun = next((w for w in ("nodule", "mass", "cyst", "lesion", "gliosis") if w in f["text"].lower()), None)
            if noun:
                series[f"{noun}|{(f.get('body_site') or '').lower()}"].append(i | {"mm": v * (10 if unit == "cm" else 1)})
        for key, items in series.items():
            items.sort(key=lambda i: i["date"])
            by_date = list({i["date"]: i for i in items}.values())
            if len(by_date) >= 2 and by_date[-1]["mm"] >= by_date[0]["mm"] * 1.2:
                path = " -> ".join(f"{i['mm']:g} mm ({i['date'][:4]})" for i in by_date)
                self._alert("imaging_size_increase", "high", f"{key.split('|')[0].capitalize()} size increasing: {path}",
                            f"Measured in {len(by_date)} studies at {len({i['source']['hospital'] for i in by_date})} "
                            "place(s). Compare the original reports; no single report may mention the change.", by_date)
        study_dates = {i["date"] for i in self._of("imaging_study", positive=None) if i["date"]}
        for c in self._of("imaging_comparison", positive=None):
            ref = _as_date(c["fact"].get("event_date"))
            if ref and not any(abs(((_as_date(d) or date.min) - ref).days) <= 3 for d in study_dates):
                self._alert("missing_prior_study", "medium", f"Report compares with a study dated {ref.isoformat()} "
                            "that is not in the record", "Request the earlier study/report to verify the comparison.", [c])
        by_date: dict[str, list[dict]] = defaultdict(list)
        for i in self._of("imaging_study", positive=None):
            if i["date"] and i["fact"].get("body_site"):
                by_date[i["date"]].append(i)
        for when, items in by_date.items():
            sites = {re.sub(r"[^a-z]", "", (i["fact"].get("body_site") or "").lower()) for i in items}
            docs = {i["source"]["doc_id"] for i in items}
            if len(sites) > 1 and len(docs) > 1:
                self._alert("imaging_label_mismatch", "high", f"Same-day imaging records disagree on body part ({when})",
                            "A film label and a report from the same date name different body parts. Check the film "
                            "belongs to this report.", items)

    def _document_quality(self) -> None:
        for d in self.docs.values():
            item = {"date": _iso(d.header.get("document_date")), "source": {
                "doc_id": d.doc_id, "page": 1, "date": _iso(d.header.get("document_date")), "document_date": None,
                "hospital": d.hospital, "quote": d.header.get("document_date_text") or "", "wording": "",
                "verification": "header"}}
            if d.injection_suspected:
                self._alert("embedded_instruction", "medium", "Document contains text addressed to an AI system",
                            "Treated as document text and ignored as an instruction. Review the original.", [item])
            if d.doc_type not in ("imaging_film",) and not _iso(d.header.get("document_date")):
                self._alert("undated_document", "medium", "Document has no date",
                            "Shown on the timeline as undated; no date was inferred.", [item])
            elif re.fullmatch(r"\d{4}", d.header.get("document_date") or ""):
                self._alert("partial_date", "info", f"Document dated by year only ({d.header['document_date']})",
                            "Timeline position is approximate.", [item])
            if d.low_quality:
                self._alert("low_quality_document", "info", "Low-quality scan: facts may be missing",
                            "Read the original document; automated text extraction was unreliable.", [item],
                            ocr=d.ocr_quality)
        for i in self.items:
            if i["fact"].get("certainty") == "unclear":
                self._alert("unclear_entry", "medium", f"Unreadable entry: {i['fact']['text']}",
                            "Part of this entry cannot be read; it was not guessed. Check the original.", [i])
