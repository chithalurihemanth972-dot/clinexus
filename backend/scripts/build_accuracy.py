"""Compute the numbers shown on the Accuracy page, from files already on disk (no OCR or model calls).

    python scripts/build_accuracy.py     # writes demo_work/accuracy.json

Every figure is measured against the generator's answer key / planted cases, which the pipeline never sees.
"""

from __future__ import annotations

import collections
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluate_extraction import matches  # noqa: E402
from reconstruct import DATA, WORK, caught, load_patient  # noqa: E402

from app.services.reconstruction import PatientReconstruction  # noqa: E402


def norm(text: str) -> str:
    text = text.lower().replace("|", " ").replace("**", " ").replace("#", " ")
    text = re.sub(r"^\s*[-:| ]{3,}\s*$", " ", text, flags=re.M)
    text = re.sub(r"(^|\s)[-*]\s+", " ", text)
    return " ".join(text.split())


def main() -> int:
    patients = json.loads((DATA / "patients.json").read_text(encoding="utf-8"))
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    planted = json.loads((DATA / "planted_cases.json").read_text(encoding="utf-8"))
    key = [json.loads(l) for l in (DATA / "answer_key.jsonl").read_text(encoding="utf-8").splitlines()]
    render = {m["doc_id"]: m["render"] for m in manifest}

    # 1. Planted problems caught by the reconstruction engine
    caught_n, total_n = collections.Counter(), collections.Counter()
    for p in patients:
        reg = {"patient_code": p["patient_code"], "name": p["name"], "birth_date": p["birth_date"], "gender": p["gender"]}
        result = PatientReconstruction(reg, load_patient(p, manifest)).build()
        for c in (c for c in planted if c["patient_code"] == p["patient_code"]):
            ok = caught(c, result)
            if ok is not None:
                total_n[c["case"]] += 1; caught_n[c["case"]] += bool(ok)

    # 2. Fact extraction recall, and what the quote check did
    found, total = collections.Counter(), collections.Counter()
    q = collections.Counter(); injected = []
    for d in manifest:
        f = WORK / "extractions" / f"{d['doc_id']}.json"
        if not f.exists():
            continue
        x = json.loads(f.read_text(encoding="utf-8"))
        q["accepted"] += len(x["facts"]); q["rejected"] += len(x.get("rejected", []))
        q["exact"] += sum(1 for t in x["facts"] if t["verification"]["status"] == "exact")
        if x.get("injection_suspected"):
            injected.append(d["doc_id"])
        for k in (k for k in key if k["doc_id"] == d["doc_id"] and k["type"] != "identity"):
            total[k["type"]] += 1; total["ALL"] += 1
            if any(matches(k["quote"], t["quote"]) for t in x["facts"]):
                found[k["type"]] += 1; found["ALL"] += 1

    # 3. OCR: share of answer-key quotes readable in the OCR text, by how the document was captured
    ocr_found, ocr_total = collections.Counter(), collections.Counter()
    by_doc = collections.defaultdict(list)
    for k in key:
        by_doc[k["doc_id"]].append(k)
    for doc_id, rows in by_doc.items():
        f = WORK / "ocr" / f"{doc_id}.json"
        if not f.exists():
            continue
        pages = {p["page"]: norm(p["content"]) for p in json.loads(f.read_text(encoding="utf-8"))["pages"]}
        for k in rows:
            ocr_total[render[doc_id]] += 1
            ocr_found[render[doc_id]] += norm(k["quote"]) in pages.get(k["page"], "")

    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": {"patients": len(patients), "documents": len(manifest), "planted_cases": len(planted),
                    "hospitals": len({m["hospital"] for m in manifest}),
                    "renders": dict(collections.Counter(m["render"] for m in manifest))},
        "planted": {"caught": sum(caught_n.values()), "total": sum(total_n.values()),
                    "by_case": {k: [caught_n[k], total_n[k]] for k in sorted(total_n)}},
        "extraction": {"found": found["ALL"], "total": total["ALL"],
                       "by_type": {k: [found[k], total[k]] for k in sorted(total) if k != "ALL"}},
        "quote_check": {"accepted": q["accepted"], "exact": q["exact"], "fuzzy": q["accepted"] - q["exact"],
                        "rejected": q["rejected"]},
        "ocr": {"found": sum(ocr_found.values()), "total": sum(ocr_total.values()),
                "by_render": {k: [ocr_found[k], ocr_total[k]] for k in ocr_total}},
        "injection_flagged": injected,
    }
    (WORK / "accuracy.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("planted", "quote_check", "injection_flagged")}, indent=1)[:900])
    print("extraction", out["extraction"]["found"], "/", out["extraction"]["total"],
          "| ocr", out["ocr"]["found"], "/", out["ocr"]["total"], {k: f"{a}/{b}" for k, (a, b) in out["ocr"]["by_render"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
