-- =============================================================================
-- CLINEXUS M05: patient-scope helper functions used by RLS policies
-- Spec: docs/database/SECURITY_ARCHITECTURE.md §6.1
--
-- SECURITY INVOKER (default), STABLE, search_path = ''. No SECURITY DEFINER.
-- They read clinical.profiles and clinical.patient_access_grants under the
-- caller's own RLS. Those two tables' policies use only the setting-based
-- helpers from M03, which do no table lookups, so there is no policy recursion.
--
-- Defence in depth: the profile's stored role must equal app.role. If FastAPI
-- (or an attacker inside it) sets an app.role that differs from the profile,
-- these helpers return no patients.
-- =============================================================================

create or replace function clinical.app_accessible_patient_ids()
returns setof uuid
language sql
stable
set search_path = ''
as $$
  -- a patient's own record
  select p.patient_id
    from clinical.profiles p
   where p.id = clinical.app_profile_id()
     and p.is_active
     and p.role = 'patient'
     and p.role = clinical.app_role()
     and p.patient_id is not null
  union
  -- active, started, unexpired, unrevoked grants of an active staff profile
  select g.patient_id
    from clinical.patient_access_grants g
    join clinical.profiles p
      on p.id = g.profile_id
     and p.is_active
     and p.role <> 'patient'
     and p.role = clinical.app_role()
   where g.profile_id = clinical.app_profile_id()
     and g.revoked_at is null
     and g.starts_at <= now()
     and (g.expires_at is null or g.expires_at > now())
$$;

create or replace function clinical.app_writable_patient_ids()
returns setof uuid
language sql
stable
set search_path = ''
as $$
  -- patients never write (decision O6: patient access is read-only)
  select g.patient_id
    from clinical.patient_access_grants g
    join clinical.profiles p
      on p.id = g.profile_id
     and p.is_active
     and p.role <> 'patient'
     and p.role = clinical.app_role()
   where g.profile_id = clinical.app_profile_id()
     and g.access_level = 'read_write'
     and g.revoked_at is null
     and g.starts_at <= now()
     and (g.expires_at is null or g.expires_at > now())
$$;

comment on function clinical.app_accessible_patient_ids() is 'Patients the calling profile may read: own record (patient role) or active grants. Empty if profile inactive or app.role mismatches the profile.';
comment on function clinical.app_writable_patient_ids()   is 'Subset of accessible patients with an active read_write grant. Never includes the patient role.';
