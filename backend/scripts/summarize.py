"""Write the narrative part of each patient's five-minute summary with Gemini (cached).

    python scripts/summarize.py                 # all patients, full + restricted views
    python scripts/summarize.py --only CLX-P01 --force

One summary per visibility level, each made only from that role view: "full" (doctor, nurse) and
"restricted" (reception, billing). Sentences are validated against the numbered fact sheet; any
sentence with an unknown citation, a number not in its cited facts, or advice wording is dropped.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.llm.gemini_client import GeminiClient, LLMError  # noqa: E402
from app.services.reconstruction import PatientReconstruction  # noqa: E402
from app.services.summary import fact_sheet, llm_narrative, to_cache  # noqa: E402

WORK = Path(r"C:\EpochZero\datasets\demo_work")
VISIBILITY = {"full": "doctor", "restricted": "reception"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=""); ap.add_argument("--force", action="store_true")
    ap.add_argument("--model"); ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    s = get_settings()
    llm = GeminiClient(s.gemini_api_key, args.model or s.gemini_model, fallback_models=s.gemini_fallback_list, max_retries=3)
    out = WORK / "summaries"; out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for f in sorted((WORK / "reconstruction").glob(f"{args.only}*.json")):
        for vis, role in VISIBILITY.items():
            target = out / f"{f.stem}_{vis}.json"
            if args.force or not target.exists():
                jobs.append((f, role, target))

    def run(job: tuple[Path, str, Path]) -> str:
        f, role, target = job
        view = PatientReconstruction.role_view(json.loads(f.read_text(encoding="utf-8")), role)
        sheet, items = fact_sheet(view)
        try:
            kept, dropped, model = llm_narrative(llm, sheet, items)
        except LLMError as e:
            return f"{target.stem}: FAILED {e.code}"
        target.write_text(to_cache(view, kept, dropped, model), encoding="utf-8")
        return f"{target.stem}: {len(kept)} sentences kept, {len(dropped)} dropped ({model})" + \
            "".join(f"\n    dropped [{d['reason']}]: {d['text']}" for d in dropped)

    t = time.monotonic()
    with ThreadPoolExecutor(args.workers) as pool:
        for line in pool.map(run, jobs):
            print(line, flush=True)
    print(f"{len(jobs)} summaries in {time.monotonic() - t:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
