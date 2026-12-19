-- =============================================================================
-- CLINEXUS - Phase 1/2/6 environment inspection
-- READ-ONLY. Safe to run in the SQL Editor or via a read-only MCP connection.
-- Returns metadata and counts only - never row contents, file names or PHI.
-- Run each numbered query separately (SQL Editor shows only the last result).
-- =============================================================================

-- 1. PostgreSQL version and session settings
select version()                                   as postgres_version,
       current_setting('server_version_num')       as version_num,
       current_setting('TimeZone')                 as server_timezone,
       current_setting('default_transaction_read_only') as read_only_session,
       current_database()                          as database_name;

-- 2. Core type support: UUID generation, JSONB, timestamptz, full-text search
select gen_random_uuid()                                   as uuid_sample,
       pg_typeof(gen_random_uuid())                        as uuid_type,
       ('{"claim":{"value":5.4,"unit":"mmol/L"}}'::jsonb #>> '{claim,unit}') as jsonb_path_ok,
       pg_typeof(now())                                    as now_type,       -- expect timestamptz
       (timestamptz '2026-01-01 10:00+05:30' = timestamptz '2026-01-01 04:30Z') as tz_math_ok,
       to_tsvector('english', 'MRI shows no acute infarct') @@ to_tsquery('english', 'infarct') as fts_ok;

-- 3. Installed extensions and the schema each lives in
select e.extname, e.extversion, n.nspname as schema
from pg_extension e
join pg_namespace n on n.oid = e.extnamespace
order by e.extname;

-- 4. Availability of extensions relevant to CLINEXUS (installed_version null = not enabled)
select name, default_version, installed_version
from pg_available_extensions
where name in ('vector', 'pgcrypto', 'uuid-ossp', 'pg_trgm', 'pg_stat_statements',
               'supabase_vault', 'pgaudit', 'pg_net', 'pg_cron')
order by name;

-- 5. Non-system schemas (what already exists in the project)
select n.nspname as schema, pg_get_userbyid(n.nspowner) as owner
from pg_namespace n
where n.nspname not like 'pg\_%'
  and n.nspname <> 'information_schema'
order by n.nspname;

-- 6. Application tables with RLS status (excludes Supabase-managed internals)
select n.nspname as schema, c.relname as table_name,
       c.relrowsecurity       as rls_enabled,
       c.relforcerowsecurity  as rls_forced,
       c.reltuples::bigint    as approx_rows
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where c.relkind in ('r', 'p')
  and n.nspname not in ('pg_catalog', 'information_schema', 'auth', 'storage',
                        'realtime', '_realtime', 'supabase_functions', 'supabase_migrations',
                        'extensions', 'graphql', 'graphql_public', 'net', 'pgsodium',
                        'pgsodium_masks', 'vault', 'cron', '_analytics', 'pgbouncer')
order by 1, 2;

-- 7. All RLS policies outside system schemas (incl. storage)
select schemaname, tablename, policyname, permissive, roles, cmd
from pg_policies
where schemaname not in ('pg_catalog', 'information_schema')
order by schemaname, tablename, policyname;

-- 8. Data API exposure: table grants to API roles in public
select table_schema, table_name, grantee, string_agg(privilege_type, ', ' order by privilege_type) as privileges
from information_schema.role_table_grants
where grantee in ('anon', 'authenticated')
  and table_schema = 'public'
group by 1, 2, 3
order by 1, 2, 3;

-- 9. Default privileges - shows whether NEW public objects are auto-exposed to anon/authenticated
--    (post 2026-10-30 projects should show no anon/authenticated entries for tables in public)
select pg_get_userbyid(d.defaclrole) as for_objects_created_by,
       coalesce(n.nspname, '<all schemas>') as schema,
       case d.defaclobjtype when 'r' then 'tables' when 'S' then 'sequences'
                            when 'f' then 'functions' when 'T' then 'types'
                            when 'n' then 'schemas' end as object_type,
       d.defaclacl as default_acl
from pg_default_acl d
left join pg_namespace n on n.oid = d.defaclnamespace
order by 2, 3, 1;

-- 10. SECURITY DEFINER functions in exposed schemas (privilege-escalation review)
select n.nspname as schema, p.proname as function_name,
       has_function_privilege('anon', p.oid, 'execute') as anon_can_execute,
       has_function_privilege('authenticated', p.oid, 'execute') as authenticated_can_execute
from pg_proc p
join pg_namespace n on n.oid = p.pronamespace
where p.prosecdef
  and n.nspname in ('public', 'graphql_public')
order by 1, 2;

-- 11. Storage buckets (configuration only)
select id, name, public, file_size_limit, allowed_mime_types, created_at
from storage.buckets
order by created_at;

-- 12. Storage object counts per bucket (counts only - no object names)
select bucket_id, count(*) as object_count
from storage.objects
group by bucket_id
order by bucket_id;

-- 13. RLS status on storage tables
select c.relname as table_name, c.relrowsecurity as rls_enabled
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'storage' and c.relname in ('buckets', 'objects')
order by 1;

-- 14. Auth footprint (counts only - never emails or user data)
select (select count(*) from auth.users)                              as total_users,
       (select count(*) from auth.users where email_confirmed_at is null) as unconfirmed_users,
       (select count(*) from auth.users where is_anonymous)            as anonymous_users,
       (select string_agg(distinct provider, ', ') from auth.identities) as providers_in_use,
       (select count(*) from auth.mfa_factors)                         as mfa_factors;

-- 15. Auth hooks / role metadata in use? (keys only, never values)
select distinct jsonb_object_keys(raw_app_meta_data) as app_metadata_keys
from auth.users;
