-- =============================================================================
-- CLINEXUS DEFERRED: pgaudit activation (decision O8)
--
-- NOT A MIGRATION. This file is deliberately outside supabase/migrations/ so
-- `supabase db push` never applies it. Run it only after:
--   (a) your explicit approval, and
--   (b) the plan / compliance decision (gate G0), and BEFORE any real patient
--       data is loaded.
-- Source: https://supabase.com/docs/guides/database/extensions/pgaudit
--   (create extension pgaudit; role-level `alter role ... set pgaudit.log`;
--    object-level logging through a NOLOGIN audit role)
--
-- Notes:
--   * pgaudit writes to the Postgres log (Logs Explorer), not to audit.access_log.
--     Log retention depends on the plan. Check it at G0.
--   * Statement text is logged. FastAPI uses parameterised queries ($1 ...), and
--     pgaudit.log_parameter stays OFF, so parameter values (names, DOBs) are not
--     written to the log. Never enable log_parameter on these roles.
--   * Role-level settings apply to NEW sessions of that role.
-- =============================================================================

create extension if not exists pgaudit;

-- DDL and role/privilege changes by the migration owner
alter role postgres set pgaudit.log = 'ddl, role';

-- O3: every identity search and every merge write by clinexus_identity
alter role clinexus_identity set pgaudit.log = 'read, write';
alter role clinexus_identity set pgaudit.log_parameter = off;

-- Privilege or role changes attempted by application roles (should never happen)
alter role clinexus_api      set pgaudit.log = 'role, ddl';
alter role clinexus_worker   set pgaudit.log = 'role, ddl';
alter role clinexus_auditor  set pgaudit.log = 'role, ddl';

-- Verify
select rolname, rolconfig from pg_roles
 where rolname in ('postgres','clinexus_api','clinexus_worker','clinexus_identity','clinexus_auditor');
