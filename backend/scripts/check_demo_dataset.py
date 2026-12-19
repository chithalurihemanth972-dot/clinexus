"""Run every demo document through DocumentExtractionService and check the answer-key quotes.

    python scripts/check_demo_dataset.py

A quote counts as found when its normalised text (lower case, Markdown table pipes and
emphasis and list bullets removed, whitespace collapsed) is a substring of the normalised text of the
page the answer key names. Reports recall per render type (digital / scanned / photo).
"""

from __future__ import annotations

import collections
import json
import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.ocr.liteparse_provider import LiteParseOCRProvider  # noqa: E402
from app.services.document_extraction import DocumentExtractionService  # noqa: E402

BASE = Path(r"C:\EpochZero\datasets\demo")


def norm(text: str) -> str:
    text = text.lower().replace("|", " ").replace("**", " ").replace("#", " ")
    text = re.sub(r"^\s*[-:| ]{3,}\s*$", " ", text, flags=re.M)
    text = re.sub(r"(^|\s)[-*]\s+", " ", text)  # list bullets: layout, not content
    return " ".join(text.split())


def main() -> int:
    settings = get_settings()
    provider = LiteParseOCRProvider.from_settings(settings)
    service = DocumentExtractionService(settings, lambda: provider)
    manifest = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
    key = collections.defaultdict(list)
    for line in (BASE / "answer_key.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line); key[row["doc_id"]].append(row)

    found, total, status, misses = collections.Counter(), collections.Counter(), collections.Counter(), []
    for d in manifest:
        texts: dict[int, str] = {}
        for i, f in enumerate(d["files"], start=1):  # multi-photo documents: one file per page
            result = service.extract(uuid.uuid4(), BASE / f["path"], f["mime"])
            status[(d["render"], result.status.value)] += 1
            for p in result.pages:
                texts[p.page_number if len(d["files"]) == 1 else i] = norm(p.content)
        for row in key[d["doc_id"]]:
            total[d["render"]] += 1
            if norm(row["quote"]) in texts.get(row["page"], ""):
                found[d["render"]] += 1
            else:
                misses.append((d["doc_id"], d["render"], row["page"], row["quote"]))
    print("extraction status:", dict(status))
    for r in total:
        print(f"{r:8} quotes found {found[r]}/{total[r]} = {found[r] / total[r]:.1%}")
    all_found, all_total = sum(found.values()), sum(total.values())
    print(f"ALL      quotes found {all_found}/{all_total} = {all_found / all_total:.1%}")
    print("\nfirst misses:")
    for m in misses[:25]:
        print("  ", m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
