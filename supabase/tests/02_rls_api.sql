-- =============================================================================
-- CLINEXUS TEST 02: clinexus_api RLS. Covers V7, V8, V9, V10, decision O6.
-- Synthetic fixtures, rolled back.
-- =============================================================================
\set ON_ERROR_STOP on
begin;
\ir _helpers.sql
\ir _fixtures.sql

-- ---------------------------------------------------------------------------
-- V7: fail closed. No app.* identity means zero rows everywhere, for every role.
-- ---------------------------------------------------------------------------
select pg_temp.become('clinexus_api');
do $$
declare t text;
begin
  foreach t in array array[
    'profiles','staff_hospital_affiliations','patient_access_grants','hospitals','patients','patient_identifiers',
    'patient_match_candidates','documents','hospital_document_references','extraction_runs','document_pages',
    'document_artifacts','clinical_events','conditions','medications','allergies','investigations','imaging_studies',
    'event_relationships','conflicts','conflict_events','evidence','ai_explanations','ai_explanation_events',
    'v_patient_timeline','v_review_queue']
  loop
    perform pg_temp.expect_count(format('select 1 from clinical.%I', t), 0, 'V7 api without identity: ' || t);
  end loop;
end
$$;

select pg_temp.become('clinexus_worker');
do $$
declare t text;
begin
  foreach t in array array['hospitals','patients','patient_identifiers','patient_match_candidates','documents',
    'hospital_document_references','extraction_runs','document_pages','document_artifacts','clinical_events',
    'conditions','medications','event_relationships','conflicts','conflict_events','evidence']
  loop
    perform pg_temp.expect_count(format('select 1 from clinical.%I', t), 0, 'V7 worker without job patient: ' || t);
  end loop;
end
$$;

select pg_temp.become('clinexus_identity');
select pg_temp.expect_count('select id from clinical.patients', 0, 'V7 identity without identity: patients');
select pg_temp.expect_count('select id from clinical.patient_identifiers', 0, 'V7 identity without identity: identifiers');
select pg_temp.expect_count('select id from clinical.documents', 0, 'V7 identity without merge scope: documents');

-- Insert without identity is rejected too
select pg_temp.become('clinexus_api');
select pg_temp.expect_error($q$
  insert into clinical.hospitals (name, short_code) values ('Synthetic X', 'SYN_X')
$q$, '42501', 'V7 api insert without identity -> RLS violation');

-- ---------------------------------------------------------------------------
-- O6: patient = read-only, clinician-reviewed items only, no AI
--     (runs before V8, which verifies more events)
-- ---------------------------------------------------------------------------
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000006', 'patient');
select pg_temp.expect_count('select 1 from clinical.patients', 1, 'O6 patient sees own patient row');
select pg_temp.expect_count('select 1 from clinical.patient_identifiers', 1, 'O6 patient sees own identifiers');
select pg_temp.expect_count('select 1 from clinical.documents', 1, 'O6 patient sees own (non-deleted) documents');
select pg_temp.expect_count('select 1 from clinical.clinical_events', 1, 'O6 patient sees only verified + active events');
select pg_temp.expect_count('select 1 from clinical.conditions', 1, 'O6 patient sees subtype of the verified event');
select pg_temp.expect_count('select 1 from clinical.medications', 0, 'O6 patient: unreviewed event subtype hidden');
select pg_temp.expect_count('select 1 from clinical.document_pages', 0, 'O6 patient: no raw page text');
select pg_temp.expect_count('select 1 from clinical.evidence', 0, 'O6 patient: no evidence rows');
select pg_temp.expect_count('select 1 from clinical.extraction_runs', 0, 'O6 patient: no runs');
select pg_temp.expect_count('select 1 from clinical.conflicts', 0, 'O6 patient: no conflicts');
select pg_temp.expect_count('select 1 from clinical.event_relationships', 0, 'O6 patient: no relationships');
select pg_temp.expect_count('select 1 from clinical.ai_explanations', 0, 'O6 patient: no AI explanations');
select pg_temp.expect_count('select 1 from clinical.document_artifacts', 0, 'O6 patient: no artifacts');
select pg_temp.expect_count('select 1 from clinical.patient_match_candidates', 0, 'O6 patient: no match candidates');
select pg_temp.expect_error($q$
  insert into clinical.clinical_events (patient_id, event_type, source_type, original_text, created_by)
  values ('20000000-0000-4000-8000-00000000000a', 'symptom', 'manual_entry', 'synthetic', '10000000-0000-4000-8000-000000000006')
$q$, '42501', 'O6 patient cannot write events');
select pg_temp.expect_affected($q$
  update clinical.patients set given_name = 'X' where id = '20000000-0000-4000-8000-00000000000a'
$q$, 0, 'O6 patient cannot update own demographics');
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000006', 'doctor');
select pg_temp.expect_count('select 1 from clinical.patients', 0, 'O6 patient claiming doctor role: 0 rows');

