-- =============================================================================
-- CLINEXUS SYNTHETIC fixtures (decision O1: synthetic data only).
-- Included (\ir) INSIDE a test transaction, after _helpers.sql. Inserted as the
-- owner (postgres), then ROLLED BACK by the calling test. Nothing persists.
-- No real person, identifier or document. Emails use the reserved .invalid TLD.
--
-- Fixed ids (memorable prefixes):
--   10000000-...-00000000000N  auth users / profiles
--     1 admin, 2 doctor1 (A read_write), 3 doctor2 (B read), 4 records officer 1,
--     5 records officer 2, 6 patient-login for A, 7 doctor expired grant,
--     8 doctor revoked grant, 9 doctor deactivated
--   20000000-...-00000000000a / ...0b   patients A / B
--   30000000-...-000000000001           hospital
--   40000000-...-0000000000a1 / b1      documents
--   50000000-...-0000000000a1/a2/a3, b1/b2   extraction runs
--   60000000-...-0000000000a1/a2, b1    clinical events
--   70000000-...-0000000000a1           conflict (patient A)
--   80000000-...-0000000000a1           AI explanation (patient A)
--
-- A1 VALIDATION ITEM: inserting synthetic rows into auth.users as postgres must
-- be allowed on this project. If the platform forbids it, the profiles FK
-- cannot be satisfied in tests and these fixtures fail at the first insert.
-- =============================================================================

select pg_temp.become(null);

insert into auth.users (id, instance_id, aud, role, email, created_at, updated_at)
select v.id::uuid, '00000000-0000-0000-0000-000000000000'::uuid, 'authenticated', 'authenticated', v.email, now(), now()
  from (values
    ('10000000-0000-4000-8000-000000000001', 'synthetic.admin@clinexus.invalid'),
    ('10000000-0000-4000-8000-000000000002', 'synthetic.doctor1@clinexus.invalid'),
    ('10000000-0000-4000-8000-000000000003', 'synthetic.doctor2@clinexus.invalid'),
    ('10000000-0000-4000-8000-000000000004', 'synthetic.records1@clinexus.invalid'),
    ('10000000-0000-4000-8000-000000000005', 'synthetic.records2@clinexus.invalid'),
    ('10000000-0000-4000-8000-000000000006', 'synthetic.patient.a@clinexus.invalid'),
    ('10000000-0000-4000-8000-000000000007', 'synthetic.doctor.expired@clinexus.invalid'),
    ('10000000-0000-4000-8000-000000000008', 'synthetic.doctor.revoked@clinexus.invalid'),
    ('10000000-0000-4000-8000-000000000009', 'synthetic.doctor.inactive@clinexus.invalid')
  ) as v(id, email);

insert into clinical.patients (id, given_name, family_name, date_of_birth, date_of_birth_precision, sex_at_birth, registration_source)
values
  ('20000000-0000-4000-8000-00000000000a', 'Test', 'Patient A', '1980-01-01', 'year', 'unknown', 'backfill'),
  ('20000000-0000-4000-8000-00000000000b', 'Test', 'Patient B', '1980-01-01', 'year', 'unknown', 'backfill');

insert into clinical.profiles (id, role, display_name, patient_id, is_active, mfa_required, deactivated_at)
values
  ('10000000-0000-4000-8000-000000000001', 'admin',           'Synthetic Admin',          null, true,  true,  null),
  ('10000000-0000-4000-8000-000000000002', 'doctor',          'Synthetic Doctor 1',       null, true,  true,  null),
  ('10000000-0000-4000-8000-000000000003', 'doctor',          'Synthetic Doctor 2',       null, true,  true,  null),
  ('10000000-0000-4000-8000-000000000004', 'records_officer', 'Synthetic Records 1',      null, true,  true,  null),
  ('10000000-0000-4000-8000-000000000005', 'records_officer', 'Synthetic Records 2',      null, true,  true,  null),
  ('10000000-0000-4000-8000-000000000006', 'patient',         'Synthetic Patient A',      '20000000-0000-4000-8000-00000000000a', true, false, null),
  ('10000000-0000-4000-8000-000000000007', 'doctor',          'Synthetic Doctor Expired', null, true,  true,  null),
  ('10000000-0000-4000-8000-000000000008', 'doctor',          'Synthetic Doctor Revoked', null, true,  true,  null),
  ('10000000-0000-4000-8000-000000000009', 'doctor',          'Synthetic Doctor Inactive',null, false, true,  now());

