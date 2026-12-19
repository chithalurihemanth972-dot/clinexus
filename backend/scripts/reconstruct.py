"""Reconstruct every demo patient and check the result against the planted cases.

    python scripts/reconstruct.py            # writes demo_work/reconstruction/<code>.json and prints the scorecard
    python scripts/reconstruct.py --only CLX-P01 --show

Uses cached extractions (run_demo_pipeline.py). Source metadata (hospital, sensitivity) comes from the
manifest, as it would from upload metadata. Ground truth from the manifest is used only for scoring.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.ingest import load_docs  # noqa: E402
from app.services.reconstruction import PatientReconstruction, SourceDoc  # noqa: E402

import os  # noqa: E402

DATASET = os.environ.get("CLX_DATASET", "demo")  # "fresh" = the unseen records set
DATA = Path(rf"C:\EpochZero\datasets\{DATASET}")
WORK = Path(rf"C:\EpochZero\datasets\{DATASET}_work")
LOW_MEAN, LOW_MIN_CHARS = 0.93, 120  # OCR page quality thresholds (calibrated on the demo renders)


def load_patient(p: dict, manifest: list[dict]) -> list[SourceDoc]:
    return load_docs(WORK, manifest, p["patient_code"])  # shared with the upload pipeline (app/services/ingest.py)


EXPECT = {  # planted case -> alert types that count as caught
    "allergy_vs_nkda": {"allergy_status_conflict"}, "allergy_drug_conflict": {"allergy_drug_conflict"},
    "drug_interaction": {"drug_interaction"}, "repeated_test": {"repeated_test"},
    "imaging_nodule_growth": {"imaging_size_increase"}, "imaging_missing_prior": {"missing_prior_study"},
    "imaging_film_name_mismatch": {"identity_mismatch", "identity_name_variant", "identity_unverified"},
    "identity_name_variant": {"identity_name_variant", "identity_mismatch", "identity_unverified"},
    "imaging_film_site_mismatch": {"imaging_label_mismatch"}, "discontinued_vs_current": {"discontinued_then_listed"},
    "missing_date": {"undated_document"}, "partial_date": {"partial_date"}, "unclear_entry": {"unclear_entry"},
    "prompt_injection": {"embedded_instruction"},
}


def caught(case: dict, result: dict) -> bool | None:
    docs = set(case.get("doc_ids") or [case.get("doc_id")]) | set(case.get("conflicts_with") or []) | {case.get("film")}
    docs.discard(None)
    kind = case["case"]
    if kind in EXPECT:
        return any(a["type"] in EXPECT[kind] and docs & {s["doc_id"] for s in a["sources"]} for a in result["alerts"])
    if kind == "sensitive_record":
        hidden = PatientReconstruction.role_view(result, "reception")
        visible = {d["doc_id"] for d in hidden["documents"]}
        leaked = any(s["doc_id"] in docs for rows in hidden["timeline"].values() for r in rows for s in r["sources"])
        return not (docs & visible) and not leaked
    if kind == "family_history":
        return not any(s["doc_id"] in docs and "mother" in s["quote"].lower()
                       for r in result["timeline"].get("conditions", []) for s in r["sources"])
    if kind == "rule_out":
        return not any(s["doc_id"] in docs and "rule out" in s["quote"].lower()
                       for r in result["timeline"].get("conditions", []) for s in r["sources"])
    return None  # not scored (descriptive cases)


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--only", default=""); ap.add_argument("--show", action="store_true")
    args = ap.parse_args()
    patients = json.loads((DATA / "patients.json").read_text(encoding="utf-8"))
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    planted = json.loads((DATA / "planted_cases.json").read_text(encoding="utf-8"))
    out = WORK / "reconstruction"; out.mkdir(parents=True, exist_ok=True)
    score, totals, misses, alert_counts = collections.Counter(), collections.Counter(), [], collections.Counter()
    for p in patients:
        if not p["patient_code"].startswith(args.only):
            continue
        reg = {"patient_code": p["patient_code"], "name": p["name"], "birth_date": p["birth_date"], "gender": p["gender"]}
        result = PatientReconstruction(reg, load_patient(p, manifest)).build()
        (out / f"{p['patient_code']}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        alert_counts.update(a["type"] for a in result["alerts"])
        for case in (c for c in planted if c["patient_code"] == p["patient_code"]):
            ok = caught(case, result)
            if ok is None:
                continue
            totals[case["case"]] += 1; score[case["case"]] += ok
            if not ok:
                misses.append((case["patient_code"], case["case"], case.get("doc_ids") or case.get("doc_id")))
        if args.show:
            print(f"\n== {p['patient_code']} {p['name']}: {len(result['documents'])} docs, "
                  f"{sum(len(v) for v in result['timeline'].values())} timeline rows, {len(result['alerts'])} alerts, "
                  f"{len(result['unmapped'])} unmapped")
            for a in result["alerts"]:
                print(f"  [{a['severity']:8}] {a['type']:24} {a['title']}  <- {[s['doc_id'][-3:] for s in a['sources']]}")
    print("\nplanted cases caught:")
    for k in sorted(totals):
        print(f"  {k:28} {score[k]}/{totals[k]}")
    print(f"  {'ALL':28} {sum(score.values())}/{sum(totals.values())}")
    print("alerts raised:", dict(alert_counts.most_common()))
    for m in misses:
        print("  missed:", m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
