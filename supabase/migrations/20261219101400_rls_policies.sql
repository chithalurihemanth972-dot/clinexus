-- =============================================================================
-- CLINEXUS M15: row-level security policies
-- Spec: SECURITY_ARCHITECTURE.md §6 (updated for decisions O3, O6)
--
-- SECURITY-SENSITIVE. Review points:
--   * Every policy names its role (TO clinexus_*). None applies to PUBLIC,
--     anon, authenticated or service_role.
--   * clinexus_api: a RESTRICTIVE policy on every table requires app.profile_id
--     AND app.role. No identity means zero rows (fail closed).
--   * Helper calls are wrapped in (select ...) so they are evaluated once per
--     statement.
--   * Role gates:
--       - records_officer: identity/administrative tables only, no clinical content
--       - patient (O6): read-only; own patient row, identifiers and non-deleted
--         documents, plus clinical_events (and subtypes) that are
--         review_status='verified' AND record_status='active'. No pages,
--         evidence, runs, conflicts, relationships, artifacts or AI output.
--       - admin: no standing PHI. Sees patient data only through a grant
--         (break-glass), which is audited by trigger.
--   * The ONLY cross-patient read: clinexus_identity on identity columns of
--     patients / patient_identifiers, for records officers (decision O3).
--   * The ONLY `using (true)`: clinexus_auditor reading audit.access_log.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- A. clinexus_api hard gate on every table it can touch
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array[
    'profiles','staff_hospital_affiliations','patient_access_grants','hospitals','patients','patient_identifiers',
    'patient_match_candidates','documents','hospital_document_references','extraction_runs','document_pages',
    'document_artifacts','clinical_events','conditions','medications','allergies','investigations','imaging_studies',
    'event_relationships','conflicts','conflict_events','evidence','ai_explanations','ai_explanation_events']
  loop
    execute format($f$
      create policy %1$s_api_identity_required on clinical.%1$I
        as restrictive for all to clinexus_api
        using      ((select clinical.app_profile_id()) is not null and (select clinical.app_role()) is not null)
        with check ((select clinical.app_profile_id()) is not null and (select clinical.app_role()) is not null)
    $f$, t);
  end loop;
end
$$;

-- ---------------------------------------------------------------------------
-- B. Users and access (setting-based helpers only: no recursion)
-- ---------------------------------------------------------------------------
create policy profiles_api_select on clinical.profiles for select to clinexus_api
  using (id = (select clinical.app_profile_id()) or (select clinical.app_role()) = 'admin');
create policy profiles_api_insert on clinical.profiles for insert to clinexus_api
  with check ((select clinical.app_role()) = 'admin');
create policy profiles_api_update on clinical.profiles for update to clinexus_api
  using      ((select clinical.app_role()) = 'admin')
  with check ((select clinical.app_role()) = 'admin');

create policy affiliations_api_select on clinical.staff_hospital_affiliations for select to clinexus_api
  using (profile_id = (select clinical.app_profile_id()) or (select clinical.app_role()) = 'admin');
create policy affiliations_api_insert on clinical.staff_hospital_affiliations for insert to clinexus_api
  with check ((select clinical.app_role()) = 'admin');
create policy affiliations_api_update on clinical.staff_hospital_affiliations for update to clinexus_api
  using ((select clinical.app_role()) = 'admin') with check ((select clinical.app_role()) = 'admin');

create policy grants_api_select on clinical.patient_access_grants for select to clinexus_api
  using (profile_id = (select clinical.app_profile_id())
         or (select clinical.app_role()) in ('admin','records_officer'));
-- who may create which grant; the grantor recorded is always the caller
create policy grants_api_insert on clinical.patient_access_grants for insert to clinexus_api
  with check (
    granted_by = (select clinical.app_profile_id())
    and (
      (select clinical.app_role()) = 'admin'
      or ((select clinical.app_role()) = 'records_officer'
          and grant_reason in ('records_management','care_relationship','referral','patient_consent'))
      or ((select clinical.app_role()) = 'doctor'
          and grant_reason = 'break_glass' and profile_id = (select clinical.app_profile_id()))
    ));
create policy grants_api_update on clinical.patient_access_grants for update to clinexus_api
  using      ((select clinical.app_role()) in ('admin','records_officer'))
  with check ((select clinical.app_role()) in ('admin','records_officer')
              and (revoked_by is null or revoked_by = (select clinical.app_profile_id())));

-- grants: clinexus_identity copies grants to the merge target and revokes them on unmerge
create policy grants_identity_select on clinical.patient_access_grants for select to clinexus_identity
  using (patient_id in ((select clinical.app_merge_source()), (select clinical.app_merge_target())));
