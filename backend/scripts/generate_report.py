"""Generate the PDF history report for a demo patient.

    python scripts/generate_report.py --patient CLX-P01 --role doctor
    python scripts/generate_report.py --all            # every patient, doctor + reception views

Reads demo_work/reconstruction/<code>.json (run scripts/reconstruct.py first).
Writes demo_work/reports/<code>_<role>.pdf.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.reconstruction import ROLES, PatientReconstruction  # noqa: E402
from app.services.report_pdf import render_pdf  # noqa: E402

WORK = Path(r"C:\EpochZero\datasets\demo_work")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--patient", default="CLX-P01")
    ap.add_argument("--role", default="doctor", choices=sorted(ROLES))
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    out = WORK / "reports"; out.mkdir(parents=True, exist_ok=True)
    codes = sorted(f.stem for f in (WORK / "reconstruction").glob("*.json")) if args.all else [args.patient]
    roles = ["doctor", "reception"] if args.all else [args.role]
    t = time.monotonic()
    for code in codes:
        result = json.loads((WORK / "reconstruction" / f"{code}.json").read_text(encoding="utf-8"))
        for role in roles:
            path = render_pdf(PatientReconstruction.role_view(result, role), role, out / f"{code}_{role}.pdf")
            print(path)
    print(f"{len(codes) * len(roles)} report(s) in {time.monotonic() - t:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
