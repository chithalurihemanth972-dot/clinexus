# CLINEXUS Backend Implementation Plan

Each phase needs your approval before it starts.
- **Phase 1 is complete.**
- **Phase 6a (the OCR text-acquisition core) is done ahead of order, at your request.**
- Phase 2 has not started.

| Phase | Scope | Depends on | Status |
|---|---|---|---|
| **1. Foundation** | App factory, typed config, JSON logging with redaction, request ids, error envelope, CORS, health, tests | — | **Done** (39 tests passing) |
| 2. Authentication | Supabase JWT verification (JWKS, asymmetric only, `aal2` for staff); profile/role load from `clinical.profiles`; `401`/`403` contracts | Database migrations applied (A2); role passwords set (A3); JWT signing keys confirmed asymmetric | Not started |
| 3. Persistence foundation | `infrastructure/repositories` (asyncpg pool as `clinexus_api` through Supavisor, `statement_cache_size=0`); the transaction-local `app.*` context per request; audit writer; repository interfaces in `domain` | Phase 2; verification suite A4 passed | Not started |
| 4. Patients | Patient registration (records officer), identifier management, access grants; contracts and tests per the RBAC matrix | Phase 3 | Not started |
| 5. Documents | Signed upload/download URLs, upload validation (MIME + magic bytes, 50 MB Free-plan limit), document metadata | Phase 4; Storage signed-URL flow verified after the O2 Data API decision | Not started |
| 6a. Text acquisition core | PyMuPDF text layer; LiteParse + OCRia-nano 1.5.2 (local CPU); per-page routing; typed provenance; safe errors | — | **Done** (112 tests, real OCR verified on synthetic docs) |
| 6b. Text acquisition worker | Job queue and states, `POST /documents/{id}/extract`, persistence to `extraction_runs` / `document_pages` | Phases 2–5; database P12 | Not started |
| 7. Extraction and reconstruction | Entity extraction, normalization, temporal resolution, evidence matching, conflict detection, timeline API | Phase 6; G0 before any external LLM gets real data | Not started |
| 8. RAG | Chunks, embeddings, hybrid retrieval | RAG_READINESS.md decisions R1–R7 | Not started |

## Rules that hold across all phases

- Synthetic data only until compliance gate G0 (decision O1).
- No live Supabase change without your separate approval. Database work resumes from `docs/database/PENDING_TASKS.md`.
- New dependencies are added only in the phase that needs them: no ML, OCR, DICOM, vector or agent frameworks earlier.
- Every phase ships with tests, an updated `API_CONTRACTS.md`, and an updated `BACKEND_SECURITY.md`.
