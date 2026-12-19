# CLINEXUS Backend Security

Phase 1 holds **no clinical data, no authentication and no database connection**. This document records the baseline controls that are implemented now and the rules later phases must keep.

## 1. Implemented and tested

| Control | Implementation | Test |
|---|---|---|
| No secrets in responses | Health returns only `status`, `service` and `version`. Error bodies use fixed messages. | `test_health_never_exposes_secrets_or_environment`, `test_error_responses_never_contain_secrets` |
| No stack traces to clients | `debug=False` is hard-coded. Unhandled exceptions become the generic `INTERNAL_ERROR`. | `test_unhandled_exception_hides_details_and_logs_redacted` |
| Secrets typed as `SecretStr` | Masked in `repr`, `model_dump` and tracebacks | `test_secrets_are_masked_in_repr_and_dump` |
| Log redaction | The configured secret values, bearer tokens, JWTs, `sb_secret_`/`sb_publishable_` keys, Google API keys and `postgres://` passwords are replaced with `[REDACTED]` in messages, fields and exception text | `tests/unit/test_logging.py` |
| No query strings in logs | Our own access log records the path only. uvicorn's access log is disabled. `httpx`/`httpcore` are capped at WARNING. | `test_access_log_omits_query_string` |
| Request ids | Generated UUID4, or a validated client id. A client cannot inject arbitrary text into logs. | `test_valid_incoming_request_id_is_kept_invalid_is_replaced` |
| Explicit CORS | Allowlist from `CORS_ORIGINS`. `*` and malformed origins are rejected at startup. Production requires https and no localhost. Credentials are allowed only for listed origins. | `tests/api/test_cors_and_docs.py`, `test_rejects_wildcard_or_malformed_cors_origins` |
| Docs not in production | `/docs` and `/openapi.json` are served only for `development`/`test` | `test_docs_and_openapi_disabled_in_production` |
| Security headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, `Cross-Origin-Resource-Policy: same-origin`. The `Server` header is removed with `--no-server-header`. | `test_health_sets_request_id_and_security_headers` |
| Validation | All input goes through Pydantic. The error format never echoes the submitted values. | `test_invalid_payload_uses_standard_validation_format` |
| Built-in telemetry off | FastAPI OpenTelemetry (tracing, metrics, logs, operation spans, auto-configure) is disabled, even if `FASTAPI_OTEL_AUTO_CONFIGURE=true` | `test_builtin_telemetry_is_disabled_even_if_env_requests_it` |
| Clinical routes unavailable | Not mounted. Unknown paths return the standard 404. | `test_docs_and_openapi_available_in_development` asserts that the only path is health |
| No fake auth | No mock users, no hard-coded admin, no bypass flag | Code review |

## 1a. Document text extraction (implemented and tested)

| Control | Implementation |
|---|---|
| No client-supplied paths | The service takes a server-side path from the storage layer. There is no HTTP route yet. |
| Content must match the declared type | Magic-byte sniffing. A mismatch gives `MIME_TYPE_MISMATCH`. DICOM, NIfTI and gzip never reach OCR. |
| Limits | File size (50 MiB default) and page count (300) are checked before parsing. The OCR deadline kills the worker process. |
| No paths or text in logs or errors | LiteParse error messages contain local paths, so only fixed codes and messages leave the adapter. Logs carry ids, counts, codes and exception type names. Tests use a synthetic name in the file path to check nothing leaks. |
| Source preserved | Files are opened read-only. A sha256 check before and after is tested. |
| Extracted text is untrusted | It is stored verbatim, and may contain prompt-injection text (a test case keeps such a line unchanged). Any later LLM step must treat it as data. |
| No model download on a request path | Only `scripts/setup_ocr_model.py` downloads. A test asserts the adapter never calls `pull`. |
| No unauthenticated extraction or model routes | Not mounted. A test asserts 404. |
| Pinned model | The adapter refuses any installed model version other than `OCR_MODEL_VERSION`. |

### Licences (recorded for compliance gate G0)

- **OCRia-nano model** (LlamaIndex, OpenRAIL-M based). Accepted by the project owner on 2026-12-19 for this project.
  - Use-based restrictions apply.
  - Commercial use is not allowed if the organisation has more than $2M in revenue or funding, unless the use is personal or for research.
  - It may not be used for a Competing Service.
  - Must be re-checked before any commercial deployment.
- **PyMuPDF** is AGPL-3.0, chosen by the project owner. If CLINEXUS is offered as a network service, AGPL may require publishing the source, unless an Artifex commercial licence is bought. Must be re-checked before deployment.
- **LiteParse** is Apache-2.0. **ONNX Runtime** is MIT.

## 2. Credential rules (all phases)

1. **The backend must never use `SUPABASE_SERVICE_ROLE_KEY` for clinical data.** It bypasses RLS. The approved database design has FastAPI connect through Supavisor as `clinexus_api` (and the worker as `clinexus_worker`). These are NOBYPASSRLS roles with grant-limited, fail-closed RLS (`docs/database/SECURITY_ARCHITECTURE.md`). The variable exists only because the Phase 1 prompt reserves it. Any future use needs a written justification and review.
2. The role passwords are set out-of-band by the owner and stored only in the secret manager or a local git-ignored `.env`. They never go in code, migrations, logs or chat.
3. `GEMINI_API_KEY`: an external LLM. **Sending PHI to it is forbidden until compliance gate G0** approves the provider (BAA/DPA, data residency, zero retention). The same applies to hosted Hugging Face OCR inference.
4. Nothing in `.env` is ever sent to React. The frontend uses only the Supabase URL and the publishable key, configured on the frontend side.

## 3. Rules for the next phases

- **Authentication:** verify the Supabase access token locally against the project JWKS, using asymmetric algorithms only and checking `iss`, `aud`, `exp`, and `aal2` for staff. Load the role from `clinical.profiles`, never from `user_metadata`.
- **Authorization:** do an RBAC check in code **before** any query. Set `app.profile_id`, `app.role` and `app.request_id` transaction-locally. The database RLS is a second layer, not a replacement for the code check.
- **Database driver:** asyncpg with `statement_cache_size=0`, because Supavisor's transaction mode does not support prepared statements.
- **Uploads:** size and type limits. The Free plan has a 50 MB global Storage limit. Uploads go only through backend-issued signed URLs. The worker validates the file signature (magic bytes) and quarantines files that fail.
- **Audit:** write one `audit.access_log` row per PHI access, in the same transaction.
- **Rate limiting and lockout:** add these before any public exposure.
- **CSP:** not set in Phase 1, because Swagger UI at `/docs` loads assets from a CDN. Add a strict CSP for API responses once docs are separated, or self-host the Swagger assets.

## 4. Known limitations (Phase 1)

- Redaction is pattern-based and is a safety net only. Code must not log clinical content or identifiers in the first place.
- `/docs` (development only) loads Swagger UI JavaScript and CSS from `cdn.jsdelivr.net`. This is acceptable for local development and is not used in production.
- There is no TLS in the process. TLS terminates at the deployment edge (proxy or load balancer), which is still to be designed.
- Starlette warns that its `TestClient` with `httpx` is deprecated in favour of `httpx2`. This affects tests only. Track it when Starlette or FastAPI change.
