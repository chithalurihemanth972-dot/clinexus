-- =============================================================================
-- CLINEXUS M11: audit.access_log. Append-only.
-- Spec: docs/database/TABLE_SPECIFICATIONS.md table 25, SECURITY_ARCHITECTURE.md §9
--
-- No FKs, on purpose: audit rows must outlive anything they mention.
-- Writers (api, worker, identity) get INSERT only. Only clinexus_auditor can
-- SELECT. Nobody gets UPDATE, DELETE or TRUNCATE.
-- details holds field names, counts and ids, NEVER PHI values.
-- Retention policy deferred to legal review (decision O7).
-- =============================================================================

create table audit.access_log (
  id                bigint generated always as identity primary key,
  occurred_at       timestamptz not null default now(),
  request_id        uuid not null default (nullif(current_setting('app.request_id', true), ''))::uuid,
  actor_profile_id  uuid,
  actor_role        text not null check (actor_role in ('admin','doctor','records_officer','patient','worker','system')),
  db_role           text not null default (current_user)::text,
  action            text not null check (action in (
                      'read','search','create','update','soft_delete','download_url_issued','upload_url_issued',
                      'export','access_denied','break_glass','grant_change','merge','unmerge','ai_generate')),
  resource_type     text not null check (char_length(resource_type) between 1 and 100),
  resource_id       uuid,
  patient_id        uuid,
  outcome           text not null check (outcome in ('allowed','denied','error')),
  client_ip         inet,
  user_agent        text check (char_length(user_agent) <= 300),
  details           jsonb check (details is null or jsonb_typeof(details) = 'object')
);
alter table audit.access_log enable row level security;
create index access_log_occurred_brin on audit.access_log using brin (occurred_at);
create index access_log_patient_idx   on audit.access_log (patient_id, occurred_at);
create index access_log_actor_idx     on audit.access_log (actor_profile_id, occurred_at);
create index access_log_problem_idx   on audit.access_log (action, occurred_at) where outcome <> 'allowed';