create policy grants_identity_insert on clinical.patient_access_grants for insert to clinexus_identity
  with check (patient_id = (select clinical.app_merge_target())
              and granted_by = (select clinical.app_profile_id()));
create policy grants_identity_update on clinical.patient_access_grants for update to clinexus_identity
  using      (patient_id = (select clinical.app_merge_target()))
  with check (patient_id = (select clinical.app_merge_target())
              and revoked_by = (select clinical.app_profile_id()));

-- ---------------------------------------------------------------------------
-- C. Hospitals (not PHI)
-- ---------------------------------------------------------------------------
create policy hospitals_api_select on clinical.hospitals for select to clinexus_api
  using ((select clinical.app_role()) is not null);
create policy hospitals_api_insert on clinical.hospitals for insert to clinexus_api
  with check ((select clinical.app_role()) = 'admin');
create policy hospitals_api_update on clinical.hospitals for update to clinexus_api
  using ((select clinical.app_role()) = 'admin') with check ((select clinical.app_role()) = 'admin');
create policy hospitals_worker_select on clinical.hospitals for select to clinexus_worker
  using ((select clinical.app_job_patient_id()) is not null);
create policy hospitals_identity_select on clinical.hospitals for select to clinexus_identity
  using ((select clinical.app_role()) = 'records_officer' and (select clinical.app_profile_id()) is not null);

-- ---------------------------------------------------------------------------
-- D. Patients and identifiers
-- ---------------------------------------------------------------------------
create policy patients_api_select on clinical.patients for select to clinexus_api
  using (id in (select clinical.app_accessible_patient_ids()));
-- A records officer may create a patient. Creating exposes nothing; reading it
-- back needs the records_management grant inserted in the same transaction
-- (so the insert must not use RETURNING).
create policy patients_api_insert on clinical.patients for insert to clinexus_api
  with check ((select clinical.app_role()) = 'records_officer' and status = 'active' and merged_into_patient_id is null);
create policy patients_api_update on clinical.patients for update to clinexus_api
  using      ((select clinical.app_role()) = 'records_officer' and id in (select clinical.app_writable_patient_ids()))
  with check ((select clinical.app_role()) = 'records_officer' and id in (select clinical.app_writable_patient_ids()));
create policy patients_worker_select on clinical.patients for select to clinexus_worker
  using (id = (select clinical.app_job_patient_id()));
-- O3: the deliberate cross-patient identity read (column grants limit it to identity columns)
create policy patients_identity_select on clinical.patients for select to clinexus_identity
  using ((select clinical.app_role()) = 'records_officer' and (select clinical.app_profile_id()) is not null);
create policy patients_identity_update on clinical.patients for update to clinexus_identity
  using      (id in ((select clinical.app_merge_source()), (select clinical.app_merge_target())))
  with check (id in ((select clinical.app_merge_source()), (select clinical.app_merge_target())));

create policy identifiers_api_select on clinical.patient_identifiers for select to clinexus_api
  using (patient_id in (select clinical.app_accessible_patient_ids()));
create policy identifiers_api_insert on clinical.patient_identifiers for insert to clinexus_api
  with check ((select clinical.app_role()) = 'records_officer' and patient_id in (select clinical.app_writable_patient_ids()));
create policy identifiers_api_update on clinical.patient_identifiers for update to clinexus_api
  using      ((select clinical.app_role()) = 'records_officer' and patient_id in (select clinical.app_writable_patient_ids()))
  with check ((select clinical.app_role()) = 'records_officer' and patient_id in (select clinical.app_writable_patient_ids()));
create policy identifiers_worker_select on clinical.patient_identifiers for select to clinexus_worker
  using (patient_id = (select clinical.app_job_patient_id()));
-- O3: cross-patient identifier lookup for duplicate detection (identity columns only)
create policy identifiers_identity_select on clinical.patient_identifiers for select to clinexus_identity
  using ((select clinical.app_role()) = 'records_officer' and (select clinical.app_profile_id()) is not null);
create policy identifiers_identity_update on clinical.patient_identifiers for update to clinexus_identity
  using      (patient_id in ((select clinical.app_merge_source()), (select clinical.app_merge_target())))
  with check (patient_id in ((select clinical.app_merge_source()), (select clinical.app_merge_target())));

-- match candidates
create policy pmc_api_select on clinical.patient_match_candidates for select to clinexus_api
  using ((select clinical.app_role()) = 'records_officer'
         and (patient_a_id in (select clinical.app_accessible_patient_ids())
              or patient_b_id in (select clinical.app_accessible_patient_ids())));
