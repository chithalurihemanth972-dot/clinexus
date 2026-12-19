-- =============================================================================
-- CLINEXUS TEST 01: structure, RLS coverage, policies, privilege matrix
-- Covers V2, V4, V5, V6 (+ role attributes, function hardening, extensions,
-- bucket, views, FK deferrability). Read-only checks. Rolled back.
-- Run: psql "$CLINEXUS_TEST_DSN" -v ON_ERROR_STOP=1 -f supabase/tests/01_structure_and_privileges.sql
-- =============================================================================
\set ON_ERROR_STOP on
begin;
\ir _helpers.sql

-- ---------------------------------------------------------------------------
-- V2: Supabase API roles and PUBLIC have nothing on the private schemas
-- ---------------------------------------------------------------------------
select pg_temp.ok(
  not has_schema_privilege('anon', 'clinical', 'usage') and not has_schema_privilege('authenticated', 'clinical', 'usage')
  and not has_schema_privilege('service_role', 'clinical', 'usage') and not has_schema_privilege('anon', 'audit', 'usage')
  and not has_schema_privilege('authenticated', 'audit', 'usage') and not has_schema_privilege('service_role', 'audit', 'usage'),
  'V2 anon/authenticated/service_role have no USAGE on clinical or audit');

select pg_temp.ok(not exists (
  select 1 from pg_namespace n cross join lateral aclexplode(n.nspacl) a
   where n.nspname in ('clinical','audit') and a.grantee = 0),
  'V2 PUBLIC has no privilege on clinical/audit schemas');

select pg_temp.ok(not exists (
  select 1
    from pg_class c join pg_namespace n on n.oid = c.relnamespace
    cross join lateral aclexplode(c.relacl) a
   where n.nspname in ('clinical','audit')
     and (a.grantee = 0 or a.grantee in (select oid from pg_roles where rolname in ('anon','authenticated','service_role')))),
  'V2 no table/view/sequence privilege for PUBLIC/anon/authenticated/service_role');

select pg_temp.ok(not exists (
  select 1
    from pg_attribute att join pg_class c on c.oid = att.attrelid join pg_namespace n on n.oid = c.relnamespace
    cross join lateral aclexplode(att.attacl) a
   where n.nspname in ('clinical','audit')
     and (a.grantee = 0 or a.grantee in (select oid from pg_roles where rolname in ('anon','authenticated','service_role')))),
  'V2 no column privilege for PUBLIC/anon/authenticated/service_role');

-- ---------------------------------------------------------------------------
-- V4: every table has RLS enabled. Exactly the 25 designed tables exist.
-- ---------------------------------------------------------------------------
select pg_temp.expect_count($q$
  select 1 from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where n.nspname in ('clinical','audit') and c.relkind in ('r','p')
$q$, 25, 'V4 25 tables in clinical + audit');

select pg_temp.expect_count($q$
  select 1 from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where n.nspname in ('clinical','audit') and c.relkind in ('r','p') and not c.relrowsecurity
$q$, 0, 'V4 no table without RLS');

-- ---------------------------------------------------------------------------
-- V5: no permissive "true" policies on PHI. Policies only for clinexus_* roles.
-- ---------------------------------------------------------------------------
select pg_temp.expect_count($q$
  select 1 from pg_policies
   where schemaname in ('clinical','audit')
     and (btrim(qual) = 'true' or btrim(with_check) = 'true')
     and not (schemaname = 'audit' and tablename = 'access_log' and policyname = 'access_log_auditor_select')
$q$, 0, 'V5 no USING(true)/WITH CHECK(true) except the auditor read of audit.access_log');

select pg_temp.expect_count($q$
  select 1 from pg_policies
   where schemaname in ('clinical','audit')
     and not (roles <@ array['clinexus_api','clinexus_worker','clinexus_identity','clinexus_auditor']::name[])
$q$, 0, 'V5 every policy targets only clinexus_* roles (none for public/anon/authenticated/service_role)');

select pg_temp.expect_count($q$
  select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where n.nspname = 'clinical' and c.relkind = 'r'
     and not exists (select 1 from pg_policies p
                      where p.schemaname = 'clinical' and p.tablename = c.relname
                        and p.policyname = c.relname || '_api_identity_required' and p.permissive = 'RESTRICTIVE')
$q$, 0, 'V5 every clinical table has the RESTRICTIVE api identity-required policy');

