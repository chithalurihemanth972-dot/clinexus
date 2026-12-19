# CLINEXUS Database: Pending Tasks and Consequences

**Status as of 2026-12-19:** database schema work is **paused**, and the backend has started (`prompts/CLINEXUS_Backend_Phase_1_Foundation.md`).

**Nothing in this file has been applied to the live Supabase project.** Every migration listed below is a local file only and has **never been executed**, so it has not been checked for syntax or behaviour.

Live project: `clinexus`, ref `nqipaznvhutdiboekwyi`, Mumbai, Free plan. It is in the **second** Supabase account. **Never touch AgriShield**, which is in the first account.

---

## 1. What is done

### 1.1 Live, verified (earlier phase)

These three migrations were applied through the SQL Editor:

| Migration | Change | Status |
|---|---|---|
| `20261219000100` | pgvector 0.8.2 in `extensions` | Applied, verified |
| `20261219000200` | Private bucket `clinical-documents` | Applied, verified |
| `20261219000300` | `rls_auto_enable()` EXECUTE revoked | Applied, verified |

Other verified state: Security Advisor shows 0 findings.

### 1.2 Local only (written, NOT applied, NOT executed)

| Area | Path | Contents |
|---|---|---|
| Migrations | `supabase/migrations/20261219100000` … `20261219101600` (17 files) | See the breakdown below |
| Deferred SQL | `supabase/deferred/pgaudit_enable.sql` | pgaudit activation (O8). Outside `migrations/`, so `db push` never runs it. |
| Rollback | `supabase/rollback/rollback_clinical_schema.sql` | Destructive. Refuses to run if any table has rows. |
| Tests | `supabase/tests/_helpers.sql`, `_fixtures.sql`, `01_structure_and_privileges.sql`, `02_rls_api.sql` | Synthetic data. Each file runs in a transaction that rolls back. |
| Docs | `docs/database/TABLE_SPECIFICATIONS.md` | Updated for O1–O9 and the Hugging Face OCR provenance |

The 17 migrations contain:
- schemas and 4 roles
- `pg_trgm`
- helper functions
- 25 tables
- integrity triggers
- the two-person merge and unmerge functions
- grants
- RLS policies
- views
- the bucket MIME update

A global rename also ran across all `docs/database/*.md`:
- `ocr_text` → `page_text`
- `ocr_version` → `text_version`
- `ocr_run_id` → `text_run_id`
- `read_review` → `read_write`
- `app_reviewable_patient_ids` → `app_writable_patient_ids`

---

## 2. Pending tasks, in order, with the consequences of doing each

### P1. Finish the remaining test files (local only)

**Task:** write the rest of the suite under `supabase/tests/`:

| File | Covers |
|---|---|
| `03_rls_worker.sql` | V11: one patient per transaction; cannot resolve conflicts; cannot set human evidence statuses |
| `04_integrity.sql` | V12 to V15: composite FKs; temporal CHECKs; immutability; conflict resolution rules; NIfTI CHECKs; pinned Hugging Face revision; text-provenance CHECKs; DICOM same-patient trigger; evidence-required trigger |
| `05_identity_merge.sql` | O3 and V16: identity column limits; two-person approve and merge; exact unmerge back to the same row counts; copied grants revoked |
| `06_timeline_view.sql` | V17: granted patients only; undated events flagged, never given the document date |
| `07_audit_log.sql` | V19: writers insert only; auditor reads only |
| `08_performance.sql` | V18: about 50k synthetic events across about 100 synthetic patients; `EXPLAIN` should use `ce_timeline_idx` |
| `README.md` | How to run the suite; V1 and V3 are manual dashboard / REST checks |

**Consequences:** none for the live project, because these are files only. Until they exist, V11–V19 cannot be verified.

---

### P2. Update the remaining design docs (local only)

