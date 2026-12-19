# CLINEXUS Backend Architecture

**Status:** Phase 1 foundation plus the document text-extraction service (LiteParse + OCRia-nano, PyMuPDF). Implemented and tested locally; not deployed.

## 1. Position in the system

```text
React (Vite)
  ├── Supabase Auth (sign-in only, publishable key)
  └── HTTPS/JSON ──> FastAPI (this service)
                        ├── Postgres via Supavisor as clinexus_api / clinexus_worker / clinexus_identity
                        │     (RLS-scoped roles; NEVER the service_role key)       [later phase]
                        └── Supabase Storage via backend-issued signed URLs only    [later phase]
```

React never talks to the database or to the Data API. It reaches clinical data only through FastAPI (database decision O2).

## 2. Layers

| Layer | Responsibility | Phase 1 |
|---|---|---|
| `api/` | HTTP: routing, input validation (Pydantic), mapping service results to responses. **No business logic.** | `router.py`, `deps.py`, `v1/health.py` |
| `schemas/` | Request and response models (API contracts) | `common.py` |
| `services/` | Use cases | `document_extraction.py`, `file_types.py` |
| `domain/` | Framework-free models and interfaces | `extraction.py` (results, error codes, `OCRProvider`) |
| `infrastructure/` | Adapters behind interfaces | `ocr/liteparse_provider.py`, `pdf/pymupdf_text.py`. Repositories and Storage come later. |
| `core/` | Cross-cutting: settings, logging, errors, middleware | implemented |

Dependency direction is `api → services → domain`, and `services → infrastructure` interfaces. The domain layer imports nothing from FastAPI or the database.

## 3. Request lifecycle

1. **CORSMiddleware** (outermost) handles preflight requests and adds CORS headers to every response, including errors.
2. **RequestContextMiddleware**, in this order:
   1. Assigns the request id. It keeps a valid `X-Request-ID` (8–64 characters of `[A-Za-z0-9._-]`) and otherwise generates a UUID4.
   2. Adds security headers.
   3. Converts any unhandled exception into the standard 500 response.
   4. Writes one access-log line containing the method, the path (no query string), the status and the duration.
3. **Exception handlers** map `AppError`, HTTP errors and validation errors to the standard error body.
4. **The router** dispatches to a handler. The handler gets `Settings` through `get_app_settings`, which reads the instance passed to `create_app`, so tests can inject their own.

## 4. Application factory

`app.main:create_app(settings=None)` builds a new app each time it is called. Uvicorn runs it with `--factory`. Nothing reads the environment at import time, so tests build apps with explicit settings and never read a developer's `.env`.

## 5. Observability

- Logs are JSON on stdout: `ts`, `level`, `logger`, `message`, `request_id`, plus structured fields. Redaction is applied (BACKEND_SECURITY.md §4).
- FastAPI's built-in OpenTelemetry is **explicitly disabled**. It would record request bodies and exception messages, which could include PHI. A PHI-safe tracing design is a later decision.
- uvicorn's access log is disabled. The `httpx` and `httpcore` loggers are capped at WARNING, because they log full URLs.

## 6. Document text extraction

`DocumentExtractionService.extract(document_id, server_side_path, declared_mime)` works like this:
1. It checks the magic bytes against the declared type.
2. PDF pages with a usable text layer go through PyMuPDF.
3. Every other page, and every image file, goes through the `OCRProvider` (LiteParse + OCRia-nano in a killable worker process).
4. It returns a typed, page-level `DocumentExtraction` with provenance.

It is synchronous, with no route, job queue or persistence yet. See `OCR_LITEPARSE_INTEGRATION.md`.

## 7. Versions (pinned in `backend/pyproject.toml`)

| Package | Version |
|---|---|
| FastAPI | 0.162.5 (with Starlette 1.7.0) |
| Uvicorn | 0.54.0 (standard extras) |
| Pydantic | 2.14.4 |
| pydantic-settings | 2.15.0 |
| pytest | 9.2.0 |
| httpx | 0.29.0 |
| PyMuPDF | 1.28.2 (newest release for Python 3.10) |
| LiteParse | 2.26.0, with the OCRia-nano 1.5.2 model package (installed separately) |

These were tested on Python 3.10.11.
