# CLINEXUS: Database Architecture

**Status:** DESIGN. Not implemented and awaiting approval.
**Date:** 2026-12-19
**Target:** Supabase project `clinexus` (`nqipaznvhutdiboekwyi`), Mumbai `ap-south-1`, PostgreSQL 17.12, pgvector 0.8.2

Companion documents:
- [ENTITY_RELATIONSHIP_DESIGN.md](ENTITY_RELATIONSHIP_DESIGN.md): ER diagrams and how tables relate
- [TABLE_SPECIFICATIONS.md](TABLE_SPECIFICATIONS.md): column-level specification of every table
- [SECURITY_ARCHITECTURE.md](SECURITY_ARCHITECTURE.md): roles, grants, RLS, FastAPI auth, storage, audit
- [RAG_READINESS.md](RAG_READINESS.md): future chunk and embedding design (nothing created now)
- [DATABASE_IMPLEMENTATION_PLAN.md](DATABASE_IMPLEMENTATION_PLAN.md): migration order, tests, approval gates

---

## 1. Starting point (verified 2026-12-19, not re-queried in this design phase)

| Item | State |
|---|---|
| Application tables | none (0 in `public`, no `clinical` schema yet) |
| Users | 0 |
| Extensions | `vector 0.8.2`, `pgcrypto`, `uuid-ossp`, `pg_stat_statements` in `extensions`. `supabase_vault` in `vault`. |
| Storage | private bucket `clinical-documents`, 0 objects, 0 storage policies, RLS on |
| Data API | enabled. Automatic table exposure **off**. Automatic RLS **on** (applies to `public` only). |
| Security Advisor | 0 errors, 0 warnings |
| Plan | Free. **No real PHI until the compliance prerequisites are met** (see the implementation plan, gate G0). |

This design adds to the existing setup. It does not recreate the bucket, pgvector or any setting.

## 2. Architectural principles

1. **Clinical data is never reachable from the browser.** All PHI lives in a private `clinical` schema. That schema is not in the Data API's exposed schemas and has no grants to `anon`, `authenticated` or `service_role`. React talks only to Supabase Auth (for login) and to FastAPI.
2. **FastAPI is the only door.** It connects as dedicated least-privilege Postgres roles (`clinexus_api`, `clinexus_worker`, `clinexus_identity`), never as `postgres`. It never uses the Supabase secret key for database access. The secret key is used only for the Storage API.
3. **Defence in depth.** Authorization is checked in FastAPI (role permissions and patient scope). Database grants limit *what* each service role can do. RLS limits *which patients' rows* a transaction can touch. Each layer catches failures of the one above it.
4. **Sources are immutable and facts carry provenance.** Original documents are never modified or overwritten. Every extracted claim points to its document, page, verbatim text, extraction run and confidence.
5. **No silent inference.** A missing date stays missing, with its precision recorded as `unknown`. Contradictions are recorded, never auto-resolved. Patients are never auto-merged.
6. **Machine output is kept apart from clinical facts.** AI explanations live in their own tables, and clinical tables never reference them as a source of truth.
7. **Relational core, JSONB only at the edges.** Clinical values (codes, doses, lab values, dates) are typed columns. JSONB is used only for open-ended metadata such as DICOM header summaries, model parameters and bounding boxes.
8. **Corrections over updates.** Clinical assertions are corrected by superseding them (`record_status = 'superseded'` plus a pointer to the replacement), not by editing in place, so the history is reconstructible.

## 3. Schema layout

| Schema | Purpose | Exposed to Data API | Who can use it |
|---|---|---|---|
| `clinical` | All patient, document, clinical, evidence, AI and profile tables | **No** | `clinexus_api`, `clinexus_worker`, `clinexus_identity` (explicit table- and column-level grants) |
| `audit` | Append-only access and activity log | **No** | `clinexus_api` / `clinexus_worker`: INSERT only. `clinexus_auditor`: SELECT only. |
| `public` | Left empty of PHI. Reserved for any future non-sensitive public API surface. | Yes (Supabase default) | none today |
| `extensions` | `vector`, `pgcrypto`, … (existing) | — | — |
| `storage`, `auth` | Supabase-managed | — | — |