| Doc | Change needed |
|---|---|
| `SECURITY_ARCHITECTURE.md` | Grant matrix §4.2 to match M14. RBAC §5.3: O3 two-person rule and O6 patient scope. Policies §6 to match M15, including the tightened audit-insert checks. O2: disable the Data API. Hosted OCR inference means PHI leaves the platform. |
| `DATABASE_IMPLEMENTATION_PLAN.md` | O1–O9 marked as decided. Real migration file names (17 files). A0 = done, A1 = in progress. CLI migration-repair steps. |
| `ENTITY_RELATIONSHIP_DESIGN.md` §8 | The two-person state machine; the `merge_snapshot` jsonb (replaces `moved_document_ids` / `moved_manual_event_ids`); unmerge fails closed instead of using `needs_review` |
| `DATABASE_ARCHITECTURE.md` | Text acquisition (PyMuPDF / Hugging Face OCR / OpenCV); no OCR-model table; Free-plan 50 MB limit |
| `RAG_READINESS.md` | Wording: "OCR version" → "page text version" |
| `INFRASTRUCTURE_REPORT.md` | Note that the §8 folder-based storage-policy draft is superseded (zero `storage.objects` policies) |
| `TABLE_SPECIFICATIONS.md` | Add to conventions: actor FKs to `profiles` are deliberately not indexed, because profiles are never deleted. Table 8: `merge_snapshot`, `unmerge_requested` status, `unmerged_by`. `upload_channel` gains `clinician`. The status line should read `20261219100000+` instead of `20261220*`. |

**Consequences:** none for the live project. Until this is done, the docs and the SQL disagree in the places listed, and **the SQL is the more recent of the two**.

---

### P3. Offline syntax check (optional, needs your permission)

**Task:** `pip install pglast`, which downloads from PyPI. Then parse all 17 migration files offline.

**Consequences:**
- It catches SQL syntax errors before anything touches Supabase.
- It cannot check behaviour, privileges or Supabase-specific rules. Only a real Postgres run does that.

---

### P4. Your review of the migrations (gate A1)

**Task:** you read every migration, especially the security-sensitive operations in §3.

**Consequences:** nothing runs until you approve. You can reject or change any decision at no cost now. After data exists, changes are forward-only.

---

### P5. Supabase CLI setup (decision O9; you do this)

```bash
supabase login
supabase init        # in C:\EpochZero, if supabase/config.toml does not exist yet
supabase link --project-ref nqipaznvhutdiboekwyi
supabase migration repair --status applied 20261219000100 20261219000200 20261219000300
supabase migration list
```

**Consequences:**
- `link` stores project info under `supabase/.temp/`, which is git-ignored.
- `migration repair` only writes history rows into `supabase_migrations.schema_migrations`, so the CLI knows the first three migrations are already applied. It changes no schema. If you skip it, `db push` re-runs them. They are idempotent, so nothing breaks, but the history will be messy.
- **Risk:** linking to the wrong project. Confirm that the ref is `nqipaznvhutdiboekwyi` and the account is the second one, not AgriShield.

---

### P6. Apply migrations M01–M17 (gate A2; needs your separate approval)

**Task:**
1. `supabase db push --dry-run` first.
2. Then `supabase db push`.
3. Then verify after each step.

**Consequences:**

**On the live project:**
- Creates schemas `clinical` and `audit`, 25 tables, roles `clinexus_api`, `clinexus_worker`, `clinexus_identity` and `clinexus_auditor`, functions, triggers, policies and views.
- Enables `pg_trgm`.
- Changes the bucket's allowed MIME types (adds `application/octet-stream` and `application/gzip`).

**Security:**
- The four new LOGIN roles have **no password**, so nobody can log in as them until P7.
- All tables have RLS on from creation.
- No privilege at all goes to anon, authenticated or service_role.
- `octet-stream` is a generic MIME type. It is safe only with backend-signed uploads plus file-signature validation in the worker.

**Failure modes:**
- Migrations are **not idempotent by design**. A file that fails part-way leaves the schema partly created. The CLI runs each file in its own transaction, so a failing file rolls back on its own, but the earlier files stay applied.
- This has never been executed, so expect some first-run fixes.

