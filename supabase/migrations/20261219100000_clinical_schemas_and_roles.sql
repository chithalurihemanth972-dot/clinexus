-- =============================================================================
-- CLINEXUS M01: private schemas and least-privilege application roles
-- Spec: docs/database/SECURITY_ARCHITECTURE.md §3, §4.1
--
-- SECURITY-SENSITIVE. Review points:
--   * Creates 4 LOGIN roles WITHOUT passwords. A role without a password cannot
--     authenticate until the owner sets one out-of-band (psql \password).
--     Passwords NEVER appear in migration files.
--   * No role gets SUPERUSER, CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS.
--   * NOINHERIT, and no role memberships are granted.
--   * The schemas get no privileges for PUBLIC/anon/authenticated/service_role.
--     These schemas must NEVER be added to Data API "Exposed schemas".
-- Idempotent: safe to re-run.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 1. Roles
-- ---------------------------------------------------------------------------
do $$
declare
  r record;
begin
  for r in
    select * from (values
      ('clinexus_api',      40),   -- FastAPI request path
      ('clinexus_worker',   20),   -- ingestion / text extraction / NLP / detection workers
      ('clinexus_identity', 10),   -- identity search, duplicate review, two-person merges
      ('clinexus_auditor',   5)    -- read-only audit review tooling
    ) as t(role_name, conn_limit)
  loop
    if not exists (select 1 from pg_roles where rolname = r.role_name) then
      execute format(
        'create role %I with login nosuperuser nocreatedb nocreaterole noinherit noreplication nobypassrls connection limit %s',
        r.role_name, r.conn_limit);
    else
      -- The role already exists (re-run). Non-superusers cannot ALTER the
      -- SUPERUSER/REPLICATION/BYPASSRLS attributes, so verify them instead.
      if exists (select 1 from pg_roles
                  where rolname = r.role_name
                    and (rolsuper or rolcreatedb or rolcreaterole or rolreplication or rolbypassrls or rolinherit)) then
        raise exception 'Role % exists with unsafe attributes; refusing to continue', r.role_name;
      end if;
    end if;
  end loop;
end
$$;

-- Per-role runtime limits (applied at session start for the role)
alter role clinexus_api      set statement_timeout = '15s';
alter role clinexus_api      set idle_in_transaction_session_timeout = '30s';
alter role clinexus_worker   set statement_timeout = '120s';
alter role clinexus_worker   set idle_in_transaction_session_timeout = '60s';
alter role clinexus_identity set statement_timeout = '30s';
alter role clinexus_identity set idle_in_transaction_session_timeout = '30s';
alter role clinexus_auditor  set statement_timeout = '60s';
alter role clinexus_auditor  set idle_in_transaction_session_timeout = '30s';

comment on role clinexus_api      is 'CLINEXUS FastAPI request path. Grant- and RLS-scoped. No DDL/DELETE/TRUNCATE.';
comment on role clinexus_worker   is 'CLINEXUS pipeline workers. One patient per transaction (app.job_patient_id).';
comment on role clinexus_identity is 'CLINEXUS identity resolution and two-person merges. Identity columns only.';
comment on role clinexus_auditor  is 'CLINEXUS audit review. SELECT on audit.access_log only.';

-- ---------------------------------------------------------------------------
-- 2. Schemas (owned by postgres, the migration role)
-- ---------------------------------------------------------------------------
create schema if not exists clinical;
create schema if not exists audit;

comment on schema clinical is 'CLINEXUS PHI. PRIVATE: never expose via Data API. Access only via clinexus_* roles.';
comment on schema audit    is 'CLINEXUS append-only access audit. PRIVATE: never expose via Data API.';

-- ---------------------------------------------------------------------------
-- 3. Guard revokes: nobody but the owner has anything on these schemas yet
-- ---------------------------------------------------------------------------
revoke all on schema clinical from public, anon, authenticated, service_role;
revoke all on schema audit    from public, anon, authenticated, service_role;

-- PUBLIC gets EXECUTE on new functions by default (Supabase KB: "custom role
-- inherits privileges that were not explicitly granted"). Remove that default
-- for functions postgres creates in these schemas. EXECUTE is granted explicitly in M14.
alter default privileges for role postgres in schema clinical revoke execute on functions from public;
alter default privileges for role postgres in schema audit    revoke execute on functions from public;

-- Defensive: no default table/sequence privileges for the Supabase API roles in these schemas
alter default privileges for role postgres in schema clinical revoke all on tables    from anon, authenticated, service_role;
alter default privileges for role postgres in schema clinical revoke all on sequences from anon, authenticated, service_role;
alter default privileges for role postgres in schema audit    revoke all on tables    from anon, authenticated, service_role;
alter default privileges for role postgres in schema audit    revoke all on sequences from anon, authenticated, service_role;