insert into clinical.hospitals (id, name, short_code)
values ('30000000-0000-4000-8000-000000000001', 'Synthetic General Hospital', 'SYN_GH');

insert into clinical.patient_access_grants
  (profile_id, patient_id, grant_reason, access_level, starts_at, expires_at, granted_by, revoked_at, revoked_by)
values
  ('10000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-00000000000a', 'care_relationship',  'read_write', now() - interval '1 day', null, '10000000-0000-4000-8000-000000000001', null, null),
  ('10000000-0000-4000-8000-000000000003', '20000000-0000-4000-8000-00000000000b', 'care_relationship',  'read',       now() - interval '1 day', null, '10000000-0000-4000-8000-000000000001', null, null),
  ('10000000-0000-4000-8000-000000000004', '20000000-0000-4000-8000-00000000000a', 'records_management', 'read_write', now() - interval '1 day', null, '10000000-0000-4000-8000-000000000001', null, null),
  ('10000000-0000-4000-8000-000000000004', '20000000-0000-4000-8000-00000000000b', 'records_management', 'read_write', now() - interval '1 day', null, '10000000-0000-4000-8000-000000000001', null, null),
  ('10000000-0000-4000-8000-000000000005', '20000000-0000-4000-8000-00000000000a', 'records_management', 'read_write', now() - interval '1 day', null, '10000000-0000-4000-8000-000000000001', null, null),
  ('10000000-0000-4000-8000-000000000005', '20000000-0000-4000-8000-00000000000b', 'records_management', 'read_write', now() - interval '1 day', null, '10000000-0000-4000-8000-000000000001', null, null),
  ('10000000-0000-4000-8000-000000000007', '20000000-0000-4000-8000-00000000000a', 'care_relationship',  'read_write', now() - interval '2 days', now() - interval '1 day', '10000000-0000-4000-8000-000000000001', null, null),
  ('10000000-0000-4000-8000-000000000008', '20000000-0000-4000-8000-00000000000a', 'care_relationship',  'read_write', now() - interval '1 day', null, '10000000-0000-4000-8000-000000000001', now(), '10000000-0000-4000-8000-000000000001'),
  ('10000000-0000-4000-8000-000000000009', '20000000-0000-4000-8000-00000000000a', 'care_relationship',  'read_write', now() - interval '1 day', null, '10000000-0000-4000-8000-000000000001', null, null);

insert into clinical.patient_identifiers (patient_id, hospital_id, identifier_type, identifier_value, is_verified)
values
  ('20000000-0000-4000-8000-00000000000a', '30000000-0000-4000-8000-000000000001', 'mrn', 'SYN-MRN-0001', true),
  ('20000000-0000-4000-8000-00000000000b', '30000000-0000-4000-8000-000000000001', 'mrn', 'SYN-MRN-0002', true);

insert into clinical.documents
  (id, patient_id, ingest_patient_id, hospital_id, document_type, storage_path, original_filename, mime_type,
   file_size_bytes, sha256, page_count, document_date, document_date_precision, document_date_source,
   upload_channel, uploaded_by, processing_status, ocr_status, extraction_status)
values
  ('40000000-0000-4000-8000-0000000000a1', '20000000-0000-4000-8000-00000000000a', '20000000-0000-4000-8000-00000000000a',
   '30000000-0000-4000-8000-000000000001', 'discharge_summary',
   '20000000-0000-4000-8000-00000000000a/40000000-0000-4000-8000-0000000000a1/original/a0000000-0000-4000-8000-000000000001.pdf',
   'synthetic_a.pdf', 'application/pdf', 1024, repeat('a', 64), 1, '2024-02-10', 'day', 'stated_in_document',
   'records_officer', '10000000-0000-4000-8000-000000000004', 'processed', 'completed', 'completed'),
  ('40000000-0000-4000-8000-0000000000b1', '20000000-0000-4000-8000-00000000000b', '20000000-0000-4000-8000-00000000000b',
   '30000000-0000-4000-8000-000000000001', 'lab_report',
   '20000000-0000-4000-8000-00000000000b/40000000-0000-4000-8000-0000000000b1/original/b0000000-0000-4000-8000-000000000001.pdf',
   'synthetic_b.pdf', 'application/pdf', 2048, repeat('b', 64), 1, '2023-05-01', 'day', 'stated_in_document',
   'records_officer', '10000000-0000-4000-8000-000000000004', 'processed', 'completed', 'completed');

