# CLINEXUS: Database Implementation Plan

**Status:** PLAN. **Nothing below runs until you approve it.** This phase produced documentation only. No SQL was executed and no Supabase setting was changed.

---

## 1. Approval gates

| Gate | What happens | Who | Blocks |
|---|---|---|---|
| **A0 (now)** | Review these 6 documents. Answer the open decisions in §2. | You | Writing the migration SQL |
| **A1** | Claude writes the migration and test SQL files locally under `supabase/migrations/` and `supabase/tests/`. You review them. | Claude → you | Applying anything |
| **A2** | Apply the migrations to `clinexus`, through the SQL Editor or the Supabase CLI (decision O9), in order, verifying each one | Claude, with your go-ahead | Role passwords |
| **A3** | Set the role passwords out-of-band and store them in the secret manager (SECURITY_ARCHITECTURE.md §8) | **You** (Claude never handles them) | Backend connection |
| **A4** | Run the verification suite (§5). Publish the results report. | Claude → you | FastAPI development |
| **G0** | Compliance: plan upgrade, BAA/HIPAA add-on and/or DPDP assessment, PITR, retention policy | You and legal | **Any real patient data.** Synthetic data only until then. |

## 2. Open decisions (needed at A0 unless marked)

| # | Decision | Recommendation |
|---|---|---|
| O1 | Compliance path and plan (gate G0) | Required before real PHI. Schema work can proceed on Free with synthetic data. |
| O2 | Turn off the Data API entirely? | **Yes**, if nothing needs PostgREST. React uses Auth and FastAPI only. |
| O3 | Approve the `clinexus_identity` role's cross-patient **identity-only** read for duplicate search, and the two-person rule for merges | **Approve both.** Identity resolution can't work without it. It is column-limited and audited. |
| O4 | Enable the `pg_trgm` extension (fuzzy name matching for duplicate detection) | **Yes**, in the `extensions` schema |
| O5 | NIfTI MIME type and bucket `file_size_limit` | `application/gzip` for `.nii.gz` plus `application/octet-stream` for `.nii` behind a magic-byte check. The size limit depends on the plan. |
| O6 | Patient-facing scope: may patients upload? See unreviewed extractions? See AI explanations? | Start **read-only, reviewed items only, no AI**. Revisit later. |
| O7 | Retention periods for documents and audit (can wait until G0) | Legal input needed |
| O8 | Enable `pgaudit` for DDL and role changes (can wait until G0) | **Yes**, before real data |
| O9 | Migration tooling: SQL Editor or Supabase CLI (`supabase db push` against the remote project) | **CLI.** It tracks applied migrations. It needs installing plus `supabase login`/`link`, run by you. |

## 3. Migration sequence

All files are additive and idempotent where possible (`if not exists`). RLS is **enabled in the same migration that creates each table**. With RLS on and no policies, non-owners are denied everything until the policy migration runs, which is a safe interim state.

