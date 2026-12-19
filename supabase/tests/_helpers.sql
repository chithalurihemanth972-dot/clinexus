-- =============================================================================
-- CLINEXUS test helpers. Included (\ir) INSIDE each test file's transaction.
-- Everything here is temporary and disappears with the ROLLBACK:
--   * role memberships for the session user (to SET ROLE to the app roles)
--   * pg_temp helper functions
-- Requires PostgreSQL 16+ (GRANT ... WITH INHERIT FALSE, SET TRUE).
-- =============================================================================

-- Lets the session user (postgres) SET ROLE to each app role, WITHOUT inheriting
-- their privileges. postgres created these roles, so it holds ADMIN OPTION on them (PG16+).
-- Rolled back with the test transaction.
grant clinexus_api, clinexus_worker, clinexus_identity, clinexus_auditor
  to current_user with inherit false, set true;

-- Switch database role and transaction-local request context in one call.
-- p_role NULL / 'postgres' = back to the owner (used for fixtures and checks).
create function pg_temp.become(
  p_role         text,
  p_profile      uuid default null,
  p_app_role     text default null,
  p_job          uuid default null,
  p_merge_source uuid default null,
  p_merge_target uuid default null)
returns void
language plpgsql
as $$
begin
  perform set_config('role', 'none', true);
  perform set_config('app.profile_id',              coalesce(p_profile::text, ''),      true);
  perform set_config('app.role',                    coalesce(p_app_role, ''),           true);
  perform set_config('app.job_patient_id',          coalesce(p_job::text, ''),          true);
  perform set_config('app.merge_source_patient_id', coalesce(p_merge_source::text, ''), true);
  perform set_config('app.merge_target_patient_id', coalesce(p_merge_target::text, ''), true);
  perform set_config('app.request_id',              gen_random_uuid()::text,            true);
  if p_role is not null and p_role <> 'postgres' then
    perform set_config('role', p_role, true);
  end if;
end
$$;

create function pg_temp.ok(p_cond boolean, p_label text)
returns void
language plpgsql
as $$
begin
  if p_cond is distinct from true then
    raise exception 'FAIL: %', p_label;
  end if;
  raise notice 'PASS: %', p_label;
end
$$;

-- count the rows a query returns (as the current role)
create function pg_temp.expect_count(p_sql text, p_expected bigint, p_label text)
returns void
language plpgsql
as $$
declare n bigint;
begin
  execute format('select count(*) from (%s) q', p_sql) into n;
  if n is distinct from p_expected then
    raise exception 'FAIL: % (expected % rows, got %)', p_label, p_expected, n;
  end if;
  raise notice 'PASS: % (% rows)', p_label, n;
end
$$;

-- run a DML statement and check how many rows it affected (changes are kept until ROLLBACK)
create function pg_temp.expect_affected(p_sql text, p_expected bigint, p_label text)
returns void
language plpgsql
as $$
declare n bigint;
begin
  execute p_sql;
  get diagnostics n = row_count;
  if n is distinct from p_expected then
    raise exception 'FAIL: % (expected % rows affected, got %)', p_label, p_expected, n;
  end if;
  raise notice 'PASS: % (% rows affected)', p_label, n;
end
$$;

-- the statement must fail with exactly this SQLSTATE. Its effects are rolled back
-- (sub-transaction). p_flush: also fire deferred constraints/triggers
-- (SET CONSTRAINTS ALL IMMEDIATE) inside the same sub-transaction.
create function pg_temp.expect_error(p_sql text, p_sqlstate text, p_label text, p_flush boolean default false)
returns void
language plpgsql
as $$
declare
  v_failed boolean := false;
  v_state  text;
  v_msg    text;
begin
  begin
    execute p_sql;
    if p_flush then
      set constraints all immediate;
    end if;
  exception when others then
    v_failed := true;
    v_state  := sqlstate;
    v_msg    := sqlerrm;
  end;
  if not v_failed then
    raise exception 'FAIL: % (statement succeeded; expected SQLSTATE %)', p_label, p_sqlstate;
  end if;
  if v_state <> p_sqlstate then
    raise exception 'FAIL: % (expected SQLSTATE %, got % : %)', p_label, p_sqlstate, v_state, v_msg;
  end if;
  raise notice 'PASS: % (% %)', p_label, v_state, v_msg;
end
$$;

-- the app roles must be able to call the helpers after SET ROLE
grant execute on function
  pg_temp.become(text, uuid, text, uuid, uuid, uuid),
  pg_temp.ok(boolean, text),
  pg_temp.expect_count(text, bigint, text),
  pg_temp.expect_affected(text, bigint, text),
  pg_temp.expect_error(text, text, text, boolean)
  to clinexus_api, clinexus_worker, clinexus_identity, clinexus_auditor;

select pg_temp.become(null);