insert into clinical.extraction_runs
  (id, patient_id, document_id, run_type, pipeline_version, provider, model_repository, model_revision,
   model_version, inference_method, parameters, status, started_at, finished_at)
values
  ('50000000-0000-4000-8000-0000000000a1', '20000000-0000-4000-8000-00000000000a', '40000000-0000-4000-8000-0000000000a1',
   'text_layer_extraction', '0.1.0', 'pymupdf', null, null, 'synthetic', 'not_applicable', null, 'succeeded', now(), now()),
  ('50000000-0000-4000-8000-0000000000a2', '20000000-0000-4000-8000-00000000000a', '40000000-0000-4000-8000-0000000000a1',
   'entity_extraction', '0.1.0', 'internal', null, null, 'synthetic', null, null, 'succeeded', now(), now()),
  -- placeholder HF provenance: NOT a real model; repo and revision are synthetic
  ('50000000-0000-4000-8000-0000000000a3', '20000000-0000-4000-8000-00000000000a', '40000000-0000-4000-8000-0000000000a1',
   'ocr', '0.1.0', 'huggingface', 'synthetic-org/placeholder-ocr', '0123456789abcdef0123456789abcdef01234567',
   null, 'local', '{"dpi":300,"preprocessing":["deskew"]}', 'succeeded', now(), now()),
  ('50000000-0000-4000-8000-0000000000b1', '20000000-0000-4000-8000-00000000000b', '40000000-0000-4000-8000-0000000000b1',
   'text_layer_extraction', '0.1.0', 'pymupdf', null, null, 'synthetic', 'not_applicable', null, 'succeeded', now(), now()),
  ('50000000-0000-4000-8000-0000000000b2', '20000000-0000-4000-8000-00000000000b', '40000000-0000-4000-8000-0000000000b1',
   'entity_extraction', '0.1.0', 'internal', null, null, 'synthetic', null, null, 'succeeded', now(), now());

insert into clinical.document_pages (document_id, patient_id, page_number, page_text, text_source, text_status, text_run_id)
values
  ('40000000-0000-4000-8000-0000000000a1', '20000000-0000-4000-8000-00000000000a', 1,
   'SYNTHETIC DISCHARGE SUMMARY. Impression: type 2 diabetes mellitus. Started metformin 500 mg twice daily on 10 Feb 2024.',
   'pdf_text_layer', 'completed', '50000000-0000-4000-8000-0000000000a1'),
  ('40000000-0000-4000-8000-0000000000b1', '20000000-0000-4000-8000-00000000000b', 1,
   'SYNTHETIC LAB REPORT. Finding: iron deficiency anaemia.',
   'pdf_text_layer', 'completed', '50000000-0000-4000-8000-0000000000b1');

insert into clinical.clinical_events
  (id, patient_id, event_type, source_type, document_id, extraction_run_id, original_text,
   event_date_start, event_date_precision, event_date_basis, extraction_confidence,
   review_status, reviewed_by, reviewed_at)
values
  -- A: verified, undated (no date stated) -> shown in the 'undated' bucket
  ('60000000-0000-4000-8000-0000000000a1', '20000000-0000-4000-8000-00000000000a', 'condition', 'document_extraction',
   '40000000-0000-4000-8000-0000000000a1', '50000000-0000-4000-8000-0000000000a2', 'type 2 diabetes mellitus',
   null, 'unknown', 'unknown', 0.950, 'verified', '10000000-0000-4000-8000-000000000002', now()),
  -- A: unreviewed, dated
  ('60000000-0000-4000-8000-0000000000a2', '20000000-0000-4000-8000-00000000000a', 'medication', 'document_extraction',
   '40000000-0000-4000-8000-0000000000a1', '50000000-0000-4000-8000-0000000000a2', 'metformin 500 mg twice daily',
   '2024-02-10', 'day', 'stated', 0.900, 'unreviewed', null, null),
  -- B: verified
  ('60000000-0000-4000-8000-0000000000b1', '20000000-0000-4000-8000-00000000000b', 'condition', 'document_extraction',
   '40000000-0000-4000-8000-0000000000b1', '50000000-0000-4000-8000-0000000000b2', 'iron deficiency anaemia',
   '2023-05-01', 'day', 'stated', 0.880, 'verified', '10000000-0000-4000-8000-000000000003', now());

