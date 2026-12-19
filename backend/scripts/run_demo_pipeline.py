"""Run the demo dataset through OCR and Gemini extraction, caching every step.

    python scripts/run_demo_pipeline.py ocr                 # all documents -> demo_work/ocr/<doc>.json
    python scripts/run_demo_pipeline.py extract --only CLX-P01 --workers 4
    python scripts/run_demo_pipeline.py extract             # all documents -> demo_work/extractions/<doc>.json

Existing cache files are skipped (use --force to redo). Only synthetic demo documents are sent to
Gemini: page text, never images. Output lives outside datasets/demo, which the generator recreates.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.llm.gemini_client import GeminiClient, LLMError  # noqa: E402
from app.infrastructure.ocr.liteparse_provider import LiteParseOCRProvider  # noqa: E402
from app.services.clinical_extraction import PROMPT_VERSION, ClinicalExtractionService  # noqa: E402
from app.services.document_extraction import DocumentExtractionService  # noqa: E402

import os  # noqa: E402

DATASET = os.environ.get("CLX_DATASET", "demo")  # "fresh" = the unseen records set
DATA = Path(rf"C:\EpochZero\datasets\{DATASET}")
WORK = Path(rf"C:\EpochZero\datasets\{DATASET}_work")


def load_manifest(only: str | None) -> list[dict]:
    docs = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    return [d for d in docs if not only or d["doc_id"].startswith(only)]


def run_ocr(docs: list[dict], force: bool) -> None:
    settings = get_settings()
    provider = LiteParseOCRProvider.from_settings(settings)
    service = DocumentExtractionService(settings, lambda: provider)
    out = WORK / "ocr"; out.mkdir(parents=True, exist_ok=True)
    for i, d in enumerate(docs, 1):
        target = out / f"{d['doc_id']}.json"
        if target.exists() and not force:
            continue
        pages = []
        for n, f in enumerate(d["files"], start=1):
            r = service.extract(uuid.uuid4(), DATA / f["path"], f["mime"])
            for p in r.pages:
                pages.append({"page": p.page_number if len(d["files"]) == 1 else n, "method": p.method.value,
                              "status": p.status.value, "content": p.content,
                              "confidence": p.confidence.model_dump() if p.confidence else None})
        target.write_text(json.dumps({"doc_id": d["doc_id"], "pages": pages}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[ocr {i}/{len(docs)}] {d['doc_id']} pages={len(pages)}", flush=True)


def _pages(doc_id: str) -> dict[int, str] | None:
    ocr_file = WORK / "ocr" / f"{doc_id}.json"
    if not ocr_file.exists():
        return None
    ocr = json.loads(ocr_file.read_text(encoding="utf-8"))
    return {p["page"]: p["content"] for p in ocr["pages"] if p["status"] != "failed" and p["content"].strip()} or None


def _save(out: Path, result) -> str:  # noqa: ANN001
    payload = {"prompt_version": PROMPT_VERSION, **result.model_dump(mode="json")}
    (out / f"{result.document_id}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return f"{result.document_id} facts={len(result.facts)} rejected={len(result.rejected)} injection={result.injection_suspected}"


def run_extract(docs: list[dict], force: bool, workers: int, batch: bool, model: str | None, thinking: str | None) -> None:
    settings = get_settings()
    client = GeminiClient(settings.gemini_api_key, model or settings.gemini_model,
                          fallback_models=settings.gemini_fallback_list, thinking_level=thinking)
    service = ClinicalExtractionService(client)
    out = WORK / "extractions"; out.mkdir(parents=True, exist_ok=True)
    todo = [d for d in docs if force or not (out / f"{d['doc_id']}.json").exists()]
    print(f"models={' -> '.join(client.models)} thinking={thinking or 'default'} mode={'per-patient batch' if batch else 'per-document'} "
          f"documents={len(todo)}", flush=True)

    def one(d: dict) -> str:
        pages = _pages(d["doc_id"])
        if not pages:
            return f"{d['doc_id']} SKIP (no OCR text)"
        t = time.monotonic()
        try:
            return f"{_save(out, service.extract(d['doc_id'], pages))} {time.monotonic() - t:.1f}s"
        except LLMError as e:
            return f"{d['doc_id']} ERROR {e.code}"

    def patient(code: str) -> str:
        group = {d["doc_id"]: p for d in todo if d["patient_code"] == code and (p := _pages(d["doc_id"]))}
        t = time.monotonic()
        try:
            results = service.extract_many(group)
        except LLMError as e:
            return f"{code} ERROR {e.code} ({len(group)} documents)"
        lines = [_save(out, r) for r in results.values()]
        missing = sorted(set(group) - set(results))
        return (f"{code} documents={len(results)}/{len(group)} facts={sum(len(r.facts) for r in results.values())} "
                f"rejected={sum(len(r.rejected) for r in results.values())} {time.monotonic() - t:.0f}s"
                + (f" MISSING {missing}" if missing else ""))

    started = time.monotonic()
    jobs, fn = (sorted({d["patient_code"] for d in todo}), patient) if batch else (todo, one)
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        for i, line in enumerate(pool.map(fn, jobs), 1):
            print(f"[extract {i}/{len(jobs)}] {line}", flush=True)
    print(f"done in {time.monotonic() - started:.0f}s")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["ocr", "extract"])
    ap.add_argument("--only", help="doc_id prefix, e.g. CLX-P01")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--batch", action="store_true", help="one model call per patient instead of per document")
    ap.add_argument("--model", help="override GEMINI_MODEL for this run")
    ap.add_argument("--thinking", help="thinking level, e.g. low")
    args = ap.parse_args()
    docs = load_manifest(args.only)
    if args.step == "ocr":
        run_ocr(docs, args.force)
    else:
        run_extract(docs, args.force, args.workers, args.batch, args.model, args.thinking)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
