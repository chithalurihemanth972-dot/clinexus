# OCR: LiteParse + OCRia-nano integration note

**Status:** the adapter, routing service and tests are implemented. Real OCR was verified on synthetic documents on 2026-12-19.
**Not built:** API route, job queue, database persistence. These are blocked on auth, Storage and the migrations (§8).

## 1. Verified versions and API

| Item | Value | How verified |
|---|---|---|
| `liteparse` | 2.26.0, Apache-2.0 (PyPI, run-llama) | `pip show`, `liteparse.__version__` |
| OCR model package | `ocria-nano` **1.5.2**, with ONNX Runtime 1.31.1, 95 MB on disk | `models.list()`, the package `manifest.json` |
| Model licence | OCRia-nano Model Licence (OpenRAIL-M based, LlamaIndex) | `LICENSE` in the model folder. **Accepted by the project owner on 2026-12-19.** |
| `pymupdf` | 1.28.2, AGPL-3.0 or Artifex commercial | 2.x needs Python 3.11 or later, and the backend runs 3.10.11 |

How the snippet in the prompt compares with the installed API:

| Snippet | Installed 2.26.0 |
|---|---|
| `from liteparse import LiteParse, models` | Works. **But** `liteparse.models` used as an *attribute* fails, because `models` is a submodule and not a lazy re-export. The adapter imports `liteparse.models` explicitly. This was found and fixed during setup. |
| `models.pull("ocria-nano")` | Works. Signature `pull(spec, *, from_dir=None, quiet=False)`. Pinned as `ocria-nano@1.5.2`. |
| `LiteParse(ocr_backend="ocria-nano", output_format="markdown")` | Works |
| `.parse("scan.pdf")` → `result.text` | Works. `result.text` is the whole-document Markdown. **Per-page output also exists:** `result.pages[i].page_num` (1-based) and `.markdown`. The adapter uses the per-page output, not `result.text`. |

Other behaviour verified:
- **Missing model fails loudly.** With an explicit `ocr_backend="ocria-nano"` and the model missing, `parse` raises `ParseError("... models not found in <path> ...")`. It does **not** silently fall back to Tesseract.
- **Hard timeout.** `pool_size` together with `parse_timeout` kills the worker process and raises `ParseTimeoutError`. Without pool mode there is no timeout.
- **Bad files raise `ParseError`.** An encrypted PDF gives "password required" and a corrupt PDF gives "invalid PDF format".
- **Engine messages contain local file paths.** They are never logged or returned.
- **`target_pages="2"` keeps original numbering.** The page comes back as `page_num=2`, with `total_pages=3`.
- **Confidence comes from the engine, per text item.** `TextItem.confidence` is 0.0–1.0 for OCR text and `None` for native PDF text.

## 2. Setup

```powershell
cd C:\EpochZero\backend
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"     # installs liteparse + pymupdf (no model)
# .env: OCR_MODEL_DIR=.models  (or set the env var)
.\.venv\Scripts\python.exe scripts\setup_ocr_model.py        # one-time download, about 24 s, 95 MB
.\.venv\Scripts\python.exe scripts\setup_ocr_model.py --check   # exit 0 = READY
```

- **The model is downloaded only by this operator script.** Nothing on a request path calls `models.pull`, and a unit test asserts this.
- **Location:** `OCR_MODEL_DIR` is exported to LiteParse as `LITEPARSE_MODEL_DIR`. The project uses `backend/.models/`, which is git-ignored.
- **Offline use:** after the pull, OCR runs fully locally on CPU. The real tests ran with no network calls on the parse path. For air-gapped hosts, `models.pull(..., from_dir=...)` installs from a local folder.
- **A copy already existed on this machine.** An older, incomplete `ocria-nano 1.0.1` sits under `%LOCALAPPDATA%\liteparse\models`, from 2026-12-05. It was left untouched and is unused.
- **Startup is predictable.** The app does not load OCR at startup. The first document that needs OCR creates the adapter. If the model is missing, the adapter fails with `OCR_MODEL_UNAVAILABLE`, or with `OCR_MODEL_VERSION_MISMATCH` if a different version is installed.

