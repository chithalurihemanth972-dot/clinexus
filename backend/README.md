# CLINEXUS Backend

FastAPI service for CLINEXUS. It has two parts so far:
- **Phase 1 foundation.** The only live endpoint is `GET /api/v1/health`.
- **Document text extraction service.** Digital PDF pages go through PyMuPDF; scanned pages and images go through LiteParse + OCRia-nano.

The extraction service is not exposed over HTTP yet, because authentication and document storage don't exist. Nothing stores clinical data, and no Supabase or Gemini credentials are needed.

OCR details: [`docs/backend/OCR_LITEPARSE_INTEGRATION.md`](../docs/backend/OCR_LITEPARSE_INTEGRATION.md).

Design docs: [`docs/backend/`](../docs/backend/). Database status: [`docs/database/PENDING_TASKS.md`](../docs/database/PENDING_TASKS.md).

## Requirements

- Python **3.10+** (developed and tested on 3.10.11, Windows)
- No database, no Supabase credentials, no API keys

## Setup

PowerShell, from `C:\EpochZero\backend`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env   # sets OCR_MODEL_DIR=.models among the defaults
# One-time OCR model download (~95 MB). This accepts the OCRia-nano model licence.
.\.venv\Scripts\python.exe scripts\setup_ocr_model.py
.\.venv\Scripts\python.exe scripts\setup_ocr_model.py --check   # READY / NOT READY
```

Git Bash: use `.venv/Scripts/python.exe` with the same arguments. Use `cp .env.example .env`.

## Run

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --no-server-header
# development auto-reload: add --reload
```

- Health: <http://127.0.0.1:8000/api/v1/health> returns `{"status":"ok","service":"clinexus-backend","version":"0.1.0"}`
- Interactive docs: <http://127.0.0.1:8000/docs>. OpenAPI: <http://127.0.0.1:8000/openapi.json>. Both are served **only** when `APP_ENV` is `development` or `test`.

Use `--no-access-log` because uvicorn's access log prints full URLs, including query strings. The app writes its own access log, which records only the path.

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The suite has 112 tests. The two real-model smoke tests (`-m ocr_model`) are skipped when the model is not installed. To run only them:

```powershell
.\.venv\Scripts\python.exe -m pytest -m ocr_model -v
.\.venv\Scripts\python.exe scripts\evaluate_ocr.py   # small synthetic OCR evaluation
```

They cover:
- OCR adapter behaviour, with LiteParse mocked
- per-page routing on real synthetic PDFs
- file-type checks
- startup
- the health schema
- request ids and security headers
- the controlled 404/405 responses
- the validation error format
- the 500 response, which hides internals
- CORS allowlist behaviour
- docs being disabled in production
- configuration validation
- secret redaction in responses and logs
- built-in telemetry being disabled

## Configuration

Settings are typed (`app/core/config.py`). They are read from environment variables and from an optional `.env`. See [`.env.example`](.env.example).

| Variable | Default | Notes |
|---|---|---|
| `APP_NAME` | `clinexus-backend` | |
| `APP_ENV` | `development` | `development` \| `test` \| `staging` \| `production` |
| `APP_VERSION` | `0.1.0` | semantic version |
| `API_V1_PREFIX` | `/api/v1` | |
| `CORS_ORIGINS` | `http://localhost:5173` | comma-separated explicit origins. `*` is rejected. Production requires https and no localhost. |
| `LOG_LEVEL` | `INFO` | `DEBUG` is rejected in production |
| `OCR_*`, `PDF_TEXT_MIN_CHARS`, `EXTRACTION_MAX_*` | see `.env.example` | OCR backend, approved model version, timeout, model directory, routing threshold, limits |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY` | empty | reserved for later phases. Not required, not used yet. |

`.env` is git-ignored, both in this folder and at the repository root. Never commit real values. Never send any of these keys to the frontend.

## Layout

```text
backend/
├── app/
│   ├── main.py              application factory (create_app)
│   ├── core/
│   │   ├── config.py        typed settings
│   │   ├── logging.py       JSON logs, request-id context, secret redaction
│   │   ├── exceptions.py    AppError + the single error format + handlers
│   │   └── middleware.py    request id, security headers, access log, last-resort 500
│   ├── api/
│   │   ├── router.py        versioned router (health only in Phase 1)
│   │   ├── deps.py          shared dependencies
│   │   └── v1/health.py
│   ├── schemas/common.py    HealthResponse, ErrorResponse
│   ├── domain/extraction.py extraction results, error codes, OCRProvider protocol
│   ├── infrastructure/
│   │   ├── ocr/liteparse_provider.py   the only LiteParse import
│   │   └── pdf/pymupdf_text.py         PDF text layer
│   └── services/
│       ├── file_types.py               magic-byte checks
│       └── document_extraction.py      validation + per-page routing
├── scripts/                 setup_ocr_model.py, evaluate_ocr.py
├── devtools/                synthetic test-document generators
└── tests/
    ├── unit/                config, logging, OCR adapter, routing, file types
    ├── api/                 health, errors, CORS, docs, no extraction route
    └── integration/         real-model OCR smoke tests (optional)
```
