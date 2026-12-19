"""Small controlled OCR evaluation on synthetic documents with known ground truth.

    python scripts/evaluate_ocr.py

Synthetic data only. A handful of clean, generated pages says nothing about
medical-grade accuracy on real scans; treat the numbers as a regression baseline.

Metrics
- CER / WER: Levenshtein edit distance / reference length, after removing Markdown
  syntax (#, table pipes and separator rows, emphasis) and collapsing whitespace.
- Structure: ground-truth headings found as Markdown headings; table rows found as
  Markdown table rows with the right cells.
- Runtime: wall time per document through DocumentExtractionService (includes the
  LiteParse worker-process start), divided by pages.
- Memory: peak working set of an in-process LiteParse parse (Windows only), measured
  separately because pool mode runs OCR in a child process.
"""

from __future__ import annotations

import re
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.ocr.liteparse_provider import LiteParseOCRProvider  # noqa: E402
from app.services.document_extraction import DocumentExtractionService  # noqa: E402
from devtools.synthetic_documents import (  # noqa: E402
    CLEAN_REPORT,
    CLINICAL_TERMS_REPORT,
    TABLE_REPORT,
    SyntheticPage,
    make_scanned_pdf,
)

CASES: list[tuple[str, SyntheticPage, int, float]] = [
    ("clean headings + paragraphs, 200 dpi", CLEAN_REPORT, 200, 0.0),
    ("simple table, 200 dpi", TABLE_REPORT, 200, 0.0),
    ("dates + clinical terms, 200 dpi", CLINICAL_TERMS_REPORT, 200, 0.0),
    ("dates + clinical terms, 100 dpi, 2.0 deg skew", CLINICAL_TERMS_REPORT, 100, 2.0),
    ("simple table, 100 dpi, 1.5 deg skew", TABLE_REPORT, 100, 1.5),
]


def levenshtein(a: list[str] | str, b: list[str] | str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def plain(markdown: str) -> str:
    lines = []
    for line in markdown.splitlines():
        if re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", line) and "-" in line:
            continue  # table separator row
        line = re.sub(r"^\s*#+\s*", "", line)
        line = line.replace("|", " ").replace("**", "").replace("__", "")
        lines.append(line)
    return " ".join(" ".join(lines).split())


def structure(spec: SyntheticPage, markdown: str) -> str:
    headings = [ln.removeprefix("# ") for ln in spec.lines if ln.startswith("# ")]
    md_headings = {re.sub(r"^#+\s*", "", ln).strip() for ln in markdown.splitlines() if ln.lstrip().startswith("#")}
    found = sum(h in md_headings for h in headings)
    out = f"headings {found}/{len(headings)}"
    if spec.table:
        rows = [[c.strip() for c in ln.strip().strip("|").split("|")]
                for ln in markdown.splitlines() if ln.strip().startswith("|")]
        rows = [r for r in rows if not all(set(c) <= set("-: ") for c in r)]
        exact = sum(list(row) in rows for row in spec.table)
        out += f", table rows exact {exact}/{len(spec.table)}"
    return out


def peak_working_set_mb() -> float | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    get = ctypes.WinDLL("psapi").GetProcessMemoryInfo
    get.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    handle = ctypes.WinDLL("kernel32").GetCurrentProcess()
    if not get(handle, ctypes.byref(counters), counters.cb):
        return None
    return counters.PeakWorkingSetSize / 1e6


def main() -> int:
    settings = get_settings()
    provider = LiteParseOCRProvider.from_settings(settings)  # fails fast if the model is missing
    service = DocumentExtractionService(settings, lambda: provider)
    e = provider.engine
    print(f"engine: liteparse {e.provider_version}, {e.ocr_backend} {e.model_version}, "
          f"timeout {settings.ocr_timeout_seconds}s\n")
    print("| case | CER | WER | structure | s/page | confidence mean (min) | page-level |")
    print("|---|---|---|---|---|---|---|")
    with tempfile.TemporaryDirectory() as tmp:
        for name, spec, dpi, skew in CASES:
            pdf = make_scanned_pdf(Path(tmp) / "case.pdf", [spec], dpi=dpi, skew_degrees=skew)
            started = time.perf_counter()
            result = service.extract(uuid.uuid4(), pdf, "application/pdf")
            seconds = time.perf_counter() - started
            if not result.pages or not result.pages[0].content:
                print(f"| {name} | - | - | {result.status.value} {result.error} | {seconds:.2f} | - | - |")
                continue
            page = result.pages[0]
            ref, hyp = plain(spec.ground_truth), plain(page.content)
            cer = levenshtein(ref, hyp) / len(ref)
            wer = levenshtein(ref.split(), hyp.split()) / len(ref.split())
            conf = f"{page.confidence.mean:.3f} ({page.confidence.min:.3f})" if page.confidence else "none"
            print(f"| {name} | {cer:.1%} | {wer:.1%} | {structure(spec, page.content)} | "
                  f"{seconds / len(result.pages):.2f} | {conf} | {result.segmentation} ({len(result.pages)} page) |")

        from liteparse import LiteParse

        pdf = make_scanned_pdf(Path(tmp) / "mem.pdf", [CLEAN_REPORT, TABLE_REPORT, CLINICAL_TERMS_REPORT])
        before = peak_working_set_mb()
        started = time.perf_counter()
        LiteParse(ocr_backend=settings.ocr_backend, output_format="markdown", quiet=True).parse(str(pdf))
        elapsed = time.perf_counter() - started
        after = peak_working_set_mb()
    if before is not None and after is not None:
        print(f"\nin-process 3-page parse: {elapsed:.2f}s ({elapsed / 3:.2f} s/page), "
              f"peak working set {before:.0f} MB before -> {after:.0f} MB after")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