create policy pmc_worker_select on clinical.patient_match_candidates for select to clinexus_worker
  using ((select clinical.app_job_patient_id()) in (patient_a_id, patient_b_id));
create policy pmc_worker_insert on clinical.patient_match_candidates for insert to clinexus_worker
  with check ((select clinical.app_job_patient_id()) in (patient_a_id, patient_b_id) and status = 'pending_review');
create policy pmc_identity_select on clinical.patient_match_candidates for select to clinexus_identity
  using ((select clinical.app_role()) = 'records_officer' and (select clinical.app_profile_id()) is not null);
create policy pmc_identity_insert on clinical.patient_match_candidates for insert to clinexus_identity
  with check ((select clinical.app_role()) = 'records_officer' and (select clinical.app_profile_id()) is not null
              and status = 'pending_review');
create policy pmc_identity_update on clinical.patient_match_candidates for update to clinexus_identity
  using      ((select clinical.app_role()) = 'records_officer' and (select clinical.app_profile_id()) is not null)
  with check ((select clinical.app_role()) = 'records_officer' and (select clinical.app_profile_id()) is not null);

-- ---------------------------------------------------------------------------
-- E. Documents
-- ---------------------------------------------------------------------------
create policy documents_api_select on clinical.documents for select to clinexus_api
  using (patient_id in (select clinical.app_accessible_patient_ids())
         and ((select clinical.app_role()) in ('doctor','records_officer','admin')
              or ((select clinical.app_role()) = 'patient' and deleted_at is null)));
create policy documents_api_insert on clinical.documents for insert to clinexus_api
  with check ((select clinical.app_role()) in ('doctor','records_officer')
              and patient_id in (select clinical.app_writable_patient_ids())
              and ingest_patient_id = patient_id
              and uploaded_by = (select clinical.app_profile_id())
              and processing_status = 'pending_upload');
create policy documents_api_update on clinical.documents for update to clinexus_api
  using      ((select clinical.app_role()) in ('doctor','records_officer') and patient_id in (select clinical.app_writable_patient_ids()))
  with check ((select clinical.app_role()) in ('doctor','records_officer') and patient_id in (select clinical.app_writable_patient_ids())
              and (deleted_by is null or deleted_by = (select clinical.app_profile_id())));

create policy hdr_api_select on clinical.hospital_document_references for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor','records_officer','admin')
         and patient_id in (select clinical.app_accessible_patient_ids()));
create policy hdr_api_insert on clinical.hospital_document_references for insert to clinexus_api
  with check ((select clinical.app_role()) in ('doctor','records_officer')
              and patient_id in (select clinical.app_writable_patient_ids())
              and source = 'uploader_entered' and created_by = (select clinical.app_profile_id()));

create policy runs_api_select on clinical.extraction_runs for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor','records_officer','admin')
         and patient_id in (select clinical.app_accessible_patient_ids()));

-- raw machine text and derived files: clinicians only (not records officers, not patients)
create policy pages_api_select on clinical.document_pages for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor','admin')
         and patient_id in (select clinical.app_accessible_patient_ids()));
create policy artifacts_api_select on clinical.document_artifacts for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor','admin')
         and patient_id in (select clinical.app_accessible_patient_ids()));

-- ---------------------------------------------------------------------------
-- F. Clinical events (+ subtypes)
-- ---------------------------------------------------------------------------
create policy events_api_select on clinical.clinical_events for select to clinexus_api
  using (patient_id in (select clinical.app_accessible_patient_ids())
         and ((select clinical.app_role()) in ('doctor','admin')
              or ((select clinical.app_role()) = 'patient'
                  and review_status = 'verified' and record_status = 'active')));
create policy events_api_insert on clinical.clinical_events for insert to clinexus_api
  with check ((select clinical.app_role()) = 'doctor'
              and patient_id in (select clinical.app_writable_patient_ids())
              and source_type = 'manual_entry'
              and created_by = (select clinical.app_profile_id())
              and (review_status = 'unreviewed' or reviewed_by = (select clinical.app_profile_id())));
create policy events_api_update on clinical.clinical_events for update to clinexus_api
  using      ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids()))
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids())
              and (review_status = 'unreviewed' or reviewed_by = (select clinical.app_profile_id())));