**To undo:**
- `supabase/rollback/rollback_clinical_schema.sql` works **only while the tables are empty**. It drops both schemas and the four roles.
- Then run `supabase migration repair --status reverted`.

**Free plan:**
- The schema is small, so the extra size is negligible.
- Nano compute: the 50k-row performance test is slow but fine, and it rolls back.

---

### P7. Set role passwords (gate A3; only you do this)

```sql
-- in psql, connected as postgres; never in a file, chat or migration
\password clinexus_api
\password clinexus_worker
\password clinexus_identity
\password clinexus_auditor
```

**Consequences:**
- The roles become able to log in, as `clinexus_api.nqipaznvhutdiboekwyi` through Supavisor.
- Store the passwords **only** in a secret manager or a local `.env` that is git-ignored.
- A leaked `clinexus_api` password gives RLS-scoped access. RLS still requires `app.profile_id`, but an attacker can set that, so rotate immediately on any leak.

---

### P8. Run the verification suite (gate A4)

```bash
psql "<session-pooler DSN as postgres>" -v ON_ERROR_STOP=1 -f supabase/tests/01_structure_and_privileges.sql
# … 02 to 08
```

**Consequences:**
- Every file ends in `ROLLBACK`, so nothing persists.
- The tests insert synthetic rows into `auth.users` **inside the transaction**. **Unverified:** the platform may forbid this (validation item A1). If it does, the fixtures fail at the first insert and need another approach. Either way, no data is left behind.
- The tests temporarily `GRANT clinexus_* TO postgres` (rolled back).
- The results go into `docs/database/DATABASE_VERIFICATION_REPORT.md`.

---

### P9. Dashboard steps (each needs your approval)

| Step | Consequence |
|---|---|
| **O2: disable the Data API** (Settings → API) | Stops PostgREST (REST) and GraphQL for the whole project. React must use only Supabase Auth plus FastAPI. Auth reportedly keeps working. **The effect on Storage is not confirmed**, so test signed upload and download afterwards. It can be turned back on. |
| Check *Auth → JWT Keys* for asymmetric signing | If the project still uses the legacy HS256 secret, migrate before FastAPI verifies JWTs. Rotating keys signs out existing sessions. |
| Leaked-password protection | Only available on Pro. It failed on Free earlier and is still pending. |

---

### P10. pgaudit (decision O8; before any real data)

**Task:** run `supabase/deferred/pgaudit_enable.sql` after your approval and the G0 decision.

**Consequences:**
- Statement text from `clinexus_identity` (read and write) and DDL/role changes go to the Postgres logs.
- More log volume.
- Log retention depends on the plan.
- `log_parameter` stays off, so values are not logged.

---

### P11. Gate G0: compliance (you and legal; blocks all real patient data)

**Task:** plan upgrade, a BAA or HIPAA add-on and/or a DPDP assessment, PITR backups, and retention periods (O7).

**Consequences:**
- Until G0: **synthetic data only** (O1).
- Hosted Hugging Face inference (`hf_inference_*`) and any external LLM (for example Gemini) send PHI off-platform and are **not allowed with real data** until the provider is approved.

---

### P12. Align the OCR provenance columns with LiteParse (local migration edit; before P6)

**Background:** the backend now does OCR with LiteParse + OCRia-nano (`docs/backend/OCR_LITEPARSE_INTEGRATION.md`). Migration M06 was written for Hugging Face OCR, so the current design cannot record a LiteParse run.

**What does not fit:**
- `extraction_runs.provider` has no `'liteparse'` value.
- `extraction_runs_hf_pin_ck` pins only `huggingface` models to a 40-hex `model_revision`. LiteParse exposes a package version (`1.5.2`), not a commit hash.
- `inference_method = 'local'` fits as is.

**To do:**
1. Edit the unapplied M06: add `'liteparse'` to the provider CHECK.
2. Add a check that a `liteparse` run must store `model_repository = 'ocria-nano'` and a semver `model_version`.
3. Re-run the P1 tests.

