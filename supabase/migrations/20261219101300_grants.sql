-- =============================================================================
-- CLINEXUS M14: privileges. The exact grant matrix.
-- Spec: SECURITY_ARCHITECTURE.md §4.2 (updated for decisions O3, O6)
--
-- SECURITY-SENSITIVE. Review points:
--   * No DELETE, TRUNCATE, REFERENCES or TRIGGER for any application role.
--   * UPDATE is column-limited everywhere: U(cols) = only those columns.
--   * clinexus_identity sees only the minimum identity columns (O3): no clinical
--     content, and patient_id re-pointing only (scoped further by RLS to the
--     two patients of an approved merge).
--   * Nothing for PUBLIC, anon, authenticated or service_role.
--   * Grants alone expose nothing until M15 policies exist: RLS is already on.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 0. Belt and braces: nothing for the Supabase API roles or PUBLIC
-- ---------------------------------------------------------------------------
revoke all on all tables    in schema clinical from public, anon, authenticated, service_role;
revoke all on all tables    in schema audit    from public, anon, authenticated, service_role;
revoke all on all sequences in schema audit    from public, anon, authenticated, service_role;
revoke all on all functions in schema clinical from public, anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 1. Schema usage
-- ---------------------------------------------------------------------------
grant usage on schema clinical to clinexus_api, clinexus_worker, clinexus_identity;
grant usage on schema audit    to clinexus_api, clinexus_worker, clinexus_identity, clinexus_auditor;

-- ---------------------------------------------------------------------------
-- 2. Functions
-- ---------------------------------------------------------------------------
grant execute on function
  clinical.app_profile_id(), clinical.app_role(), clinical.app_job_patient_id(),
  clinical.app_merge_source(), clinical.app_merge_target(),
  clinical.app_accessible_patient_ids(), clinical.app_writable_patient_ids(),
  clinical.write_audit(text, text, uuid, uuid, jsonb)
  to clinexus_api, clinexus_worker, clinexus_identity;

grant execute on function clinical.merge_patients(uuid), clinical.unmerge_patients(uuid) to clinexus_identity;
-- Trigger functions need no EXECUTE grant (not checked when a trigger fires).

-- ---------------------------------------------------------------------------
-- 3. clinexus_api (FastAPI request path)
-- ---------------------------------------------------------------------------
grant select, insert on clinical.profiles to clinexus_api;
grant update (display_name, is_active, mfa_required, deactivated_at, deactivated_by,
              professional_registration_number, role)
  on clinical.profiles to clinexus_api;

grant select, insert on clinical.staff_hospital_affiliations to clinexus_api;
grant update (position_title, valid_to) on clinical.staff_hospital_affiliations to clinexus_api;

grant select, insert on clinical.patient_access_grants to clinexus_api;
grant update (expires_at, revoked_at, revoked_by, revocation_reason) on clinical.patient_access_grants to clinexus_api;

grant select, insert on clinical.hospitals to clinexus_api;
grant update (name, short_code, hospital_type, registration_number, city, state, postal_code,
              country_code, mrn_label, is_active)
  on clinical.hospitals to clinexus_api;

grant select, insert on clinical.patients to clinexus_api;
grant update (given_name, middle_name, family_name, date_of_birth, date_of_birth_precision, sex_at_birth,
              phone_e164, email, city, state, postal_code, country_code)
  on clinical.patients to clinexus_api;

grant select, insert on clinical.patient_identifiers to clinexus_api;
grant update (status, is_verified) on clinical.patient_identifiers to clinexus_api;

grant select on clinical.patient_match_candidates to clinexus_api;

grant select, insert on clinical.documents to clinexus_api;
grant update (title, document_type, hospital_id, document_date, document_date_precision, document_date_source,
              identity_verification_status, legal_hold, retention_until, deleted_at, deleted_by, deletion_reason)
  on clinical.documents to clinexus_api;

grant select, insert on clinical.hospital_document_references to clinexus_api;
grant select on clinical.document_pages, clinical.document_artifacts, clinical.extraction_runs to clinexus_api;

grant select, insert on clinical.clinical_events to clinexus_api;
grant update (review_status, reviewed_by, reviewed_at, record_status, superseded_by_event_id, canonical_event_id)
  on clinical.clinical_events to clinexus_api;

grant select, insert on clinical.conditions, clinical.medications, clinical.allergies,
                        clinical.investigations, clinical.imaging_studies to clinexus_api;

grant select, insert on clinical.event_relationships to clinexus_api;
grant update (review_status, reviewed_by, reviewed_at, record_status) on clinical.event_relationships to clinexus_api;

grant select, insert on clinical.conflicts to clinexus_api;
grant update (status, assigned_to, resolution_type, resolution_notes, reviewed_by, reviewed_at)
  on clinical.conflicts to clinexus_api;

grant select, insert on clinical.conflict_events to clinexus_api;