-- ---------------------------------------------------------------------------
-- V8: doctor 1 has a read_write grant on A only
-- ---------------------------------------------------------------------------
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000002', 'doctor');
select pg_temp.expect_count('select 1 from clinical.patients', 1, 'V8 doctor1 sees exactly 1 patient');
select pg_temp.expect_count($q$ select 1 from clinical.clinical_events where patient_id = '20000000-0000-4000-8000-00000000000a' $q$, 2, 'V8 doctor1 sees A''s events');
select pg_temp.expect_count($q$ select 1 from clinical.clinical_events where patient_id = '20000000-0000-4000-8000-00000000000b' $q$, 0, 'V8 doctor1 sees 0 events of B');
select pg_temp.expect_count('select 1 from clinical.evidence', 2, 'V8 doctor1 sees A''s evidence only');
select pg_temp.expect_count('select 1 from clinical.document_pages', 1, 'V8 doctor1 sees A''s page only');
select pg_temp.expect_count('select 1 from clinical.conditions', 1, 'V8 doctor1 sees A''s condition subtype only');
select pg_temp.expect_count('select 1 from clinical.ai_explanations', 1, 'V8 doctor1 sees A''s AI explanation');
select pg_temp.expect_count('select 1 from clinical.patient_match_candidates', 0, 'V8 doctor sees no match candidates');
select pg_temp.expect_count('select 1 from clinical.profiles', 1, 'V8 doctor sees only own profile');

select pg_temp.expect_error($q$
  insert into clinical.clinical_events (patient_id, event_type, source_type, original_text, created_by)
  values ('20000000-0000-4000-8000-00000000000b', 'symptom', 'manual_entry', 'synthetic note', '10000000-0000-4000-8000-000000000002')
$q$, '42501', 'V8 doctor1 insert for B -> WITH CHECK violation');

select pg_temp.expect_affected($q$
  insert into clinical.clinical_events (patient_id, event_type, source_type, original_text, created_by)
  values ('20000000-0000-4000-8000-00000000000a', 'symptom', 'manual_entry', 'synthetic note', '10000000-0000-4000-8000-000000000002')
$q$, 1, 'V8 doctor1 manual entry for A succeeds');

select pg_temp.expect_error($q$
  insert into clinical.clinical_events (patient_id, event_type, source_type, original_text, created_by)
  values ('20000000-0000-4000-8000-00000000000a', 'symptom', 'manual_entry', 'synthetic note', '10000000-0000-4000-8000-000000000003')
$q$, '42501', 'V8 manual entry must be authored by the caller');

select pg_temp.expect_affected($q$
  update clinical.clinical_events
     set review_status = 'verified', reviewed_by = '10000000-0000-4000-8000-000000000002', reviewed_at = now()
   where id = '60000000-0000-4000-8000-0000000000a2'
$q$, 1, 'V8 doctor1 verifies an A event (read_write grant)');

select pg_temp.expect_error($q$
  update clinical.clinical_events
     set review_status = 'rejected', reviewed_by = '10000000-0000-4000-8000-000000000003', reviewed_at = now()
   where id = '60000000-0000-4000-8000-0000000000a2'
$q$, '42501', 'V8 reviewer recorded must be the caller');

select pg_temp.expect_error($q$
  update clinical.clinical_events set original_text = 'tampered' where id = '60000000-0000-4000-8000-0000000000a1'
$q$, '42501', 'V8 api cannot UPDATE original_text (column grant)');

select pg_temp.expect_error($q$
  delete from clinical.clinical_events where id = '60000000-0000-4000-8000-0000000000a1'
$q$, '42501', 'V8 api has no DELETE');

-- doctor 2 has a READ grant on B: reads, cannot write
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000003', 'doctor');
select pg_temp.expect_count('select 1 from clinical.clinical_events', 1, 'V8 doctor2 reads B''s event');
select pg_temp.expect_affected($q$
  update clinical.clinical_events set record_status = 'entered_in_error' where id = '60000000-0000-4000-8000-0000000000b1'
$q$, 0, 'V8 doctor2 (read grant) updates 0 rows');

