# CLINEXUS: Security Architecture

**Status:** DESIGN. Awaiting approval. Nothing in this document has been applied.

Sources checked on 2026-12-19:
- Supabase docs: [Using custom schemas](https://supabase.com/docs/guides/api/using-custom-schemas), [Connecting to Postgres](https://supabase.com/docs/guides/database/connecting-to-postgres), [JWTs / JWKS](https://supabase.com/docs/guides/auth/jwts), [disabling prepared statements](https://supabase.com/docs/guides/troubleshooting/disabling-prepared-statements-qL8lEL)
- Supabase KB: [custom role inherits privileges that were not explicitly granted](https://supabase.com/kb/troubleshooting/custom-role-inherits-privileges-that-were-not-explicitly-granted)
- [Supabase changelog #45329](https://supabase.com/changelog/45329-breaking-change-tables-not-exposed-to-data-and-graphql-api-automatically)
- Community guidance: [custom LOGIN roles through Supavisor](https://github.com/orgs/supabase/discussions/51499)

---

## 1. Threat model (summary)

| Threat | Main control | Backstop |
|---|---|---|
| Browser or user reads another patient's data | Data never reachable from the browser (private schema). FastAPI patient-scope check. | RLS on every table |
| FastAPI bug (a missing `WHERE patient_id`, wrong ID) | RLS from transaction-local identity, failing closed | Audit log, review alerts |
| Stolen user JWT | Short JWT lifetime, MFA (aal2) for staff, per-request `is_active` check | Grant expiry, audit, anomaly alerts |
| Leaked application database credentials | Least-privilege roles (no DDL, no DELETE, no TRUNCATE, no BYPASSRLS), separate role per service | Rotation, network restrictions, audit |
| Compromised pipeline worker | Worker role scoped to **one patient per transaction**. It cannot read profiles or grants and cannot resolve conflicts. | Audit, run provenance |
| Leaked Supabase secret key | Used only for Storage. Bucket is private. No DB access through the Data API to clinical data. | Key rotation (new key system) |
| Dashboard or SQL Editor misuse | Minimal org membership, MFA on Supabase accounts | Platform audit logs, pgaudit (proposed) |
| AI output mistaken for fact | Separate tables, UI labelling, no FK from clinical tables to AI | Stale marking |
| Wrong-patient document (identity) | Identity verification step, no auto-merge | Mismatch flags, human review |

## 2. The layers (what each one is responsible for)

```
React (Supabase Auth login only, publishable key)
   │  HTTPS + user access token (JWT)
   ▼
FastAPI ── layer 1: authentication (verify JWT with JWKS, iss/aud/exp/aal; load profile; is_active)
        ── layer 2: authorization (RBAC matrix §5.3 + patient scope from patient_access_grants)
        ── sets transaction-local identity: app.profile_id, app.role, app.request_id
   │  Postgres via Supavisor, as clinexus_api / clinexus_worker / clinexus_identity
   ▼
Postgres ── layer 3: GRANTS (which tables and columns, which verbs)
         ── layer 4: RLS (which patients' rows, which roles)
         ── layer 5: constraints and triggers (data integrity, immutability, human-only resolution)
         ── audit.access_log (append-only)
```

> **Grants and RLS are different layers.** Grants decide whether a role can touch a table or column at all. RLS decides which rows it can touch. A role with no grant gets "permission denied" before RLS is ever evaluated. A role with a grant but no matching policy sees zero rows. CLINEXUS needs both, plus the FastAPI checks.

## 3. Schema-level restrictions

1. **Data API exposure.** `clinical` and `audit` are **never** added to *API settings → Exposed schemas*. Per the Supabase docs, a custom schema is reachable through the Data API only after it is exposed *and* granted. Neither will be done.
2. **No grants to Supabase API roles.** `anon`, `authenticated` and `service_role` receive nothing on `clinical` or `audit`: no USAGE, no table, sequence or function privileges. The migrations run explicit, idempotent revokes as a guard:
   ```sql
   revoke all on schema clinical, audit from public, anon, authenticated, service_role;
   revoke all on all tables    in schema clinical, audit from public, anon, authenticated, service_role;
   revoke all on all sequences in schema clinical, audit from public, anon, authenticated, service_role;
   revoke all on all functions in schema clinical, audit from public, anon, authenticated, service_role;
   ```
3. **`PUBLIC` function execution.** Postgres gives `PUBLIC` (every role, including future custom roles) EXECUTE on new functions. Per the Supabase KB this is the main cause of unintended privileges. The fix:
   ```sql
   alter default privileges for role postgres in schema clinical, audit
     revoke execute on functions from public;
   ```
   EXECUTE is then granted explicitly to the roles that need each function.
4. **The `public` schema stays free of PHI.** The project's automatic RLS trigger covers `public` only. RLS on `clinical` and `audit` is enabled explicitly in each table's migration.
5. **Recommended option (decision O2): turn off the Data API entirely** if nothing needs PostgREST. React uses only Auth and FastAPI. Storage and Auth do not depend on the Data API. This removes a whole attack surface.

## 4. Database roles and permissions

### 4.1 Roles

| Role | LOGIN | Used by | Scope | Attributes |
|---|---|---|---|---|
| `postgres` | yes (platform) | migrations and dashboard **only** | owner of all objects (bypasses RLS as owner) | never used by the application |
| `clinexus_api` | yes | FastAPI request path | grant-scoped patients, via RLS | `NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION`, `CONNECTION LIMIT` set, `statement_timeout = '15s'`, `idle_in_transaction_session_timeout = '30s'` |
| `clinexus_worker` | yes | OCR, extraction and detection workers | **one patient per transaction** (`app.job_patient_id`) | same attributes, `statement_timeout = '120s'` |
| `clinexus_identity` | yes | identity search, duplicate detection, merge and unmerge endpoints only | identity columns across patients (column grants). Re-points `patient_id` only for the two patients in a merge (GUC-scoped). | same attributes. Small dedicated pool. |
| `clinexus_auditor` | yes | compliance review tooling | `SELECT` on `audit.access_log` only | same attributes |

- No role is granted membership in `postgres`, `authenticated`, `service_role` or any other Supabase role. Membership would inherit all of that role's privileges.
- Passwords are set **outside migrations** (see §8), stored as SCRAM-SHA-256, and kept in the secret manager.
- Connections go through Supavisor with username `clinexus_api.nqipaznvhutdiboekwyi` and database `postgres`. The host is copied from the dashboard's Connect panel.

### 4.2 Grant matrix

`S` = SELECT, `I` = INSERT, `U(cols)` = UPDATE on the listed columns only. **No role gets DELETE or TRUNCATE on any clinical table.**

| Table | `clinexus_api` | `clinexus_worker` | `clinexus_identity` |
|---|---|---|---|
| profiles | S, I, U(display_name, is_active, mfa_required, deactivated_at, deactivated_by, professional_registration_number, role) | — | — |
| staff_hospital_affiliations | S, I, U(position_title, valid_to) | — | — |
| patient_access_grants | S, I, U(expires_at, revoked_at, revoked_by, revocation_reason) | — | S, I (copy grants on merge) |
| hospitals | S, I, U(all but id) | S | S |
| patients | S, I, U(demographic columns) | S | S(identity cols), U(status, merged_into_patient_id) |
| patient_identifiers | S, I, U(status, is_verified) | S | S, U(patient_id) |
| patient_match_candidates | S | S, I | S, I, U(status, review and merge columns) |
| documents | S, I, U(title, document_type, hospital_id, document_date*, identity_verification_status, legal_hold, retention_until, deleted_*) | S, U(processing_status, ocr_status, extraction_status, page_count, sha256, file_size_bytes, metadata, last_error, language, identity_match_score, identity_verification_status, document_date*) | S(id, patient_id), U(patient_id) |
| hospital_document_references | S, I | S, I | S(id, patient_id), U(patient_id) |
| document_pages | S | S, I, U(page_text, ocr_confidence, text_version, text_run_id, page_image_path, width_px, height_px) | S(id, patient_id), U(patient_id) |
| document_artifacts | S | S, I | S(id, patient_id), U(patient_id) |
| extraction_runs | S | S, I, U(status, started_at, finished_at, error_message) | S(id, patient_id), U(patient_id) |
| clinical_events | S, I, U(review_status, reviewed_by, reviewed_at, record_status, superseded_by_event_id, canonical_event_id) | S, I, U(record_status, superseded_by_event_id, canonical_event_id) | S(id, patient_id), U(patient_id) |
| conditions … imaging_studies | S, I | S, I | — |
| event_relationships | S, I, U(review_status, reviewed_by, reviewed_at, record_status) | S, I, U(record_status) | S(id, patient_id), U(patient_id) |
| conflicts | S, I, U(status, assigned_to, resolution_type, resolution_notes, reviewed_by, reviewed_at) | S, I | S(id, patient_id), U(patient_id) |
| conflict_events | S, I | S, I | S(…), U(patient_id) |
| evidence | S, I, U(source_match_status, source_match_score, source_match_method, verified_by, verified_at) | S, I, U(source_match_status, source_match_score, source_match_method) | S(…), U(patient_id) |
| ai_explanations | S, I, U(status) | — | S(…), U(patient_id, status) |
| ai_explanation_events | S, I | — | S(…), U(patient_id) |
| audit.access_log | I | I | I |

Sequences: only `audit.access_log_id_seq` (`USAGE`) for the three writers. All other PKs are UUIDs.
Functions: EXECUTE on the `app_*` helpers for `clinexus_api`, `clinexus_worker` and `clinexus_identity`. Trigger functions need no EXECUTE grant for the caller.

Column grants enforce rules that row policies cannot:
- The worker **cannot** change `conflicts.status` or any resolution column, so automated resolution is impossible.
- The worker **cannot** write `verified_by` on evidence. A WITH CHECK policy also stops it from setting `human_confirmed` or `human_rejected` (§6.3).
- Nobody except `clinexus_identity` can move rows between patients.

## 5. FastAPI authentication and authorization

### 5.1 Authentication, on every request

1. React signs in with Supabase Auth (email and password, with TOTP MFA required for staff) using the **publishable** key, and sends `Authorization: Bearer <access_token>` to FastAPI.
2. FastAPI verifies the JWT locally against `https://nqipaznvhutdiboekwyi.supabase.co/auth/v1/.well-known/jwks.json`, with the JWKS cached:
   - `alg` in the asymmetric allow-list (ES256/RS256). **Never** `none`, and HS256 is not accepted.
   - `iss == https://nqipaznvhutdiboekwyi.supabase.co/auth/v1`, `aud == authenticated`, `exp`/`nbf` with ≤ 60 s leeway.
   - `aal == aal2` for profiles with `mfa_required = true`.
   - **Pre-build check (pending):** confirm under *Auth → JWT Keys* that the project signs with asymmetric keys. If it is on the legacy HS256 secret, migrate before building the backend, and never copy the JWT secret into FastAPI.
3. FastAPI loads `clinical.profiles` by `sub`, reads `role`, and rejects the request if the profile is missing or `is_active = false`. **Role comes only from this table.** `user_metadata` and `app_metadata` are ignored for authorization. Deactivation therefore takes effect immediately, even while the JWT is still valid.

### 5.2 The request transaction pattern

```python
# asyncpg pool for clinexus_api through Supavisor transaction mode (port 6543)
pool = await asyncpg.create_pool(dsn=API_DSN, statement_cache_size=0)   # Supavisor: no prepared statements

async with pool.acquire() as conn, conn.transaction():
    await conn.execute(
        "select set_config('app.profile_id', $1, true),"
        "       set_config('app.role',       $2, true),"
        "       set_config('app.request_id', $3, true)",
        str(profile.id), profile.role, str(request_id))
    # 1. authorization check in code (RBAC + patient scope) BEFORE querying
    # 2. queries: RLS applies automatically for clinexus_api
    # 3. audit.access_log insert in the SAME transaction
```

- `set_config(..., true)` is **transaction-local**, so it is safe with transaction pooling. Identity never leaks between pooled requests.
- If FastAPI forgets to set identity, every helper returns NULL, RLS matches nothing, and the request sees **zero rows**: it fails closed.
- Workers use the same pattern with `app.job_patient_id` and **one patient per transaction**.

### 5.3 RBAC matrix (enforced in FastAPI and mirrored by RLS where row-relevant)

| Capability | admin | doctor | records_officer | patient |
|---|---|---|---|---|
| Manage users, roles, hospitals, affiliations | ✓ | — | — | — |
| Create or revoke patient access grants | ✓ | request only | ✓ (patients of their affiliated hospitals) | — |
| Break-glass access (justification, ≤ 24 h, alert raised) | ✓ | ✓ | — | — |
| Create patients and identifiers | — | — | ✓ | — |
| Identity search and match review | — | — | ✓ | — |
| Execute merge or unmerge (reviewer ≠ requester, two-person rule, decision O3) | — | — | ✓ | — |
| Upload documents | — | ✓ (granted patients) | ✓ | decision O6 |
| Download originals (signed URL) | break-glass only | ✓ granted | ✓ granted | ✓ own |
| View timeline, events, evidence | break-glass only | ✓ granted | — | ✓ own (decision O6: unreviewed items?) |
| Verify or reject events, confirm evidence matches | — | ✓ (`read_write` grant) | — | — |
| Resolve conflicts | — | ✓ (`read_write` grant) | — | — |
| Generate or view AI explanations | — | ✓ | — | decision O6 |
| Read the audit log | via `clinexus_auditor` tooling (compliance officer) | — | — | — |

Admins have **no standing PHI access**. Their work is user and organisation management. They see PHI only through audited break-glass.

## 6. RLS: defence in depth

### 6.1 Identity helpers (SECURITY INVOKER, `STABLE`, `search_path = ''`)

```sql
create function clinical.app_profile_id() returns uuid
language sql stable set search_path = '' as
$$ select nullif(current_setting('app.profile_id', true), '')::uuid $$;

create function clinical.app_role() returns text
language sql stable set search_path = '' as
$$ select nullif(current_setting('app.role', true), '') $$;

create function clinical.app_job_patient_id() returns uuid
language sql stable set search_path = '' as
$$ select nullif(current_setting('app.job_patient_id', true), '')::uuid $$;

-- the patients the current user may access (requires an active profile)
create function clinical.app_accessible_patient_ids() returns setof uuid
language sql stable set search_path = '' as $$
  select p.patient_id
    from clinical.profiles p
   where p.id = clinical.app_profile_id() and p.is_active and p.role = 'patient'
  union
  select g.patient_id
    from clinical.patient_access_grants g
    join clinical.profiles p on p.id = g.profile_id and p.is_active
   where g.profile_id = clinical.app_profile_id()
     and g.revoked_at is null
     and g.starts_at <= now()
     and (g.expires_at is null or g.expires_at > now())
$$;
-- clinical.app_writable_patient_ids(): same, filtered to access_level = 'read_write'
```

**No SECURITY DEFINER anywhere.** The helpers run with the caller's privileges. `clinexus_api` can read `profiles` and `patient_access_grants`, but only its own rows, through their policies (§6.3). This also prevents policy recursion, because those two tables' policies use only the setting-based helpers, which do no table lookups.

### 6.2 Policy template: patient-owned tables, `clinexus_api`

```sql
alter table clinical.<t> enable row level security;

-- (a) hard gate: no identity, no rows (AS RESTRICTIVE is ANDed with every other policy)
create policy <t>_api_identity_required on clinical.<t> as restrictive for all to clinexus_api
  using      ((select clinical.app_profile_id()) is not null)
  with check ((select clinical.app_profile_id()) is not null);

-- (b) patient scope
create policy <t>_api_select on clinical.<t> for select to clinexus_api
  using (patient_id in (select clinical.app_accessible_patient_ids()));
create policy <t>_api_insert on clinical.<t> for insert to clinexus_api
  with check (patient_id in (select clinical.app_accessible_patient_ids())
              and (select clinical.app_role()) <> 'patient');
create policy <t>_api_update on clinical.<t> for update to clinexus_api
  using      (patient_id in (select clinical.app_writable_patient_ids()))
  with check (patient_id in (select clinical.app_writable_patient_ids()));

-- (c) role visibility (clinical-content tables only): records officers do not read clinical content
create policy <t>_api_role_gate on clinical.<t> as restrictive for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor', 'patient', 'admin'));
```

- Every helper call is wrapped in `(select …)`, so Postgres evaluates it once per statement rather than once per row (Supabase RLS performance guidance). `patient_id` is indexed on every table.
- Subtype tables have no `patient_id`. Their policies use `exists (select 1 from clinical.clinical_events e where e.id = event_id and e.patient_id in (select clinical.app_accessible_patient_ids()))`.
- `patients` uses `id` in place of `patient_id`. A records officer may **INSERT** a patient (creating a record exposes nothing). In the same transaction they insert the `records_management` grant before reading anything back, and the insert does not use `RETURNING`.

### 6.3 Other policies

| Table | Policy |
|---|---|
| profiles | select: `id = app_profile_id() OR app_role() = 'admin'`. insert/update: `app_role() = 'admin'`. |
| patient_access_grants | select: `profile_id = app_profile_id() OR app_role() IN ('admin','records_officer')`. insert/update: `app_role() IN ('admin','records_officer','doctor')` (doctors only for break-glass, which the backend checks). |
| hospitals | select: any identified caller. insert/update: admin. |
| All patient-owned tables, `clinexus_worker` | `using / with check (patient_id = (select clinical.app_job_patient_id()))` |
| evidence, `clinexus_worker` update | additional `with check (source_match_status not in ('human_confirmed','human_rejected'))` |
| conflicts, `clinexus_api` update | `with check (status in ('open','in_review') OR (reviewed_by = (select clinical.app_profile_id())))`. The reviewer recorded must be the caller. |
| patients / identifiers, `clinexus_identity` select | **The one deliberate cross-patient read.** Identity search must find possible duplicates across patients. It is limited by column grants to identity columns only (no clinical tables), restricted to `app_role() = 'records_officer'`, and every search is audited with its criteria (no values). This needs explicit approval (decision O3). |
| clinical tables, `clinexus_identity` update | `using / with check (patient_id in ((select app_merge_source()), (select app_merge_target())))`. Only rows of the two patients being merged. |
| audit.access_log | writers: `for insert … with check (true)` is acceptable here because the table is insert-only with no SELECT grant to writers. auditor: `for select using (true)`. These are the only `true` predicates, and they are on a table with no PHI values. |

**No permissive catch-all policies.** Apart from the audit table noted above, there is no `USING (true)` on any table holding PHI.

### 6.4 What RLS here does and does not protect against (stated honestly)

- It **does** catch application bugs: missing filters, wrong IDs, forgotten scope checks. It **does** enforce the worker's one-patient scope and human-only resolution.
- It does **not** stop a fully compromised FastAPI process, which could set any `app.*` value. The mitigations are least-privilege grants (no DELETE, TRUNCATE or DDL), separate roles per service, network restrictions, audit logging with alerting, and credential rotation.
- Table owners (`postgres`) bypass RLS. `postgres` is used only for migrations and break-fix, by a small set of people with MFA on their Supabase accounts.

## 7. Storage access strategy

1. Bucket `clinical-documents` stays **private**, with **zero** policies on `storage.objects` for `anon` or `authenticated`. Direct client access is denied by default. *This replaces the folder-policy draft in INFRASTRUCTURE_REPORT.md §8. That draft will not be applied, because paths keep the ingest patient while access follows the current patient record (decision D10).*
2. **Upload:** FastAPI authorizes, inserts the `documents` row (`pending_upload`), computes the path `{ingest_patient_id}/{document_id}/original/{uuid}.{ext}` **on the server**, and returns a **signed upload URL**. The client never chooses the path.
3. **Validation:** the worker downloads the object, computes SHA-256, sniffs magic bytes against the declared MIME type, enforces size limits, and (future) runs a malware scan. On failure the document becomes `quarantined` and is never served.
4. **Download:** FastAPI authorizes (grant plus role), writes an audit row (`download_url_issued`), and returns a **signed download URL with a TTL of ≤ 120 s**. Signed URLs are bearer tokens, so they are never logged or stored.
5. Derived files (`processed/`, `extracted/`) are written only by the worker.
6. The Supabase **secret key** is used only server-side (FastAPI and worker environments) and only for the Storage API. It is never used for database access to clinical data, and never sent to React.

## 8. Secure handling of service credentials

| Secret | Where it lives | Never |
|---|---|---|
| `clinexus_*` role passwords | secret manager → FastAPI/worker env vars | in Git, migrations, logs or the SQL Editor history |
| Supabase **secret** key (`sb_secret_…`) | secret manager → FastAPI/worker | in React, the browser, Git or logs |
| Supabase **publishable** key | React build env | (public by design: grants nothing on `clinical`) |
| `postgres` password | owner's password manager | in any app config |
| LLM provider keys | secret manager → worker / FastAPI | in React, or in the database |

- **Setting role passwords:** migrations create roles **without** passwords. The owner sets each one out-of-band, for example psql `\password clinexus_api` (which sends a SCRAM verifier, not plain text), or a single-use generated password that is rotated immediately if it was ever typed into a logged console.
- Rotate every 90 days, on staff changes, and immediately on suspected leakage. The new API-key system allows key rotation without downtime. Disable the legacy `anon`/`service_role` JWT keys once nothing uses them.
- Use separate Supabase projects for dev, staging and prod. **Never put real PHI in dev or staging.** The repo carries only a `.env.example` with variable names (already covered by `.gitignore`).
- Database connections: turn on *Enforce SSL* and use `sslmode=verify-full` with the Supabase CA. Add network restrictions (allow-list the backend egress IPs) where the plan supports them.

## 9. Audit logging requirements

1. **What is logged** (into `audit.access_log`, in the same transaction as the action):
   - every read of patient data (timeline, document list, event detail, search)
   - every write
   - every signed URL issued
   - exports
   - access denials
   - break-glass use
   - grant changes
   - identity searches, merges and unmerges
   - AI generation
2. **What is never logged:** PHI values, OCR text, signed URLs, tokens and passwords. `details` holds only field names, counts and IDs.
3. **Immutability:** application roles have INSERT only. There is no UPDATE or DELETE for anyone except the owner. Retention is ≥ the medical-record retention period (decision O7).
4. **Supporting logs:** Supabase Auth audit logs (sign-ins, MFA events). **pgaudit** (proposed, decision O8) for DDL and role changes made as `postgres` (`pgaudit.log = 'ddl, role'`).
5. **Alerts:** any break-glass use, more than N `access_denied` events per user per hour, bulk reads (more than N patients per hour per user), and any `postgres` login outside migration windows.
6. **Review:** monthly access review of grants and break-glass use by the compliance owner.

## 10. Platform hardening checklist (post-approval, before real data)

- [ ] Plan upgrade, BAA/HIPAA add-on and/or DPDP assessment completed (**gate G0**)
- [ ] MFA required on every Supabase dashboard account. Minimal org membership.
- [ ] Exposed schemas = `public, graphql_public` only, or Data API disabled (O2)
- [ ] Asymmetric JWT signing keys active. Legacy JWT keys disabled once unused.
- [ ] Enforce SSL. Network restrictions. PITR enabled.
- [ ] Leaked-password protection (Pro) and CAPTCHA enabled
- [ ] Security Advisor: 0 errors and 0 warnings after every migration