insert into clinical.conditions (event_id, clinical_status) values
  ('60000000-0000-4000-8000-0000000000a1', 'active'),
  ('60000000-0000-4000-8000-0000000000b1', 'active');
insert into clinical.medications (event_id, medication_action, drug_text, dose_value, dose_unit, frequency_text) values
  ('60000000-0000-4000-8000-0000000000a2', 'prescribed', 'metformin', 500, 'mg', 'twice daily');

insert into clinical.evidence
  (patient_id, document_id, page_number, locator_type, clinical_event_id, supports_field, supporting_text,
   char_start, char_end, text_version, extraction_method, extraction_run_id, extraction_confidence)
values
  ('20000000-0000-4000-8000-00000000000a', '40000000-0000-4000-8000-0000000000a1', 1, 'page_text',
   '60000000-0000-4000-8000-0000000000a1', 'whole_claim', 'type 2 diabetes mellitus', 41, 65, 1,
   'nlp_model', '50000000-0000-4000-8000-0000000000a2', 0.950),
  ('20000000-0000-4000-8000-00000000000a', '40000000-0000-4000-8000-0000000000a1', 1, 'page_text',
   '60000000-0000-4000-8000-0000000000a2', 'whole_claim', 'metformin 500 mg twice daily', 75, 103, 1,
   'nlp_model', '50000000-0000-4000-8000-0000000000a2', 0.900),
  ('20000000-0000-4000-8000-00000000000b', '40000000-0000-4000-8000-0000000000b1', 1, 'page_text',
   '60000000-0000-4000-8000-0000000000b1', 'whole_claim', 'iron deficiency anaemia', 31, 54, 1,
   'nlp_model', '50000000-0000-4000-8000-0000000000b2', 0.880);

insert into clinical.conflicts
  (id, patient_id, conflict_type, severity, description, detected_by, detection_rule_id, detection_rule_version, detected_by_run_id)
values
  ('70000000-0000-4000-8000-0000000000a1', '20000000-0000-4000-8000-00000000000a', 'other', 'low',
   'Synthetic conflict between two synthetic assertions.', 'rule', 'SYN_RULE_1', '1.0', '50000000-0000-4000-8000-0000000000a2');
insert into clinical.conflict_events (conflict_id, event_id, patient_id, role) values
  ('70000000-0000-4000-8000-0000000000a1', '60000000-0000-4000-8000-0000000000a1', '20000000-0000-4000-8000-00000000000a', 'primary'),
  ('70000000-0000-4000-8000-0000000000a1', '60000000-0000-4000-8000-0000000000a2', '20000000-0000-4000-8000-00000000000a', 'conflicting');

insert into clinical.ai_explanations
  (id, patient_id, explanation_type, provider, model_name, model_version, prompt_template_version,
   generated_text, input_snapshot_sha256, requested_by)
values
  ('80000000-0000-4000-8000-0000000000a1', '20000000-0000-4000-8000-00000000000a', 'timeline_summary', 'synthetic',
   'synthetic-model', '0', '0', 'SYNTHETIC AI SUMMARY (test only).', repeat('c', 64), '10000000-0000-4000-8000-000000000002');
insert into clinical.ai_explanation_events (explanation_id, event_id, patient_id) values
  ('80000000-0000-4000-8000-0000000000a1', '60000000-0000-4000-8000-0000000000a1', '20000000-0000-4000-8000-00000000000a');

-- fixtures must themselves satisfy every deferred rule: fire them now ...
set constraints all immediate;
-- ... then restore the declared modes (composite FKs stay IMMEDIATE; these three
-- constraint triggers are INITIALLY DEFERRED in the schema)
set constraints clinical.clinical_events_require_evidence, clinical.conflicts_min_events,
                clinical.patients_merge_check deferred;