-- ---------------------------------------------------------------------------
-- V9: records officer: identity/admin data yes, clinical content no
-- ---------------------------------------------------------------------------
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000004', 'records_officer');
select pg_temp.expect_count('select 1 from clinical.patients', 2, 'V9 records officer sees granted patients');
select pg_temp.expect_count('select 1 from clinical.documents', 2, 'V9 records officer reads documents');
select pg_temp.expect_count('select 1 from clinical.patient_identifiers', 2, 'V9 records officer reads identifiers');
select pg_temp.expect_count('select 1 from clinical.extraction_runs', 5, 'V9 records officer reads processing runs');
select pg_temp.expect_count('select 1 from clinical.clinical_events', 0, 'V9 records officer: 0 clinical_events');
select pg_temp.expect_count('select 1 from clinical.conditions', 0, 'V9 records officer: 0 conditions');
select pg_temp.expect_count('select 1 from clinical.document_pages', 0, 'V9 records officer: 0 page texts');
select pg_temp.expect_count('select 1 from clinical.evidence', 0, 'V9 records officer: 0 evidence');
select pg_temp.expect_count('select 1 from clinical.conflicts', 0, 'V9 records officer: 0 conflicts');
select pg_temp.expect_count('select 1 from clinical.ai_explanations', 0, 'V9 records officer: 0 AI explanations');
select pg_temp.expect_count('select 1 from clinical.v_patient_timeline', 0, 'V9 records officer: empty timeline');

-- records officer creates a patient, then the grant, then can read it
select pg_temp.expect_affected($q$
  insert into clinical.patients (id, given_name, family_name, registration_source)
  values ('20000000-0000-4000-8000-00000000000c', 'Test', 'Patient C', 'records_officer')
$q$, 1, 'V9 records officer creates a patient (no RETURNING)');
select pg_temp.expect_count($q$ select 1 from clinical.patients where id = '20000000-0000-4000-8000-00000000000c' $q$, 0,
  'V9 new patient not readable before a grant exists');
select pg_temp.expect_affected($q$
  insert into clinical.patient_access_grants (profile_id, patient_id, grant_reason, access_level, granted_by)
  values ('10000000-0000-4000-8000-000000000004', '20000000-0000-4000-8000-00000000000c', 'records_management', 'read_write',
          '10000000-0000-4000-8000-000000000004')
$q$, 1, 'V9 records officer grants itself records_management');
select pg_temp.expect_count($q$ select 1 from clinical.patients where id = '20000000-0000-4000-8000-00000000000c' $q$, 1,
  'V9 new patient readable after the grant');
select pg_temp.expect_error($q$
  insert into clinical.patient_access_grants (profile_id, patient_id, grant_reason, access_level, granted_by, justification, expires_at)
  values ('10000000-0000-4000-8000-000000000004', '20000000-0000-4000-8000-00000000000a', 'break_glass', 'read',
          '10000000-0000-4000-8000-000000000004', 'synthetic', now() + interval '1 hour')
$q$, '42501', 'V9 records officer cannot create break-glass grants');

-- ---------------------------------------------------------------------------
-- V10: expired, revoked, deactivated, role mismatch, admin without grant
-- ---------------------------------------------------------------------------
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000007', 'doctor');
select pg_temp.expect_count('select 1 from clinical.clinical_events', 0, 'V10 expired grant: 0 rows');
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000008', 'doctor');
select pg_temp.expect_count('select 1 from clinical.clinical_events', 0, 'V10 revoked grant: 0 rows');
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000009', 'doctor');
select pg_temp.expect_count('select 1 from clinical.clinical_events', 0, 'V10 deactivated profile: 0 rows');
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000004', 'doctor');
select pg_temp.expect_count('select 1 from clinical.clinical_events', 0, 'V10 app.role != profile role (records officer claiming doctor): 0 rows');
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000001', 'admin');
select pg_temp.expect_count('select 1 from clinical.patients', 0, 'V10 admin has no standing PHI access');
select pg_temp.expect_count('select 1 from clinical.profiles', 9, 'V10 admin manages all profiles');

-- doctor break-glass: self only, justified, <= 24 h, audited
select pg_temp.become('clinexus_api', '10000000-0000-4000-8000-000000000003', 'doctor');
select pg_temp.expect_affected($q$
  insert into clinical.patient_access_grants (profile_id, patient_id, grant_reason, access_level, granted_by, justification, expires_at)
  values ('10000000-0000-4000-8000-000000000003', '20000000-0000-4000-8000-00000000000a', 'break_glass', 'read',
          '10000000-0000-4000-8000-000000000003', 'synthetic emergency', now() + interval '2 hours')
$q$, 1, 'V10 doctor break-glass grant for self');
select pg_temp.expect_count($q$ select 1 from clinical.clinical_events where patient_id = '20000000-0000-4000-8000-00000000000a' $q$, 3,
  'V10 break-glass grant gives read access (2 fixture events + 1 manual entry from V8)');
select pg_temp.become(null);
select pg_temp.expect_count($q$ select 1 from audit.access_log where action = 'break_glass' and patient_id = '20000000-0000-4000-8000-00000000000a' $q$, 1,
  'V10 break-glass audited by trigger');

rollback;