> **Profiles live in `clinical`, not `public`.** The common Supabase pattern of `public.profiles` assumes the frontend reads profiles through the Data API. CLINEXUS does not, and a profile carries authorization data (role, linked patient), so it belongs behind FastAPI.

## 4. Modules and tables

25 tables in total: 24 in `clinical` and 1 in `audit`. Full specifications are in TABLE_SPECIFICATIONS.md.

| Module | Tables | Notes |
|---|---|---|
| **I. Users and access** | `profiles`, `staff_hospital_affiliations`, `patient_access_grants` | Role is held in a server-controlled table. Patient scope is held in explicit grants. |
| **A. Patients** | `patients`, `patient_identifiers`, `patient_match_candidates` | Internal UUID, many hospital identifiers, duplicate detection, merges only after human review |
| **B. Hospitals** | `hospitals`, `hospital_document_references` | Many hospitals per patient, and each hospital's own references (accession, report and encounter numbers) |
| **C. Documents** | `documents`, `document_pages`, `document_artifacts`, `extraction_runs` | The original is kept apart from derived files. Every processing run is versioned. |
| **D. Clinical events** | `clinical_events` + 1:1 subtypes `conditions`, `medications`, `allergies`, `investigations`, `imaging_studies` | Supertype/subtype design: shared temporal, negation and provenance columns, plus typed detail columns per subtype |
| **E. Relationships** | `event_relationships` | Typed edges between events (or from an event to a document), with provenance |
| **F. Conflicts** | `conflicts`, `conflict_events` | A review workflow. Detectors can open a conflict but cannot resolve it (enforced by column grants). |
| **G. Evidence** | `evidence` | Links a claim to a document, page, character span and verbatim text. "Verification" means *matches the source*, not *clinically true*. |
| **H. AI** | `ai_explanations`, `ai_explanation_events` | Model, provider, version and prompt version recorded. Explanations go stale when their inputs change. |
| **Audit** | `audit.access_log` | Append-only. No PHI values in it, only references. |
| **RAG (future)** | `embedding_models`, `document_chunks`, `document_embeddings` | Design only (RAG_READINESS.md). Not created in this phase. |

## 5. Key design decisions