## 3. Code

| File | Role |
|---|---|
| `app/domain/extraction.py` | Typed results (`DocumentExtraction`, `PageExtraction`, `EngineInfo`, `OCRConfidence`), error codes with fixed safe messages, and the `OCRProvider` protocol |
| `app/infrastructure/ocr/liteparse_provider.py` | The only module that imports LiteParse. Model check, pool and timeout, error mapping, output validation, confidence summary. |
| `app/infrastructure/pdf/pymupdf_text.py` | PDF text layer per page. Detects encrypted, corrupt and too-long documents. |
| `app/services/file_types.py` | Magic-byte sniffing. The declared MIME type must match the content. DICOM and NIfTI are refused. |
| `app/services/document_extraction.py` | Validation, per-page routing, assembly and status |
| `scripts/setup_ocr_model.py`, `scripts/evaluate_ocr.py` | Model setup and the evaluation run |
| `devtools/synthetic_documents.py` | Generators for synthetic digital, scanned, mixed, PNG, JPEG, TIFF and encrypted test documents |

## 4. Routing

| Input | Path |
|---|---|
| PDF page with ≥ `PDF_TEXT_MIN_CHARS` (default 50) non-whitespace text-layer characters, not garbled | PyMuPDF `get_text("text")`. Method `digital_pdf`, format `text`. |
| Any other PDF page (scanned, empty, a few stray characters, garbled) | LiteParse + OCRia-nano. **One call for just those pages** (`target_pages`). Method `ocr`, format `markdown`. |
| PNG / JPEG / TIFF | OCR on the whole file |
| DICOM / NIfTI / gzip / octet-stream | Refused with `IMAGING_NOT_SUPPORTED`. These belong to the imaging pipeline. |

**Mixed PDFs are routed page by page.** If OCR is unavailable, the digital pages are kept and the scanned pages are marked `failed`, giving `completed_with_warnings`.

## 5. Output and provenance

Output is **page-level** (`segmentation: "page"`). Both engines return one result per source page. Nothing is split on guessed separators.

Each page records:
- `document_id`
- `page_number` (1-based)
- `method`
- `engine`: `provider`, `provider_version`, `ocr_backend`, `model_version`
- `content`: the raw engine output, never cleaned or rewritten
- `content_format`
- `status`: `completed` / `empty` / `failed`
- `issues`: codes plus fixed messages
- `extracted_at`: UTC
- `confidence`

`confidence` is the mean, minimum and count of the engine's own per-item scores. It is `null` for digital pages and whenever the engine reported none. Out-of-range scores are dropped, not clamped.

The document records:
- `source_type`
- `status`: `completed` / `completed_with_warnings` / `failed`
- `page_count`
- `error`
- `started_at` / `completed_at` / `duration_ms`

**Not available from LiteParse, so not recorded:** a model commit hash, per-page OCR DPI, or a document-level confidence.

**Proposed job states** for the future worker: `queued → validating → extracting → completed | completed_with_warnings | failed`. The service implements the three terminal states. No job layer exists yet, so the first three states do not appear anywhere in code.

## 6. Error handling (all covered by tests)

| Case | Code |
|---|---|
| LiteParse not installed or native library fails to load | `OCR_LIBRARY_UNAVAILABLE` |
| Model missing or incomplete; model listing fails | `OCR_MODEL_UNAVAILABLE` |
| Different model version installed | `OCR_MODEL_VERSION_MISMATCH` |
| Model download fails | `setup_ocr_model.py` exits non-zero. LiteParse swaps in a new install only once it verifies, so a failed pull leaves the working install in place. |
| File missing or unreadable | `FILE_NOT_FOUND` |
| Unsupported format / declared type does not match content | `UNSUPPORTED_FORMAT` / `MIME_TYPE_MISMATCH` |
| Corrupt or password-protected PDF | `CORRUPTED_DOCUMENT` / `PASSWORD_PROTECTED` |
| Over the size or page limits | `FILE_TOO_LARGE` / `TOO_MANY_PAGES` |
| OCR returns empty text | Page `empty`, issue `EMPTY_TEXT`, document `completed_with_warnings` |
| Malformed engine output (no pages, bad or duplicate or unrequested page numbers) | `OCR_MALFORMED_OUTPUT` |
| Page error reported by the engine, or a page silently dropped | Page `failed`, issue `OCR_PAGE_FAILED` |
| Timeout | `OCR_TIMEOUT` (the worker process is killed) |
| Worker or process failure (for example `BrokenPipeError`) | `OCR_ENGINE_ERROR` |

