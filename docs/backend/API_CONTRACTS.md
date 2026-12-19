# CLINEXUS API Contracts

**Base path:** `/api/v1`, set by `API_V1_PREFIX`. Requests and responses are JSON (UTF-8).

## 1. Conventions

| Topic | Rule |
|---|---|
| Versioning | URL prefix `/api/v1`. A breaking change means `/api/v2`. |
| Request id | Every response carries `X-Request-ID`. Clients may send their own (8–64 characters of `[A-Za-z0-9._-]`), and anything else is replaced. The same id appears in error bodies and server logs. |
| Caching | `Cache-Control: no-store` on every response |
| Errors | Always the envelope in §3. HTTP status codes are meaningful. |
| Identifiers in URLs | Opaque UUIDs only. Never names, MRNs or other identifiers in paths or query strings, because URLs get logged by proxies and browsers. |
| Authorization (later phases) | `Authorization: Bearer <Supabase access token>`. A patient id in the URL is **never** proof of access. Every request is checked against the caller's profile and grants, and again by database RLS. |

## 2. Endpoints

### `GET /api/v1/health` (live)

Reports process health only. It does not check the database, storage or any other dependency, and it reveals no environment, hostname or credential.

**200**

```json
{ "status": "ok", "service": "clinexus-backend", "version": "0.1.0" }
```

| Field | Type | Notes |
|---|---|---|
| `status` | `"ok"` | constant while the process is serving requests |
| `service` | string | `APP_NAME` |
| `version` | string | `APP_VERSION` |

### Development-only

| Path | Notes |
|---|---|
| `GET /docs` | Swagger UI. Only when `APP_ENV` is `development` or `test`; 404 otherwise. |
| `GET /openapi.json` | OpenAPI 3.1 schema, under the same condition. ReDoc is disabled. |

### Planned, not exposed

These routes are **not mounted**, and a call returns the standard 404. Each needs authentication, authorization, persistence, its own contract review and a threat review before it is implemented.

| Area | Indicative routes | Blocked on |
|---|---|---|
| Patients | `GET/POST /patients`, `GET /patients/{id}` | Auth (Supabase JWT verification), applied database schema, `clinexus_api` connection |
| Documents | `POST /patients/{id}/documents` (signed upload URL), `GET …/documents/{id}/download-url` | The above, plus Storage signed-URL flow and upload validation |
| Extraction | `POST /documents/{id}/extract` returns 202 with a job id and status. Read results with `GET …/extraction`. | Auth, document storage, job queue. The service already exists (`OCR_LITEPARSE_INTEGRATION.md`). A test confirms the route is not mounted. |
| Timeline | `GET /patients/{id}/timeline` | The above, plus `clinical.v_patient_timeline` |

## 3. Error envelope

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "The request is invalid.",
    "request_id": "1f0c6e1e-7d8a-4c1b-9f55-3b0a9f1d2c4e",
    "details": [
      { "loc": ["body", "name"], "msg": "String should have at least 1 character", "type": "string_too_short" }
    ]
  }
}
```

- `details` is present **only** for `VALIDATION_ERROR`. Each item holds `loc`, `msg` and `type`. The submitted input value is never echoed back.
- `message` is a fixed, generic text for each code. Exception text, stack traces, SQL and paths are never included.

| HTTP | `code` | When |
|---|---|---|
| 400 | `BAD_REQUEST` | Malformed request (non-validation) |
| 401 | `UNAUTHORIZED` | Missing or invalid credentials (later phases) |
| 403 | `FORBIDDEN` | Authenticated but not permitted |
| 404 | `NOT_FOUND` | Unknown route or resource. Also used where revealing existence would leak information. |
| 405 | `METHOD_NOT_ALLOWED` | Wrong method. The `Allow` header is kept. |
| 409 | `CONFLICT` | State conflict |
| 413 | `PAYLOAD_TOO_LARGE` | Upload limits (later phases) |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Content type not accepted |
| 422 | `VALIDATION_ERROR` | Body, query or path validation failed, including malformed JSON |
| 429 | `RATE_LIMITED` | Rate limiting (later phases) |
| 500 | `INTERNAL_ERROR` | Any unhandled error. Details are logged server-side only. |
| other | `HTTP_ERROR` | Any other HTTP status |

Application code raises `app.core.exceptions.AppError(message, code=..., status_code=...)` for errors it reports deliberately.
