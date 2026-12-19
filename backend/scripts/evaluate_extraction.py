"""Compare Gemini extractions with the demo answer key (recall of expected facts).

    python scripts/evaluate_extraction.py [--only CLX-P02-]

An expected fact counts as found when an extracted fact of the same document has a quote that
contains, or is contained in, the expected quote after normalisation (or is >= 0.85 similar).
Identity rows are skipped (they are header fields, not facts).
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.quote_verification import normalize  # noqa: E402

DATA = Path(r"C:\EpochZero\datasets\demo")
WORK = Path(r"C:\EpochZero\datasets\demo_work")


def matches(expected: str, got: str) -> bool:
    e, g = normalize(expected), normalize(got)
    return bool(e and g) and (e in g or g in e or SequenceMatcher(None, e, g).ratio() >= 0.85)


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--only", default=""); ap.add_argument("--show", type=int, default=12)
    args = ap.parse_args()
    key = [json.loads(l) for l in (DATA / "answer_key.jsonl").read_text(encoding="utf-8").splitlines()]
    key = [k for k in key if k["doc_id"].startswith(args.only) and k["type"] != "identity"]
    render = {d["doc_id"]: d["render"] for d in json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))}
    found, total, missing, models = collections.Counter(), collections.Counter(), [], collections.Counter()
    cache: dict[str, list[dict]] = {}
    for k in key:
        f = WORK / "extractions" / f"{k['doc_id']}.json"
        if k["doc_id"] not in cache:
            data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
            cache[k["doc_id"]] = data["facts"] if data else None
            if data: models[data["model"]] += 1
        facts = cache[k["doc_id"]]
        if facts is None:
            continue
        group = k["type"]
        total[group] += 1; total["ALL"] += 1
        if any(matches(k["quote"], x["quote"]) for x in facts):
            found[group] += 1; found["ALL"] += 1
        else:
            missing.append((k["doc_id"], render[k["doc_id"]], k["type"], k["quote"][:70]))
    print("models:", dict(models))
    for g in sorted(total, key=lambda g: (g == "ALL", g)):
        print(f"{g:22} {found[g]:4}/{total[g]:<4} {found[g] / total[g]:.0%}")
    for m in missing[:args.show]:
        print("  missing:", m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