**Consequence if skipped:** after P6, the backend cannot insert OCR runs. It would have to mislabel them as `provider='other'`, which loses provenance.

**Consequence of doing it:** a schema change to one CHECK constraint. Nothing is live yet, so there is no data to migrate.

## 3. Security-sensitive operations awaiting your approval

| # | File | Operation | Why it is sensitive |
|---|---|---|---|
| 1 | `…100000_clinical_schemas_and_roles.sql` | `CREATE ROLE` ×4 (LOGIN, no password, NOINHERIT, NOBYPASSRLS, connection limits); `REVOKE ALL` on schemas from public, anon, authenticated, service_role; `ALTER DEFAULT PRIVILEGES … REVOKE EXECUTE … FROM PUBLIC` | New database identities and default privileges |
| 2 | `…100100_enable_pg_trgm.sql` | `CREATE EXTENSION pg_trgm` in `extensions` | Extension install |
| 3 | `…100300_identity_and_access_tables.sql` | `profiles.id` FK to `auth.users` with `ON DELETE RESTRICT` | Deleting an Auth user fails while a profile exists. You deactivate instead of deleting. |
| 4 | `…101100_integrity_triggers.sql` | Triggers write to `audit.access_log`; the match-workflow trigger enforces the two-person rule | Audit and authorization logic inside the database |
| 5 | `…101200_merge_functions.sql` | `merge_patients` / `unmerge_patients` re-point `patient_id` across 13 tables and **copy access grants** from the merged patient to the surviving one. They are SECURITY INVOKER. | Moves PHI between patient records. Copying grants widens who can see the surviving record. |
| 6 | `…101300_grants.sql` | The full grant matrix, including the cross-patient identity-column read for `clinexus_identity` (O3) | Defines every privilege |
| 7 | `…101400_rls_policies.sql` | About 150 policies. The single `USING (true)` is the auditor's read of `audit.access_log`. | Defines row access |
| 8 | `…101600_bucket_nifti_mime_types.sql` | Adds `application/octet-stream` and `application/gzip` to the private bucket | A generic MIME type is now allowed (mitigated by signed uploads and signature checks) |
| 9 | `deferred/pgaudit_enable.sql` | `CREATE EXTENSION pgaudit`; `ALTER ROLE … SET pgaudit.log` | Logging configuration |
| 10 | `rollback/rollback_clinical_schema.sql` | `DROP SCHEMA … CASCADE`; `DROP ROLE` | Destructive (guarded by an empty-table check) |

## 4. Decisions I made that you should confirm

1. **Patients see their own original documents** (O6). This is my interpretation. The alternative is no document access for patients.
2. **Merge copies the merged patient's active grants** to the surviving patient, and unmerge revokes them again. The alternative is that a records officer re-grants access manually.
3. **Unmerge is exact or nothing.** It moves back only the rows that were snapshotted. If anything created after the merge links both patients, the deferred FKs abort the whole unmerge, and a records officer resolves it by hand. The earlier design said `needs_review`.
4. **Bucket `file_size_limit` stays NULL.** The bucket inherits the Free plan's 50 MB global limit (verified in the Supabase docs). Studies over 50 MB are rejected until the plan changes.
5. **Actor FKs to `profiles` are not indexed**, because profiles are never deleted. This deviates from the original "index every FK" convention.
6. **The timeline date prefers `event_date_start`** (the stated local date) over `event_datetime::date`, which uses the UTC session time zone.
7. **A records officer can grant themselves `records_management` on any patient.** Limiting this to their affiliated hospitals is enforced in FastAPI, not in RLS.
8. **Backend prompt vs. the database security design:** the backend prompt reserves `SUPABASE_SERVICE_ROLE_KEY` and `GEMINI_API_KEY`. The database design has FastAPI connect as `clinexus_api` (RLS-scoped) and **never** with `service_role`, which bypasses RLS. Gemini with real PHI is blocked until G0.
