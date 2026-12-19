# CLINEXUS Backend — Phase 1: Foundation & API Skeleton

**Decision:** Start backend development now. Database schema work is paused.  
**Backend stack:** Python 3.10+ · FastAPI · Pydantic v2 · Uvicorn  
**Primary rule:** Build a modular, testable backend without depending on unfinished Supabase tables.

---

## 1. Phase objective

Create a running FastAPI backend that establishes the application structure, API conventions, configuration, error handling, health checks, request validation, and test infrastructure.

At the end of this phase:

- FastAPI starts locally.
- `/api/v1/health` returns service status and version.
- OpenAPI documentation is available at `/docs`.
- Configuration is loaded from environment variables.
- Secrets are never hardcoded or committed.
- API response and error formats are consistent.
- Automated tests pass.
- No clinical data is persisted yet.
- No Supabase schema or live database changes are made.

## 2. Backend architecture

```text
React Frontend
      |
      | HTTPS / JSON
      v
FastAPI API Layer
      |
      +-- API routers
      |     +-- health
      |     +-- patients (contract only; disabled until persistence is ready)
      |     +-- documents (contract only; no upload processing in this phase)
      |     +-- timeline (contract only; no reconstruction in this phase)
      |
      +-- Application services
      |     +-- document_service
      |     +-- patient_service
      |     +-- reconstruction_service
      |
      +-- Domain layer
      |     +-- clinical event models
      |     +-- evidence/provenance models
      |     +-- conflict models
      |
      +-- Infrastructure adapters
            +-- storage interface
            +-- repository interfaces
            +-- Supabase adapter (not connected until separately configured)
```

Keep the layers separate. Routers should validate HTTP input and call services; business logic must not live inside route handlers.

## 3. Suggested project structure

```text
C:\EpochZero\
├── backend\
│   ├── app\
│   │   ├── main.py
│   │   ├── core\
│   │   │   ├── config.py
│   │   │   ├── logging.py
│   │   │   └── exceptions.py
│   │   ├── api\
│   │   │   ├── router.py
│   │   │   └── v1\
│   │   │       ├── health.py
│   │   │       ├── patients.py
│   │   │       ├── documents.py
│   │   │       └── timeline.py
│   │   ├── schemas\
│   │   │   ├── common.py
│   │   │   ├── patient.py
│   │   │   ├── document.py
│   │   │   └── clinical_event.py
│   │   ├── domain\
│   │   │   ├── entities\
│   │   │   └── enums.py
│   │   ├── services\
│   │   └── infrastructure\
│   │       ├── repositories\
│   │       └── storage\
│   ├── tests\
│   │   ├── unit\
│   │   └── api\
│   ├── .env.example
│   ├── .gitignore
│   ├── pyproject.toml
│   └── README.md
└── docs\
    └── backend\
        ├── BACKEND_ARCHITECTURE.md
        ├── API_CONTRACTS.md
        ├── BACKEND_SECURITY.md
        └── BACKEND_IMPLEMENTATION_PLAN.md
```

Do not create empty modules just to fill the tree. Add files when their responsibility is implemented.

## 4. Initial dependencies

Use a minimal dependency set for Phase 1:

- `fastapi`
- `uvicorn[standard]`
- `pydantic`
- `pydantic-settings`
- `python-dotenv` (only if needed by the chosen settings setup)
- `pytest`
- `httpx`

Do not install heavyweight ML, OCR, DICOM, vector database, or agent frameworks in this phase. Add those only when their implementation phase begins.

Pin compatible versions in the project dependency file after checking the current Python environment.

## 5. Initial API contract

### `GET /api/v1/health`

Success response:

```json
{
  "status": "ok",
  "service": "clinexus-backend",
  "version": "0.1.0"
}
```

This endpoint reports application process health only. It must not expose secrets, environment variables, internal hostnames, database credentials, or detailed infrastructure information.

### Common error response