-- Subtypes have no patient_id. SELECT visibility is exactly the parent's
-- visibility: the EXISTS subquery is itself filtered by clinical_events RLS.
do $$
declare t text;
begin
  foreach t in array array['conditions','medications','allergies','investigations','imaging_studies']
  loop
    execute format($f$
      create policy %1$s_api_select on clinical.%1$I for select to clinexus_api
        using (exists (select 1 from clinical.clinical_events e where e.id = event_id))
    $f$, t);
    execute format($f$
      create policy %1$s_api_insert on clinical.%1$I for insert to clinexus_api
        with check ((select clinical.app_role()) = 'doctor'
                    and exists (select 1 from clinical.clinical_events e
                                 where e.id = event_id
                                   and e.patient_id in (select clinical.app_writable_patient_ids())))
    $f$, t);
    execute format($f$
      create policy %1$s_worker_select on clinical.%1$I for select to clinexus_worker
        using (exists (select 1 from clinical.clinical_events e
                        where e.id = event_id and e.patient_id = (select clinical.app_job_patient_id())))
    $f$, t);
    execute format($f$
      create policy %1$s_worker_insert on clinical.%1$I for insert to clinexus_worker
        with check (exists (select 1 from clinical.clinical_events e
                             where e.id = event_id and e.patient_id = (select clinical.app_job_patient_id())))
    $f$, t);
  end loop;
end
$$;

-- ---------------------------------------------------------------------------
-- G. Relationships, conflicts, evidence: clinicians only
-- ---------------------------------------------------------------------------
create policy er_api_select on clinical.event_relationships for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor','admin') and patient_id in (select clinical.app_accessible_patient_ids()));
create policy er_api_insert on clinical.event_relationships for insert to clinexus_api
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids())
              and origin = 'manual' and created_by = (select clinical.app_profile_id()));
create policy er_api_update on clinical.event_relationships for update to clinexus_api
  using      ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids()))
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids())
              and (review_status = 'unreviewed' or reviewed_by = (select clinical.app_profile_id())));

create policy conflicts_api_select on clinical.conflicts for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor','admin') and patient_id in (select clinical.app_accessible_patient_ids()));
create policy conflicts_api_insert on clinical.conflicts for insert to clinexus_api
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids())
              and detected_by = 'manual' and created_by = (select clinical.app_profile_id())
              and status = 'open' and reviewed_by is null);
-- human-only resolution: the reviewer recorded must be the caller
create policy conflicts_api_update on clinical.conflicts for update to clinexus_api
  using      ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids()))
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids())
              and (status in ('open','in_review') or reviewed_by = (select clinical.app_profile_id())));

create policy conflict_events_api_select on clinical.conflict_events for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor','admin') and patient_id in (select clinical.app_accessible_patient_ids()));
create policy conflict_events_api_insert on clinical.conflict_events for insert to clinexus_api
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids()));

create policy evidence_api_select on clinical.evidence for select to clinexus_api
  using ((select clinical.app_role()) in ('doctor','admin') and patient_id in (select clinical.app_accessible_patient_ids()));
create policy evidence_api_insert on clinical.evidence for insert to clinexus_api
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids())
              and extraction_method = 'manual'
              and (source_match_status not in ('human_confirmed','human_rejected')
                   or verified_by = (select clinical.app_profile_id())));
create policy evidence_api_update on clinical.evidence for update to clinexus_api
  using      ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids()))
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_writable_patient_ids())
              and (source_match_status not in ('human_confirmed','human_rejected')
                   or verified_by = (select clinical.app_profile_id())));

-- ---------------------------------------------------------------------------
-- H. AI explanations: doctors only (O6: never patients; not records officers)
-- ---------------------------------------------------------------------------
create policy ai_api_select on clinical.ai_explanations for select to clinexus_api
  using ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_accessible_patient_ids()));
create policy ai_api_insert on clinical.ai_explanations for insert to clinexus_api
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_accessible_patient_ids())
              and requested_by = (select clinical.app_profile_id()) and status = 'generated');
create policy ai_api_update on clinical.ai_explanations for update to clinexus_api
  using      ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_accessible_patient_ids()))
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_accessible_patient_ids()));

create policy aee_api_select on clinical.ai_explanation_events for select to clinexus_api
  using ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_accessible_patient_ids()));
create policy aee_api_insert on clinical.ai_explanation_events for insert to clinexus_api
  with check ((select clinical.app_role()) = 'doctor' and patient_id in (select clinical.app_accessible_patient_ids()));

-- ---------------------------------------------------------------------------
-- I. clinexus_worker: one patient per transaction, on every patient-owned table
-- ---------------------------------------------------------------------------
create policy documents_worker_select on clinical.documents for select to clinexus_worker
  using (patient_id = (select clinical.app_job_patient_id()));