-- ---------------------------------------------------------------------------
-- Roles: safe attributes, no memberships
-- ---------------------------------------------------------------------------
select pg_temp.expect_count($q$
  select 1 from pg_roles
   where rolname in ('clinexus_api','clinexus_worker','clinexus_identity','clinexus_auditor')
     and rolcanlogin and not rolsuper and not rolcreatedb and not rolcreaterole
     and not rolreplication and not rolbypassrls and not rolinherit and rolconnlimit > 0
$q$, 4, 'roles exist: LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT, connection limit');

select pg_temp.expect_count($q$
  select 1 from pg_auth_members m join pg_roles r on r.oid = m.member
   where r.rolname in ('clinexus_api','clinexus_worker','clinexus_identity','clinexus_auditor')
$q$, 0, 'app roles are members of no other role');

-- ---------------------------------------------------------------------------
-- Functions: no SECURITY DEFINER, fixed search_path, no PUBLIC execute
-- ---------------------------------------------------------------------------
select pg_temp.expect_count($q$
  select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname in ('clinical','audit') and p.prosecdef
$q$, 0, 'no SECURITY DEFINER function in clinical/audit');

select pg_temp.expect_count($q$
  select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname in ('clinical','audit')
     and not coalesce('search_path=""' = any(p.proconfig), false)
$q$, 0, 'every function pins search_path = ''''');

select pg_temp.expect_count($q$
  select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname in ('clinical','audit')
     and (p.proacl is null   -- NULL ACL = default = PUBLIC may execute
          or exists (select 1 from aclexplode(p.proacl) a where a.grantee = 0))
$q$, 0, 'no function executable by PUBLIC');

select pg_temp.ok(
  has_function_privilege('clinexus_identity', 'clinical.merge_patients(uuid)', 'execute')
  and not has_function_privilege('clinexus_api',    'clinical.merge_patients(uuid)', 'execute')
  and not has_function_privilege('clinexus_worker', 'clinical.merge_patients(uuid)', 'execute')
  and not has_function_privilege('clinexus_api',    'clinical.unmerge_patients(uuid)', 'execute'),
  'merge/unmerge executable by clinexus_identity only');

-- ---------------------------------------------------------------------------
-- V6: no DELETE / TRUNCATE / REFERENCES / TRIGGER for any app role
-- ---------------------------------------------------------------------------
select pg_temp.expect_count($q$
  select 1 from pg_class c join pg_namespace n on n.oid = c.relnamespace
   cross join lateral aclexplode(c.relacl) a join pg_roles r on r.oid = a.grantee
   where n.nspname in ('clinical','audit') and r.rolname like 'clinexus\_%'
     and a.privilege_type in ('DELETE','TRUNCATE','REFERENCES','TRIGGER','MAINTAIN')
$q$, 0, 'V6 no DELETE/TRUNCATE/REFERENCES/TRIGGER/MAINTAIN for app roles');

-- V6: exact privilege matrix (SECURITY_ARCHITECTURE.md §4.2)
create temp table expected_privs (tbl text, rolname text, kind text, items text[]) on commit drop;
insert into expected_privs values
  -- clinexus_api: table-level
  ('profiles','clinexus_api','table','{SELECT,INSERT}'),
  ('staff_hospital_affiliations','clinexus_api','table','{SELECT,INSERT}'),
  ('patient_access_grants','clinexus_api','table','{SELECT,INSERT}'),
  ('hospitals','clinexus_api','table','{SELECT,INSERT}'),
  ('patients','clinexus_api','table','{SELECT,INSERT}'),
  ('patient_identifiers','clinexus_api','table','{SELECT,INSERT}'),
  ('patient_match_candidates','clinexus_api','table','{SELECT}'),
  ('documents','clinexus_api','table','{SELECT,INSERT}'),
  ('hospital_document_references','clinexus_api','table','{SELECT,INSERT}'),
  ('document_pages','clinexus_api','table','{SELECT}'),
  ('document_artifacts','clinexus_api','table','{SELECT}'),
  ('extraction_runs','clinexus_api','table','{SELECT}'),
  ('clinical_events','clinexus_api','table','{SELECT,INSERT}'),
  ('conditions','clinexus_api','table','{SELECT,INSERT}'),
  ('medications','clinexus_api','table','{SELECT,INSERT}'),
  ('allergies','clinexus_api','table','{SELECT,INSERT}'),
  ('investigations','clinexus_api','table','{SELECT,INSERT}'),
  ('imaging_studies','clinexus_api','table','{SELECT,INSERT}'),
  ('event_relationships','clinexus_api','table','{SELECT,INSERT}'),
  ('conflicts','clinexus_api','table','{SELECT,INSERT}'),
  ('conflict_events','clinexus_api','table','{SELECT,INSERT}'),
  ('evidence','clinexus_api','table','{SELECT,INSERT}'),
  ('ai_explanations','clinexus_api','table','{SELECT,INSERT}'),
  ('ai_explanation_events','clinexus_api','table','{SELECT,INSERT}'),
  ('access_log','clinexus_api','table','{INSERT}'),
  ('v_patient_timeline','clinexus_api','table','{SELECT}'),
  ('v_review_queue','clinexus_api','table','{SELECT}'),
  -- clinexus_api: column-level UPDATE
  ('profiles','clinexus_api','UPDATE','{display_name,is_active,mfa_required,deactivated_at,deactivated_by,professional_registration_number,role}'),
  ('staff_hospital_affiliations','clinexus_api','UPDATE','{position_title,valid_to}'),
  ('patient_access_grants','clinexus_api','UPDATE','{expires_at,revoked_at,revoked_by,revocation_reason}'),
  ('hospitals','clinexus_api','UPDATE','{name,short_code,hospital_type,registration_number,city,state,postal_code,country_code,mrn_label,is_active}'),
  ('patients','clinexus_api','UPDATE','{given_name,middle_name,family_name,date_of_birth,date_of_birth_precision,sex_at_birth,phone_e164,email,city,state,postal_code,country_code}'),
  ('patient_identifiers','clinexus_api','UPDATE','{status,is_verified}'),
  ('documents','clinexus_api','UPDATE','{title,document_type,hospital_id,document_date,document_date_precision,document_date_source,identity_verification_status,legal_hold,retention_until,deleted_at,deleted_by,deletion_reason}'),
  ('clinical_events','clinexus_api','UPDATE','{review_status,reviewed_by,reviewed_at,record_status,superseded_by_event_id,canonical_event_id}'),
  ('event_relationships','clinexus_api','UPDATE','{review_status,reviewed_by,reviewed_at,record_status}'),
  ('conflicts','clinexus_api','UPDATE','{status,assigned_to,resolution_type,resolution_notes,reviewed_by,reviewed_at}'),
  ('evidence','clinexus_api','UPDATE','{source_match_status,source_match_score,source_match_method,verified_by,verified_at}'),
  ('ai_explanations','clinexus_api','UPDATE','{status}'),
  -- clinexus_worker: table-level
  ('hospitals','clinexus_worker','table','{SELECT}'),
  ('patients','clinexus_worker','table','{SELECT}'),
  ('patient_identifiers','clinexus_worker','table','{SELECT}'),
  ('patient_match_candidates','clinexus_worker','table','{SELECT,INSERT}'),
  ('documents','clinexus_worker','table','{SELECT}'),
  ('hospital_document_references','clinexus_worker','table','{SELECT,INSERT}'),
  ('extraction_runs','clinexus_worker','table','{SELECT,INSERT}'),
  ('document_pages','clinexus_worker','table','{SELECT,INSERT}'),
  ('document_artifacts','clinexus_worker','table','{SELECT,INSERT}'),
  ('clinical_events','clinexus_worker','table','{SELECT,INSERT}'),
  ('conditions','clinexus_worker','table','{SELECT,INSERT}'),
  ('medications','clinexus_worker','table','{SELECT,INSERT}'),
  ('allergies','clinexus_worker','table','{SELECT,INSERT}'),
  ('investigations','clinexus_worker','table','{SELECT,INSERT}'),
  ('imaging_studies','clinexus_worker','table','{SELECT,INSERT}'),
  ('event_relationships','clinexus_worker','table','{SELECT,INSERT}'),
  ('conflicts','clinexus_worker','table','{SELECT,INSERT}'),
  ('conflict_events','clinexus_worker','table','{SELECT,INSERT}'),
  ('evidence','clinexus_worker','table','{SELECT,INSERT}'),
  ('access_log','clinexus_worker','table','{INSERT}'),
  -- clinexus_worker: column-level UPDATE
  ('documents','clinexus_worker','UPDATE','{processing_status,ocr_status,extraction_status,page_count,sha256,file_size_bytes,metadata,last_error,language,identity_match_score,identity_verification_status,document_date,document_date_precision,document_date_source}'),
  ('extraction_runs','clinexus_worker','UPDATE','{status,started_at,finished_at,error_message}'),
  ('document_pages','clinexus_worker','UPDATE','{page_text,text_source,text_status,text_version,text_run_id,ocr_confidence,ocr_confidence_method,page_image_path,width_px,height_px,rotation_degrees}'),
  ('clinical_events','clinexus_worker','UPDATE','{record_status,superseded_by_event_id,canonical_event_id}'),
  ('event_relationships','clinexus_worker','UPDATE','{record_status}'),
  ('evidence','clinexus_worker','UPDATE','{source_match_status,source_match_score,source_match_method}'),
  -- clinexus_identity: table-level
  ('hospitals','clinexus_identity','table','{SELECT}'),
  ('patient_match_candidates','clinexus_identity','table','{SELECT,INSERT}'),
  ('patient_access_grants','clinexus_identity','table','{SELECT,INSERT}'),
  ('access_log','clinexus_identity','table','{INSERT}'),
  -- clinexus_identity: column-level SELECT (O3 minimum identity columns / ids only)
  ('patients','clinexus_identity','SELECT','{id,status,merged_into_patient_id,given_name,middle_name,family_name,full_name_search,date_of_birth,date_of_birth_precision,sex_at_birth}'),
  ('patient_identifiers','clinexus_identity','SELECT','{id,patient_id,hospital_id,identifier_type,identifier_value,status}'),
  ('documents','clinexus_identity','SELECT','{id,patient_id}'),
  ('hospital_document_references','clinexus_identity','SELECT','{id,patient_id}'),
  ('extraction_runs','clinexus_identity','SELECT','{id,patient_id}'),
  ('document_pages','clinexus_identity','SELECT','{id,patient_id}'),
  ('document_artifacts','clinexus_identity','SELECT','{id,patient_id}'),
  ('clinical_events','clinexus_identity','SELECT','{id,patient_id}'),
  ('event_relationships','clinexus_identity','SELECT','{id,patient_id}'),
  ('conflicts','clinexus_identity','SELECT','{id,patient_id}'),
  ('evidence','clinexus_identity','SELECT','{id,patient_id}'),
  ('ai_explanations','clinexus_identity','SELECT','{id,patient_id,status}'),
  ('conflict_events','clinexus_identity','SELECT','{conflict_id,event_id,patient_id}'),
  ('ai_explanation_events','clinexus_identity','SELECT','{explanation_id,event_id,patient_id}'),
  -- clinexus_identity: column-level UPDATE
  ('patients','clinexus_identity','UPDATE','{status,merged_into_patient_id}'),
  ('patient_identifiers','clinexus_identity','UPDATE','{patient_id}'),
  ('patient_match_candidates','clinexus_identity','UPDATE','{status,review_notes,reviewed_by,reviewed_at,merge_target_patient_id,approved_by,approved_at,merged_by,merged_at,merge_snapshot,unmerge_requested_by,unmerge_approved_by,unmerged_by,unmerged_at}'),
  ('patient_access_grants','clinexus_identity','UPDATE','{revoked_at,revoked_by,revocation_reason}'),
  ('documents','clinexus_identity','UPDATE','{patient_id}'),
  ('hospital_document_references','clinexus_identity','UPDATE','{patient_id}'),
  ('extraction_runs','clinexus_identity','UPDATE','{patient_id}'),
  ('document_pages','clinexus_identity','UPDATE','{patient_id}'),
  ('document_artifacts','clinexus_identity','UPDATE','{patient_id}'),
  ('clinical_events','clinexus_identity','UPDATE','{patient_id}'),
  ('event_relationships','clinexus_identity','UPDATE','{patient_id}'),
  ('conflicts','clinexus_identity','UPDATE','{patient_id}'),
  ('evidence','clinexus_identity','UPDATE','{patient_id}'),
  ('ai_explanations','clinexus_identity','UPDATE','{patient_id,status}'),
  ('conflict_events','clinexus_identity','UPDATE','{patient_id}'),
  ('ai_explanation_events','clinexus_identity','UPDATE','{patient_id}'),
  -- clinexus_auditor
  ('access_log','clinexus_auditor','table','{SELECT}');

create temp table actual_privs on commit drop as
select c.relname::text as tbl, r.rolname::text, 'table'::text as kind, array_agg(a.privilege_type::text) as items
  from pg_class c join pg_namespace n on n.oid = c.relnamespace
  cross join lateral aclexplode(c.relacl) a join pg_roles r on r.oid = a.grantee
 where n.nspname in ('clinical','audit') and c.relkind in ('r','p','v') and r.rolname like 'clinexus\_%'
 group by 1, 2
union all
select c.relname::text, r.rolname::text, a.privilege_type::text, array_agg(att.attname::text)
  from pg_attribute att join pg_class c on c.oid = att.attrelid join pg_namespace n on n.oid = c.relnamespace
  cross join lateral aclexplode(att.attacl) a join pg_roles r on r.oid = a.grantee
 where n.nspname in ('clinical','audit') and att.attnum > 0 and not att.attisdropped and r.rolname like 'clinexus\_%'
 group by 1, 2, 3;

do $$
declare
  r record;
  n int := 0;
begin
  for r in
    select coalesce(e.tbl, a.tbl) tbl, coalesce(e.rolname, a.rolname) rolname, coalesce(e.kind, a.kind) kind,
           (select array_agg(x order by x) from unnest(e.items) x) as expected,
           (select array_agg(x order by x) from unnest(a.items) x) as actual
      from expected_privs e
      full join actual_privs a on a.tbl = e.tbl and a.rolname = e.rolname and a.kind = e.kind
  loop
    if r.expected is distinct from r.actual then
      n := n + 1;
      raise notice 'MISMATCH % % %: expected % actual %', r.rolname, r.tbl, r.kind, r.expected, r.actual;
    end if;
  end loop;
  perform pg_temp.ok(n = 0, format('V6 privilege matrix matches the documented matrix exactly (%s mismatches)', n));
end
$$;

-- ---------------------------------------------------------------------------
-- Schema-level grants
-- ---------------------------------------------------------------------------
select pg_temp.ok(
  has_schema_privilege('clinexus_api','clinical','usage') and has_schema_privilege('clinexus_worker','clinical','usage')
  and has_schema_privilege('clinexus_identity','clinical','usage') and not has_schema_privilege('clinexus_auditor','clinical','usage')
  and has_schema_privilege('clinexus_auditor','audit','usage')
  and not has_schema_privilege('clinexus_api','clinical','create') and not has_schema_privilege('clinexus_api','audit','create'),
  'schema USAGE as designed; no CREATE for app roles');

-- ---------------------------------------------------------------------------
-- Composite patient FKs are DEFERRABLE (merge procedure)
-- ---------------------------------------------------------------------------
select pg_temp.expect_count($q$
  select 1 from pg_constraint k join pg_namespace n on n.oid = k.connamespace
   where n.nspname = 'clinical' and k.contype = 'f' and cardinality(k.conkey) = 2
     and exists (select 1 from pg_attribute a where a.attrelid = k.conrelid and a.attnum = any(k.conkey) and a.attname = 'patient_id')
     and not k.condeferrable
$q$, 0, 'every composite (x_id, patient_id) FK is DEFERRABLE');

-- ---------------------------------------------------------------------------
-- Views use security_invoker
-- ---------------------------------------------------------------------------
select pg_temp.expect_count($q$
  select 1 from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where n.nspname = 'clinical' and c.relkind = 'v'
     and not coalesce('security_invoker=true' = any(c.reloptions), false)
$q$, 0, 'every clinical view is security_invoker');

-- ---------------------------------------------------------------------------
-- Extensions and Storage
-- ---------------------------------------------------------------------------
select pg_temp.ok(exists (select 1 from pg_extension e join pg_namespace n on n.oid = e.extnamespace
                           where e.extname = 'pg_trgm' and n.nspname = 'extensions'),
                  'O4 pg_trgm installed in schema extensions');
select pg_temp.ok(exists (select 1 from pg_extension e join pg_namespace n on n.oid = e.extnamespace
                           where e.extname = 'vector' and n.nspname = 'extensions'),
                  'pgvector installed in schema extensions');
select pg_temp.ok(exists (select 1 from storage.buckets
                           where id = 'clinical-documents' and public = false
                             and allowed_mime_types @> array['application/pdf','application/dicom','application/gzip','application/octet-stream']),
                  'O5 clinical-documents bucket private, NIfTI MIME types allowed');
select pg_temp.expect_count($q$ select 1 from pg_policies where schemaname = 'storage' and tablename = 'objects' $q$, 0,
                  'storage.objects has zero policies (backend-signed URLs only)');

rollback;