| # | Decision | Alternatives considered | Why |
|---|---|---|---|
| D1 | Private `clinical` schema, reached only by FastAPI over a pooled Postgres connection | Expose it through the Data API with RLS | Takes away the whole PHI surface reachable from the browser. RLS stays as a second layer rather than the only one. |
| D2 | Dedicated LOGIN roles: `clinexus_api` (request path), `clinexus_worker` (pipeline, one patient per transaction), `clinexus_identity` (identity search and merge only), `clinexus_auditor` (read audit) | A single `postgres` connection, or the service-role key | `postgres` bypasses RLS as table owner and the service role bypasses RLS. Separate roles allow per-role grants, narrow blast radius and auditing. |
| D3 | `patient_id` repeated on every patient-owned table, with **composite foreign keys** `(x_id, patient_id)` | Derive the patient through joins | Makes it structurally impossible for a child row to belong to a different patient than its parent. Gives RLS and patient-scoped retrieval a single indexed predicate. |
| D4 | Clinical events as **assertions per source document**, grouped by `canonical_event_id` | One merged "fact" row per clinical concept | Keeps a one-to-one tie between assertion and evidence. Deduplication is reversible and reviewable. Contradictions between assertions stay visible. |
| D5 | Supertype `clinical_events` plus 1:1 subtype tables | A single wide table, or JSONB detail | Shared timeline queries hit one table. Subtype values (dose, lab value, modality) are typed and constrained. The subtype is enforced with a composite FK on `(id, event_type)`. |
| D6 | Temporal model: `event_date_start`/`event_date_end` + `event_date_precision` + `event_date_basis` + verbatim `date_original_text` | One timestamp column | Represents "2019", "March 2021", "3 years ago" and "unknown" honestly. The basis records *how* a date was obtained, so nothing is silently inferred. |
| D7 | Patient merge **re-points** rows to the surviving patient inside one reviewed transaction. A merge record allows unmerge. | Keep the rows and resolve "patient clusters" at query time | Every query and RLS rule stays `patient_id = X`. The merge is rare, audited and human-approved. The storage path keeps the immutable `ingest_patient_id`, so files never move. |
| D8 | Vocabularies as `text` + `CHECK` constraints | Postgres `ENUM`, or lookup tables | Easy to extend in a migration (an ENUM value can't be dropped). Lookup tables would be over-engineering for closed lists. Code systems (SNOMED, LOINC) are kept as `(system, code, display)` columns. |
| D9 | RLS identity comes from transaction-local settings (`app.profile_id`, `app.role`, `app.job_patient_id`) set by FastAPI | Supabase JWT claims (`auth.uid()`) | FastAPI is the database client, not the user's JWT. Transaction-local settings work with Supavisor transaction pooling. The rules fail closed when a setting is missing. |
| D10 | Storage authorization only through backend-issued, short-lived signed URLs. **Zero** client storage policies. | Per-patient folder policies on `storage.objects` | Merges would make folder-based policies wrong. The database record, not the path, is the authority. This replaces the folder-policy draft in INFRASTRUCTURE_REPORT.md §8. |
| D11 | Corrections by superseding rows. No DELETE grants on clinical tables. | Update or delete in place | Keeps a complete history for clinical safety and audit. |

## 6. Data lifecycle

```
Upload ──► Validate ──► OCR ──► Extract ──► Normalize ──► Temporal ──► Relate ──► Detect ──► Review ──► Timeline
 (doc row)  (sha256,    (pages,  (events,    (codes)       (dates,      (event     conflicts  (human)    (view)
  signed    MIME sniff,  ocr_     evidence)                 precision)   relation-
  upload)   size)        version)                                        ships)
```

| Stage | Writes | State column |
|---|---|---|
| 1. Upload request | FastAPI inserts `documents` (`processing_status='pending_upload'`) and returns a signed upload URL for `{ingest_patient_id}/{document_id}/original/{uuid}.{ext}` | `processing_status` |
| 2. Upload confirmed | The worker checks that the object exists, computes SHA-256, sniffs magic bytes against the declared MIME, and records size → `queued` (or `quarantined`) | `processing_status` |
| 3. Identity check | Demographics extracted from the document are compared with the assigned patient. A mismatch → `identity_verification_status='mismatch_flagged'` and a `patient_match_candidates` row. **No automatic reassignment.** | `identity_verification_status` |
| 4. OCR | An `extraction_runs` row (`run_type='ocr'`), `document_pages` rows (OCR text, confidence, `text_version`) and `document_artifacts` (processed images or PDF) | `ocr_status` |
| 5. Extraction + normalization | An `extraction_runs` row with model and version, `clinical_events` + subtype rows, and `evidence` rows (page, span, verbatim text) | `extraction_status` |
| 6. Temporal resolution | Fills date columns **only** from stated text or an explicit relative anchor. Records the basis. Leaves the rest `unknown`. | — |
| 7. Relationships | `event_relationships` with origin, run and confidence, plus evidence where the text supports the link | — |
| 8. Deduplication | Sets `canonical_event_id` when assertions match with high confidence. It is reversible and reviewable. | — |
| 9. Conflict detection | `conflicts` + `conflict_events` (status `open`). The detector **cannot** resolve. | `conflicts.status` |
| 10. Review | Clinicians verify or reject events, confirm evidence matches, and resolve conflicts with notes | `review_status`, `source_match_status` |
| 11. Timeline | The `v_patient_timeline` view (security invoker) orders by stated dates. Undated events are shown separately and flagged. | — |
| Reprocessing | A new pipeline version means a new `extraction_runs` row. New assertions **supersede** old ones. Old rows and evidence are kept. | `record_status` |
| Re-OCR | Updates page text and increments `text_version`. Evidence matched against an older version is reset to `unverified`. | `text_version` |
| Patient merge / unmerge | A reviewed transaction re-points `patient_id` and records the moved documents (ERD §5) | `patient_match_candidates.status` |
| Retention | Soft delete (`deleted_at`). `legal_hold` blocks deletion. A purge job run by the owner only, after `retention_until`, removes storage objects and rows, and the purge is audited. Retention periods are a compliance decision. | `deleted_at`, `legal_hold`, `retention_until` |

## 7. Indexing strategy (summary)

- **Every patient-owned table:** a B-tree on `patient_id`, or a composite index led by `patient_id`. This is the RLS predicate and the retrieval path.
- **Timeline:** `clinical_events (patient_id, event_date_start)` and `(patient_id, event_type, event_date_start)`, filtered to active canonical rows.
- **Provenance lookups:** `(document_id)` on events, pages, artifacts and evidence. `(clinical_event_id)` on evidence. `(extraction_run_id)` on derived rows.
- **Work queues:** partial indexes such as `documents(processing_status) WHERE processing_status IN ('queued','processing')`, `conflicts(patient_id) WHERE status IN ('open','in_review')`, `clinical_events(patient_id) WHERE review_status='unreviewed'` and `evidence(...) WHERE source_match_status IN ('unverified','not_found')`.
- **Terminology:** `(concept_system, concept_code)` on events.
- **Identity:** a unique `(hospital_id, identifier_type, identifier_value) NULLS NOT DISTINCT` on identifiers. Name and date-of-birth matching indexes, with `pg_trgm` GIN if approved.
- **Text:** a GIN index on the generated `document_pages.text_tsv` for keyword search in the evidence UI. RAG chunk indexes are specified in RAG_READINESS.md.
- **Audit:** BRIN on `occurred_at` (append-only, time-ordered) plus B-trees on `(patient_id, occurred_at)` and `(actor_profile_id, occurred_at)`.
- Every foreign key column gets an index (Postgres does not create them automatically).

## 8. Scalability considerations

| Concern | Approach now | Later, when needed |
|---|---|---|
| UUID v4 write amplification | Fine at expected volume (PG 17 has no built-in `uuidv7()`) | Move to `uuidv7()` defaults after a PG 18 upgrade, which keeps PKs time-ordered |
| `clinical_events` / `evidence` growth | Patient-led composite indexes, partial indexes for queues | Hash-partition by `patient_id`. The composite FKs already include `patient_id`, which partitioning requires in the keys. |
| `audit.access_log` growth | BRIN plus a `bigint` identity key | Range-partition by month (pg_partman or pg_cron) and archive old partitions to cold storage |
| OCR text volume | Stored once per page. TOAST compresses it. | Move raw OCR to `document_artifacts` (Storage) and keep only chunked text in the database |
| Connection count | Supavisor transaction pooler (port 6543). asyncpg with `statement_cache_size=0`. | Dedicated pooler and a larger compute size |
| Read load (timeline and RAG) | Indexed patient-scoped queries | A read replica for analytics and RAG (paid plans) |
| Compute | Nano (Free) is enough for design and testing only | Size up before onboarding real data |

## 9. Explicit non-goals for this phase

No tables, roles, policies or migrations are created. No embeddings or vector dimensions are chosen. No users are created. No Supabase setting, Data API exposure or storage policy is changed. All of that waits for approval (DATABASE_IMPLEMENTATION_PLAN.md).
