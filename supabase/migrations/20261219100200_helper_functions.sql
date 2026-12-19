-- =============================================================================
-- CLINEXUS M03: request-context helper functions and the updated_at trigger
-- Spec: docs/database/SECURITY_ARCHITECTURE.md §6.1
--
-- All functions are SECURITY INVOKER (the default). None is SECURITY DEFINER.
-- They only read transaction-local settings set by FastAPI with
--   select set_config('app.profile_id', $1, true)   -- true = transaction-local
-- A missing setting returns NULL, so RLS matches nothing: fail closed.
-- `search_path = ''` stops search-path hijacking. All references are schema-qualified.
-- EXECUTE was revoked from PUBLIC by default in M01 and is granted in M14.
-- =============================================================================

create or replace function clinical.app_profile_id()
returns uuid
language sql
stable
set search_path = ''
as $$ select nullif(current_setting('app.profile_id', true), '')::uuid $$;

create or replace function clinical.app_role()
returns text
language sql
stable
set search_path = ''
as $$ select nullif(current_setting('app.role', true), '') $$;

create or replace function clinical.app_job_patient_id()
returns uuid
language sql
stable
set search_path = ''
as $$ select nullif(current_setting('app.job_patient_id', true), '')::uuid $$;

create or replace function clinical.app_merge_source()
returns uuid
language sql
stable
set search_path = ''
as $$ select nullif(current_setting('app.merge_source_patient_id', true), '')::uuid $$;

create or replace function clinical.app_merge_target()
returns uuid
language sql
stable
set search_path = ''
as $$ select nullif(current_setting('app.merge_target_patient_id', true), '')::uuid $$;

comment on function clinical.app_profile_id()      is 'Calling user profile id from transaction-local app.profile_id (set by FastAPI). NULL = none.';
comment on function clinical.app_role()            is 'Calling user role from app.role (FastAPI loads it from clinical.profiles, never from JWT metadata).';
comment on function clinical.app_job_patient_id()  is 'Worker job patient scope (app.job_patient_id). One patient per transaction.';
comment on function clinical.app_merge_source()    is 'clinexus_identity merge scope: source patient.';
comment on function clinical.app_merge_target()    is 'clinexus_identity merge scope: target patient.';

-- Generic updated_at trigger
create or replace function clinical.tg_set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end
$$;