Use a consistent structure:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "The request is invalid.",
    "request_id": "generated-request-id"
  }
}
```

Do not return stack traces or raw exception details to clients. Log diagnostic details server-side with sensitive values redacted.

## 6. Configuration

Create typed settings using Pydantic Settings.

Expected environment variable names may include:

```env
APP_NAME=clinexus-backend
APP_ENV=development
APP_VERSION=0.1.0
API_V1_PREFIX=/api/v1
CORS_ORIGINS=http://localhost:5173
LOG_LEVEL=INFO

# Reserved for later phases; do not require these to boot Phase 1.
SUPABASE_URL=
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=
GEMINI_API_KEY=
```

Rules:

- `.env.example` contains placeholders only.
- `.env` must be git-ignored.
- Never expose service-role keys or Gemini keys to React.
- Do not require Supabase or Gemini credentials for the health endpoint.
- Do not print secrets in logs.
- Do not add real patient data to fixtures.

## 7. Security baseline

Even though authentication and clinical persistence are not implemented in Phase 1:

- Keep CORS origins explicit; do not use wildcard origins with credentials.
- Validate all request bodies with Pydantic.
- Set upload size/type limits when document upload is implemented.
- Do not trust client-supplied patient IDs as proof of authorization.
- Do not expose debug mode in production.
- Add request IDs and structured logs.
- Keep clinical routes unavailable or clearly marked as not implemented until authentication and authorization exist.
- Do not create a fake authentication system or hardcoded admin user.

## 8. Testing requirements

At minimum, add tests for:

1. Application imports and starts.
2. `GET /api/v1/health` returns HTTP 200 and the expected schema.
3. Unknown routes return a controlled 404 response.
4. Invalid request payloads produce the standard validation error format.
5. CORS configuration uses the configured allowlist.
6. Secret values are not included in health responses or error responses.

Run tests locally and report the exact command and result.

## 9. Explicitly out of scope for Phase 1

Do not implement these yet:

- Supabase tables, SQL migrations, or live database writes.
- Patient registration or patient record retrieval.
- Authentication/authorization bypasses or mock production auth.
- Document upload/storage.
- Hugging Face OCR inference.
- Gemini extraction or summarization.
- MRI/CT/X-ray image interpretation.
- RAG, embeddings, pgvector, or vector search.
- Clinical timeline reconstruction.
- Diagnosis, treatment, or medication recommendations.

These are subsequent phases and require their own contracts, threat review, and tests.

## 10. Acceptance criteria

Phase 1 is complete only when:

- The backend starts with documented commands.
- Health endpoint works.
- `/docs` and `/openapi.json` work in development.
- Configuration is typed and environment-driven.
- No secrets are committed or returned.
- Error handling is consistent.
- Tests pass.
- README explains setup, run, and test commands.
- No live Supabase changes were made.

---

# Claude Code / Coding Agent Execution Prompt

Implement **CLINEXUS Backend Phase 1: Foundation & API Skeleton** in `C:\EpochZero\backend\`, following this document exactly.

Before editing:
1. Inspect the existing `C:\EpochZero` repository and current Python environment.
2. Identify existing files and preserve working code.
3. Do not overwrite or delete existing project files without explaining why.
4. Check the existing Python version and dependency manager before choosing package versions.

Implementation instructions:
1. Build only the Phase 1 foundation described above.
2. Use FastAPI, Pydantic Settings, and pytest.
3. Keep routers, schemas, services, domain, and infrastructure responsibilities separated.
4. Implement only the health endpoint as a live endpoint. Other route modules may be deferred; do not expose nonfunctional clinical endpoints.
5. Add consistent error handling, request IDs, safe logging, explicit CORS configuration, `.env.example`, `.gitignore`, and README instructions.
6. Add automated tests and run them.
7. Keep the backend bootable without Supabase or Gemini credentials.
8. Do not add OCR, LLM, DICOM, RAG, or database integrations in this phase.
9. Do not apply migrations or modify the live Supabase project.
10. Do not use real patient information. Use synthetic test values only if test fixtures are necessary.

When finished, provide:
- Files created/modified.
- Architecture summary.
- Exact install, run, and test commands.
- Test results.
- Any security decisions and limitations.
- Any unresolved issues.

Do not claim completion if tests were not run. Do not silently skip a requirement. Stop after Phase 1; wait for approval before implementing the next backend phase.