| # | File (indicative name) | Contents |
|---|---|---|
| M01 | `…_clinical_schemas_and_roles.sql` | `create schema clinical, audit`. Create roles `clinexus_api`, `clinexus_worker`, `clinexus_identity` and `clinexus_auditor` with `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION`, connection limits, timeouts, **no password**. Revoke all from `public, anon, authenticated, service_role`. `alter default privileges … revoke execute on functions from public`. |
| M02 | `…_helper_functions.sql` | `app_profile_id`, `app_role`, `app_job_patient_id`, `app_merge_source`, `app_merge_target`, `tg_set_updated_at`. All SECURITY INVOKER with `search_path = ''`. |
| M03 | `…_identity_and_access.sql` | `hospitals`, `patients`, `profiles` (FK to `auth.users`), `staff_hospital_affiliations`, `patient_access_grants`, `patient_identifiers`, `patient_match_candidates`. Then the deferred FK `patients.created_by → profiles`. `pg_trgm` index if O4 is approved. |
| M04 | `…_access_functions.sql` | `app_accessible_patient_ids()`, `app_writable_patient_ids()` (these need M03's tables) |
| M05 | `…_documents.sql` | `documents`, `extraction_runs`, `document_pages`, `document_artifacts`, `hospital_document_references`. Plus the FK `patient_match_candidates.detected_by_run_id`. |
| M06 | `…_clinical_events.sql` | `clinical_events` and the 5 subtype tables |
| M07 | `…_relationships_conflicts.sql` | `conflicts`, `conflict_events`, `event_relationships` |
| M08 | `…_evidence.sql` | `evidence` |
| M09 | `…_ai_explanations.sql` | `ai_explanations`, `ai_explanation_events` |
| M10 | `…_audit_log.sql` | `audit.access_log` + BRIN and B-tree indexes |
| M11 | `…_integrity_triggers.sql` | immutability triggers (documents, evidence, AI), constraint triggers (canonical-is-canonical, conflict has ≥ 2 events, extracted event has evidence, DICOM document in the same patient, merge target active), `updated_at` triggers |
| M12 | `…_grants.sql` | The exact grant matrix (SECURITY_ARCHITECTURE.md §4.2): table-level and column-level, sequence usage, function EXECUTE |
| M13 | `…_rls_policies.sql` | All policies (SECURITY_ARCHITECTURE.md §6), with role-specific `TO` clauses only |
| M14 | `…_views.sql` | `v_patient_timeline`, `v_review_queue` with `security_invoker = true`, granted to `clinexus_api` |

Not in scope: RAG tables (RAG_READINESS.md), `pgaudit`, and any change to Storage, Auth or the Data API (separate, approved steps).

**Rollback.** Each migration has a reverse script (`down/…`) that is valid **only while the tables hold no data**. Once real data exists, changes are forward-only.

## 4. Post-migration manual steps (owner)

1. Set passwords for the four roles out-of-band (psql `\password <role>`), and record them in the secret manager.
2. Confirm under *Auth → JWT Keys* that asymmetric signing is in use.
3. If O2 is approved, disable the Data API. Otherwise confirm *Exposed schemas* = `public, graphql_public`.
4. Install the Supabase CLI and link the project, if O9 is approved.

## 5. Verification suite (A4)

Tests run as SQL scripts in transactions that **roll back**. They use **synthetic** patients ("Test Patient A/B"), so no real data is involved and nothing persists. Role-switch tests need `postgres` to be able to `SET ROLE` to the app roles (`grant clinexus_api to postgres with inherit false, set true` and so on). That is checked during A1.

| # | Test | Expected |
|---|---|---|
| V1 | Security Advisor | 0 errors, 0 warnings |
| V2 | `has_schema_privilege(r, 'clinical', 'usage')` for `anon`, `authenticated`, `service_role` | all `false` |
| V3 | REST request with the publishable key and `Accept-Profile: clinical` | rejected (schema not exposed) |
| V4 | Every table in `clinical` and `audit` has `relrowsecurity = true` | all true |
| V5 | No policy on a PHI table has the predicate `true` | 0 rows (`audit.access_log` excepted) |
| V6 | Generated privilege matrix equals the documented matrix (§4.2). No DELETE or TRUNCATE for app roles. | exact match |
| V7 | As `clinexus_api` with **no** `app.*` settings: `select count(*)` on every table | 0 rows everywhere (fails closed) |
| V8 | Doctor granted patient A: reads A's events and evidence, sees 0 rows for B, and an insert for B fails WITH CHECK | pass |
| V9 | Records officer: reads A's documents, gets 0 rows from `clinical_events` | pass |
| V10 | Expired, revoked or deactivated cases: grant past `expires_at`, `revoked_at` set, `profiles.is_active = false` | 0 rows each |
| V11 | Worker with `job_patient_id = A`: cannot see B. `UPDATE conflicts SET status` → permission denied. Setting evidence `human_confirmed` → policy violation. | pass |
| V12 | Composite FKs: evidence for A citing B's document → FK violation. A relationship across patients → FK violation. A `medications` row on a `condition` event → FK violation. | pass |
| V13 | Temporal CHECKs: `precision='unknown'` with a date → violation. `basis='relative_to_document_date'` without `date_original_text` → violation. `precision='month'` without `event_date_start` → violation. | pass |
| V14 | Immutability: changing `documents.storage_path`, `sha256` or `evidence.supporting_text` → error | pass |
| V15 | Conflicts: resolving without notes or a reviewer → violation. A reviewer other than the caller → policy violation. | pass |
| V16 | Merge B→A, then unmerge, on synthetic data (deferred FKs; all rows re-pointed; the snapshot restores them) | row counts per patient restored exactly |
| V17 | `v_patient_timeline` as a doctor shows only granted patients, and undated events are flagged rather than dated | pass |
| V18 | `EXPLAIN` of the timeline query on about 50k synthetic events uses `(patient_id, event_date_start)` | index scan |
| V19 | `audit.access_log`: insert works for writers, and SELECT/UPDATE/DELETE → permission denied for writers | pass |

The results go into `docs/database/DATABASE_VERIFICATION_REPORT.md` with COMPLETED / VERIFIED / FAILED status per test.

## 6. What changes for the next phases

| Phase | Depends on |
|---|---|
| FastAPI backend | A4 passed, role passwords set (A3), JWT key check |
| Ingestion and OCR worker | `clinexus_worker` and the Storage signed-URL flow |
| Extraction / normalization | `extraction_runs`, `clinical_events`, `evidence` |
| React frontend | FastAPI endpoints only. No database or Data API access. |
| RAG | RAG_READINESS.md decisions R1–R7, then a separate migration set |
| Real patient data | **G0** |

## 7. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Composite-FK and merge complexity | V16 is covered before any data. The merge is a single, tested code path. |
| RLS performance with set-returning helpers | `(select …)` wrapping, `patient_id` indexes, V18 benchmark |
| Supavisor rejects a custom role (seen in community reports) | Use SCRAM passwords, the `role.project_ref` username and an explicit `/postgres` database. Fall back to session mode on port 5432 if needed. Tested at A3/A4. |
| Over-strict CHECKs block legitimate extraction output | The pipeline writes `unknown` precision rather than guessing. Rejected rows are logged against the run. CHECK lists are extended by migration. |
| Free-plan limits (Nano compute, no PITR) | Synthetic data only until G0 |