grant select, insert on clinical.evidence to clinexus_api;
grant update (source_match_status, source_match_score, source_match_method, verified_by, verified_at)
  on clinical.evidence to clinexus_api;

grant select, insert on clinical.ai_explanations to clinexus_api;
grant update (status) on clinical.ai_explanations to clinexus_api;
grant select, insert on clinical.ai_explanation_events to clinexus_api;

-- ---------------------------------------------------------------------------
-- 4. clinexus_worker (one patient per transaction via app.job_patient_id)
-- ---------------------------------------------------------------------------
grant select on clinical.hospitals, clinical.patients, clinical.patient_identifiers to clinexus_worker;
grant select, insert on clinical.patient_match_candidates to clinexus_worker;

grant select on clinical.documents to clinexus_worker;
grant update (processing_status, ocr_status, extraction_status, page_count, sha256, file_size_bytes, metadata,
              last_error, language, identity_match_score, identity_verification_status,
              document_date, document_date_precision, document_date_source)
  on clinical.documents to clinexus_worker;

grant select, insert on clinical.hospital_document_references to clinexus_worker;

grant select, insert on clinical.extraction_runs to clinexus_worker;
grant update (status, started_at, finished_at, error_message) on clinical.extraction_runs to clinexus_worker;

grant select, insert on clinical.document_pages to clinexus_worker;
grant update (page_text, text_source, text_status, text_version, text_run_id, ocr_confidence, ocr_confidence_method,
              page_image_path, width_px, height_px, rotation_degrees)
  on clinical.document_pages to clinexus_worker;

grant select, insert on clinical.document_artifacts to clinexus_worker;

grant select, insert on clinical.clinical_events to clinexus_worker;
grant update (record_status, superseded_by_event_id, canonical_event_id) on clinical.clinical_events to clinexus_worker;

grant select, insert on clinical.conditions, clinical.medications, clinical.allergies,
                        clinical.investigations, clinical.imaging_studies to clinexus_worker;

grant select, insert on clinical.event_relationships to clinexus_worker;
grant update (record_status) on clinical.event_relationships to clinexus_worker;

-- conflicts: insert only. The worker can NEVER change status or resolution.
grant select, insert on clinical.conflicts, clinical.conflict_events to clinexus_worker;

grant select, insert on clinical.evidence to clinexus_worker;
grant update (source_match_status, source_match_score, source_match_method) on clinical.evidence to clinexus_worker;

-- ---------------------------------------------------------------------------
-- 5. clinexus_identity: minimum identity columns (O3), merge re-pointing only
-- ---------------------------------------------------------------------------
grant select on clinical.hospitals to clinexus_identity;

grant select (id, status, merged_into_patient_id, given_name, middle_name, family_name, full_name_search,
              date_of_birth, date_of_birth_precision, sex_at_birth)
  on clinical.patients to clinexus_identity;
grant update (status, merged_into_patient_id) on clinical.patients to clinexus_identity;

grant select (id, patient_id, hospital_id, identifier_type, identifier_value, status)
  on clinical.patient_identifiers to clinexus_identity;
grant update (patient_id) on clinical.patient_identifiers to clinexus_identity;

grant select, insert on clinical.patient_match_candidates to clinexus_identity;
grant update (status, review_notes, reviewed_by, reviewed_at, merge_target_patient_id, approved_by, approved_at,
              merged_by, merged_at, merge_snapshot, unmerge_requested_by, unmerge_approved_by, unmerged_by, unmerged_at)
  on clinical.patient_match_candidates to clinexus_identity;

grant select, insert on clinical.patient_access_grants to clinexus_identity;
grant update (revoked_at, revoked_by, revocation_reason) on clinical.patient_access_grants to clinexus_identity;

-- re-pointing only: ids + patient_id, never content
grant select (id, patient_id), update (patient_id) on
  clinical.documents, clinical.hospital_document_references, clinical.extraction_runs, clinical.document_pages,
  clinical.document_artifacts, clinical.clinical_events, clinical.event_relationships, clinical.conflicts,
  clinical.evidence
  to clinexus_identity;
grant select (id, patient_id, status), update (patient_id, status) on clinical.ai_explanations to clinexus_identity;
grant select (conflict_id, event_id, patient_id), update (patient_id) on clinical.conflict_events to clinexus_identity;
grant select (explanation_id, event_id, patient_id), update (patient_id) on clinical.ai_explanation_events to clinexus_identity;

-- ---------------------------------------------------------------------------
-- 6. audit.access_log: writers INSERT only, auditor SELECT only
-- ---------------------------------------------------------------------------
grant insert on audit.access_log to clinexus_api, clinexus_worker, clinexus_identity;
grant usage on sequence audit.access_log_id_seq to clinexus_api, clinexus_worker, clinexus_identity;
grant select on audit.access_log to clinexus_auditor;