`KeyboardInterrupt` and `SystemExit` are not caught. The pool context manager shuts the worker down. Retrying an interrupted job is the future job layer's responsibility.

## 7. Results (2026-12-19; Ryzen 7 7735HS, 16 threads, 15.2 GB RAM, Windows 11, CPU only)

### Tests

`python -m pytest` gives **112 passed**. This includes the 2 real-model smoke tests, which **skip** when the model is absent; that skip was verified by pointing `OCR_MODEL_DIR` at an empty folder.

### End-to-end through the service

| Input | Outcome |
|---|---|
| Digital PDF | PyMuPDF, about 16 ms |
| Scanned PDF | OCR |
| Mixed PDF | Page 1 through PyMuPDF, page 2 through OCR |
| PNG, JPEG, TIFF | All OCRed correctly |
| Encrypted, corrupt, DICOM, mismatched type, missing file | Correct error codes |

The source file's sha256 was unchanged in every case.

### Evaluation (`scripts/evaluate_ocr.py`)

| Case | CER | WER | Structure | s/page* | Confidence mean (min) |
|---|---|---|---|---|---|
| Clean headings and paragraphs, 200 dpi | 0.0% | 0.0% | Headings 2/2 | 3.72 | 0.996 (0.983) |
| Simple table, 200 dpi | 0.0% | 0.0% | Headings 1/1, table rows 4/4 | 3.41 | 0.986 (0.900) |
| Dates and clinical terms, 200 dpi | 0.0% | 0.0% | Headings 1/1 | 3.33 | 0.993 (0.983) |
| Dates and clinical terms, 100 dpi, 2° skew | 0.0% | 0.0% | Headings 1/1 | 3.33 | 0.997 (0.988) |
| Simple table, 100 dpi, 1.5° skew | 0.0% | 0.0% | Headings 1/1, table rows 4/4 | 3.32 | 0.990 (0.928) |

\* Single-page documents, so this includes starting the worker process and loading the model, about 3 s. An in-process 3-page parse took 5.55 s, or **1.85 s per page**. Peak working set went from 77 MB to **763 MB**.

The engine merges consecutive short lines into paragraphs. For example, "Date of review…" and "Metformin…" become one paragraph. That is the library's layout choice, and the adapter keeps it unchanged.

### Limits of this evaluation

These are clean, computer-rendered synthetic pages with standard fonts, so 0% error is **not** evidence of medical-grade accuracy. The evaluation did not cover:
- handwriting
- stamps
- photocopy noise
- faint or low-contrast text
- multi-column layouts
- non-Latin scripts
- real hospital forms
- documents longer than 3 pages

A real-world evaluation set (synthetic, but realistic scans) is needed before any accuracy claim.

## 8. Not done, and why

- **No API route** (`POST /documents/{id}/extract`). The prompt requires the route to verify that the document exists and that the caller is authorised, and neither authentication nor document storage exists yet. A route without them would be fake auth. A test asserts that extraction and model-download routes return 404.
- **No background job or queue.** None exists yet. The service is synchronous and ready to be called by a worker.
- **No persistence.** No database or Storage integration, and no migrations, as required. **Database mismatch to resolve later:**
  - `clinical.extraction_runs.provider` does not allow `'liteparse'`.
  - The `model_revision` pin constraint exists only for `huggingface`.
  - LiteParse exposes a package version (`1.5.2`), not a 40-hex commit hash.
  - This is recorded in `docs/database/PENDING_TASKS.md` (P12).
- **Per-page timeouts.** The deadline covers the whole OCR call, not each page.
- **Searchable scans.** A scanned page that already has an invisible OCR text layer counts as `digital_pdf`, so its existing text layer is trusted.