create policy documents_worker_update on clinical.documents for update to clinexus_worker
  using (patient_id = (select clinical.app_job_patient_id()))
  with check (patient_id = (select clinical.app_job_patient_id()));

do $$
declare t text;
begin
  -- select + insert
  foreach t in array array['hospital_document_references','extraction_runs','document_pages','document_artifacts',
                           'clinical_events','event_relationships','conflicts','conflict_events','evidence']
  loop
    execute format($f$
      create policy %1$s_worker_select on clinical.%1$I for select to clinexus_worker
        using (patient_id = (select clinical.app_job_patient_id()))
    $f$, t);
  end loop;
  -- update, where the worker has column grants
  foreach t in array array['extraction_runs','document_pages','clinical_events','event_relationships']
  loop
    execute format($f$
      create policy %1$s_worker_update on clinical.%1$I for update to clinexus_worker
        using      (patient_id = (select clinical.app_job_patient_id()))
        with check (patient_id = (select clinical.app_job_patient_id()))
    $f$, t);
  end loop;
  -- plain insert
  foreach t in array array['hospital_document_references','extraction_runs','document_pages','document_artifacts',
                           'conflict_events']
  loop
    execute format($f$
      create policy %1$s_worker_insert on clinical.%1$I for insert to clinexus_worker
        with check (patient_id = (select clinical.app_job_patient_id()))
    $f$, t);
  end loop;
end
$$;

-- inserts with extra guards: machine output is never pre-reviewed or pre-resolved
create policy clinical_events_worker_insert on clinical.clinical_events for insert to clinexus_worker
  with check (patient_id = (select clinical.app_job_patient_id())
              and source_type in ('document_extraction','structured_import')
              and review_status = 'unreviewed' and reviewed_by is null);
create policy event_relationships_worker_insert on clinical.event_relationships for insert to clinexus_worker
  with check (patient_id = (select clinical.app_job_patient_id())
              and origin <> 'manual' and review_status = 'unreviewed' and reviewed_by is null);
create policy conflicts_worker_insert on clinical.conflicts for insert to clinexus_worker
  with check (patient_id = (select clinical.app_job_patient_id())
              and detected_by in ('rule','model') and status = 'open'
              and reviewed_by is null and resolution_type is null and resolution_notes is null);
create policy evidence_worker_insert on clinical.evidence for insert to clinexus_worker
  with check (patient_id = (select clinical.app_job_patient_id())
              and extraction_method <> 'manual'
              and source_match_status not in ('human_confirmed','human_rejected') and verified_by is null);
create policy evidence_worker_update on clinical.evidence for update to clinexus_worker
  using      (patient_id = (select clinical.app_job_patient_id()))
  with check (patient_id = (select clinical.app_job_patient_id())
              and source_match_status not in ('human_confirmed','human_rejected'));

-- ---------------------------------------------------------------------------
-- J. clinexus_identity: re-pointing limited to the two patients of the merge
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['documents','hospital_document_references','extraction_runs','document_pages',
                           'document_artifacts','clinical_events','event_relationships','conflicts','conflict_events',
                           'evidence','ai_explanations','ai_explanation_events']
  loop
    execute format($f$
      create policy %1$s_identity_select on clinical.%1$I for select to clinexus_identity
        using (patient_id in ((select clinical.app_merge_source()), (select clinical.app_merge_target())))
    $f$, t);
    execute format($f$
      create policy %1$s_identity_update on clinical.%1$I for update to clinexus_identity
        using      (patient_id in ((select clinical.app_merge_source()), (select clinical.app_merge_target())))
        with check (patient_id in ((select clinical.app_merge_source()), (select clinical.app_merge_target())))
    $f$, t);
  end loop;
end
$$;

-- ---------------------------------------------------------------------------
-- K. audit.access_log: insert-only for writers, read-only for the auditor
-- ---------------------------------------------------------------------------
create policy access_log_api_insert on audit.access_log for insert to clinexus_api
  with check (db_role = current_user
              and actor_profile_id is not distinct from (select clinical.app_profile_id()));
create policy access_log_worker_insert on audit.access_log for insert to clinexus_worker
  with check (db_role = current_user and actor_profile_id is null);
create policy access_log_identity_insert on audit.access_log for insert to clinexus_identity
  with check (db_role = current_user
              and actor_profile_id = (select clinical.app_profile_id()));
-- the single `using (true)`: the auditor's purpose is to read the whole log (no PHI values in it)
create policy access_log_auditor_select on audit.access_log for select to clinexus_auditor
  using (true);
