-- =============================================================================
-- CLINEXUS M12: integrity, immutability, workflow and audit triggers
-- Spec: TABLE_SPECIFICATIONS.md (per-table constraints), ERD §8 (merge workflow)
--
-- Every function is SECURITY INVOKER with search_path = ''. Trigger bodies run
-- with the privileges and RLS of the role that caused them. Every existence
-- check FAILS CLOSED: a row the caller cannot see counts as missing and raises
-- an error. It never passes silently.
-- Error codes: 23000 (integrity violation) for data rules,
--              42501 (insufficient privilege) for actor / two-person rules.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- 0. Audit writer used by triggers and by the merge functions (M13)
-- ---------------------------------------------------------------------------
create or replace function clinical.write_audit(
  p_action        text,
  p_resource_type text,
  p_resource_id   uuid,
  p_patient_id    uuid,
  p_details       jsonb default null)
returns void
language sql
volatile
set search_path = ''
as $$
  insert into audit.access_log (actor_profile_id, actor_role, action, resource_type, resource_id, patient_id, outcome, details)
  values (
    clinical.app_profile_id(),
    coalesce(clinical.app_role(),
             case when clinical.app_job_patient_id() is not null then 'worker' else 'system' end),
    p_action, p_resource_type, p_resource_id, p_patient_id, 'allowed', p_details)
$$;
comment on function clinical.write_audit(text, text, uuid, uuid, jsonb) is
  'Append one audit.access_log row as the current role. details must hold ids/counts/field names only, never PHI values.';

-- ---------------------------------------------------------------------------
-- 1. updated_at maintenance
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array[
    'hospitals','patients','profiles','staff_hospital_affiliations','patient_access_grants','patient_identifiers',
    'documents','document_pages','patient_match_candidates','clinical_events','conditions','medications','allergies',
    'investigations','imaging_studies','conflicts','event_relationships','evidence','ai_explanations']
  loop
    execute format(
      'create trigger set_updated_at before update on clinical.%I for each row execute function clinical.tg_set_updated_at()', t);
  end loop;
end
$$;

-- ---------------------------------------------------------------------------
-- 2. Immutability
-- ---------------------------------------------------------------------------
-- Generic: only the columns named in the trigger arguments may change.
create or replace function clinical.tg_only_columns_mutable()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if (to_jsonb(new) - tg_argv) is distinct from (to_jsonb(old) - tg_argv) then
    raise exception '%.%: only these columns may change: %',
      tg_table_schema, tg_table_name, array_to_string(tg_argv, ', ')
      using errcode = '23000';
  end if;
  return new;
end
$$;

-- evidence: the quote and its location never change. A corrected span is a new row.
create trigger evidence_immutable before update on clinical.evidence
  for each row execute function clinical.tg_only_columns_mutable(
    'source_match_status','source_match_score','source_match_method','verified_by','verified_at','patient_id','updated_at');

-- AI output: immutable except status (and patient_id during an approved merge)
create trigger ai_explanations_immutable before update on clinical.ai_explanations
  for each row execute function clinical.tg_only_columns_mutable('status','patient_id','updated_at');

-- provenance: what ran (provider, HF repo, pinned revision, inference method,
-- parameters) can never be rewritten after the fact
create trigger extraction_runs_immutable before update on clinical.extraction_runs
  for each row execute function clinical.tg_only_columns_mutable('status','started_at','finished_at','error_message','patient_id');

create trigger document_artifacts_immutable before update on clinical.document_artifacts
  for each row execute function clinical.tg_only_columns_mutable('patient_id');

-- documents: the original file's identity is immutable. sha256 and size are set once.
create or replace function clinical.tg_documents_immutable()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.ingest_patient_id is distinct from old.ingest_patient_id
     or new.storage_bucket    is distinct from old.storage_bucket
     or new.storage_path      is distinct from old.storage_path
     or new.original_filename is distinct from old.original_filename
     or new.mime_type         is distinct from old.mime_type
     or new.uploaded_at       is distinct from old.uploaded_at
     or new.created_at        is distinct from old.created_at
     or (old.sha256          is not null and new.sha256          is distinct from old.sha256)
     or (old.file_size_bytes is not null and new.file_size_bytes is distinct from old.file_size_bytes)
  then
    raise exception 'documents: immutable column changed (identity of the original file)' using errcode = '23000';
  end if;
  return new;
end
$$;
create trigger documents_immutable before update on clinical.documents
  for each row execute function clinical.tg_documents_immutable();

-- ---------------------------------------------------------------------------
-- 3. Cross-row integrity (constraint triggers)
-- ---------------------------------------------------------------------------
-- 3a. canonical rows must themselves be canonical (no chains)
create or replace function clinical.tg_events_canonical_check()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  v_found     boolean;
  v_its_canon uuid;
begin
  if new.canonical_event_id is null then
    return null;
  end if;
  select true, e.canonical_event_id into v_found, v_its_canon
    from clinical.clinical_events e where e.id = new.canonical_event_id;
  if v_found is null then
    raise exception 'canonical event % not found or not visible', new.canonical_event_id using errcode = '23000';
  end if;
  if v_its_canon is not null then
    raise exception 'canonical event % is itself a duplicate (no chains)', new.canonical_event_id using errcode = '23000';
  end if;
  if exists (select 1 from clinical.clinical_events d where d.canonical_event_id = new.id) then
    raise exception 'event % has duplicates pointing to it and cannot become a duplicate', new.id using errcode = '23000';
  end if;
  return null;
end
$$;
create constraint trigger clinical_events_canonical_check
  after insert or update of canonical_event_id on clinical.clinical_events
  deferrable initially immediate
  for each row execute function clinical.tg_events_canonical_check();

-- 3b. every extracted event has whole_claim/concept evidence (checked at COMMIT)
create or replace function clinical.tg_events_require_evidence()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if not exists (select 1 from clinical.evidence ev
                  where ev.clinical_event_id = new.id
                    and ev.supports_field in ('whole_claim','concept')) then
    raise exception 'extracted event % has no whole_claim/concept evidence', new.id using errcode = '23000';
  end if;
  return null;
end
$$;
create constraint trigger clinical_events_require_evidence
  after insert on clinical.clinical_events
  deferrable initially deferred
  for each row
  when (new.source_type = 'document_extraction')
  execute function clinical.tg_events_require_evidence();

-- 3c. a conflict involves at least two primary/conflicting events (checked at COMMIT)
create or replace function clinical.tg_conflicts_min_events()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if (select count(*) from clinical.conflict_events ce
       where ce.conflict_id = new.id and ce.role in ('primary','conflicting')) < 2 then
    raise exception 'conflict % needs at least two primary/conflicting events', new.id using errcode = '23000';
  end if;
  return null;
end
$$;
create constraint trigger conflicts_min_events
  after insert on clinical.conflicts
  deferrable initially deferred
  for each row execute function clinical.tg_conflicts_min_events();

-- 3d. an imaging study's DICOM file belongs to the same patient and is type 'dicom'
create or replace function clinical.tg_imaging_dicom_check()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  v_doc_patient   uuid;
  v_doc_type      text;
  v_event_patient uuid;
begin
  if new.dicom_document_id is null then
    return null;
  end if;
  select d.patient_id, d.document_type into v_doc_patient, v_doc_type
    from clinical.documents d where d.id = new.dicom_document_id;
  select e.patient_id into v_event_patient
    from clinical.clinical_events e where e.id = new.event_id;
  if v_doc_patient is null or v_event_patient is null or v_doc_patient <> v_event_patient then
    raise exception 'DICOM document must belong to the same patient as the imaging event' using errcode = '23000';
  end if;
  if v_doc_type <> 'dicom' then
    raise exception 'dicom_document_id must reference a document of type dicom' using errcode = '23000';
  end if;
  return null;
end
$$;
create constraint trigger imaging_studies_dicom_check
  after insert or update of dicom_document_id on clinical.imaging_studies
  deferrable initially immediate
  for each row execute function clinical.tg_imaging_dicom_check();

-- 3e. merge target must be active, and a patient others merged into stays active (no chains)
create or replace function clinical.tg_patients_merge_check()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  v_target_status text;
begin
  if new.merged_into_patient_id is not null then
    select p.status into v_target_status from clinical.patients p where p.id = new.merged_into_patient_id;
    if v_target_status is distinct from 'active' then
      raise exception 'merge target % must be an active patient', new.merged_into_patient_id using errcode = '23000';
    end if;
  end if;
  if new.status <> 'active'
     and exists (select 1 from clinical.patients p where p.merged_into_patient_id = new.id) then
    raise exception 'patient % has records merged into it and must stay active', new.id using errcode = '23000';
  end if;
  return null;
end
$$;
create constraint trigger patients_merge_check
  after insert or update of status, merged_into_patient_id on clinical.patients
  deferrable initially deferred
  for each row execute function clinical.tg_patients_merge_check();

-- ---------------------------------------------------------------------------
-- 4. Two-person match / merge workflow (decision O3)
--
--   pending_review --(person 1)--> confirmed_duplicate --(person 2 != 1)--> merge_approved
--        |   ^                          |                                      |
--        |   +------(send back)---------+                    clinical.merge_patients()
--        +--(person 1)--> rejected_not_duplicate --(reopen)--> pending_review  |
--                                                                              v
--   unmerged <--unmerge_patients()-- unmerge_approved <--(person 2)-- unmerge_requested <--(person 1)-- merged
--
-- The trigger records the CALLING profile as the actor of each step (it ignores
-- any client-supplied actor value), timestamps it, allows only the columns of
-- that step to change, and writes an audit row for every transition.
-- ---------------------------------------------------------------------------
create or replace function clinical.tg_match_candidates_workflow()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  v_actor       uuid := clinical.app_profile_id();
  v_allowed     text[];
  v_source      uuid;
  v_src_status  text;
  v_src_into    uuid;
  v_action      text := 'update';
begin
  if tg_op = 'INSERT' then
    if new.status <> 'pending_review'
       or num_nonnulls(new.reviewed_by, new.reviewed_at, new.merge_target_patient_id, new.approved_by,
                       new.approved_at, new.merged_by, new.merged_at, new.merge_snapshot,
                       new.unmerge_requested_by, new.unmerge_approved_by, new.unmerged_by, new.unmerged_at) > 0 then
      raise exception 'match candidates are created as pending_review with no workflow fields' using errcode = '23000';
    end if;
    return new;
  end if;

  if v_actor is null then
    raise exception 'match workflow changes require app.profile_id' using errcode = '42501';
  end if;

  if new.status = old.status then
    v_allowed := array['review_notes'];

  elsif old.status = 'pending_review' and new.status = 'confirmed_duplicate' then
    new.reviewed_by := v_actor;  new.reviewed_at := now();
    v_allowed := array['reviewed_by','reviewed_at','review_notes','merge_target_patient_id'];

  elsif old.status = 'pending_review' and new.status = 'rejected_not_duplicate' then
    new.reviewed_by := v_actor;  new.reviewed_at := now();
    v_allowed := array['reviewed_by','reviewed_at','review_notes'];

  elsif old.status in ('confirmed_duplicate','rejected_not_duplicate') and new.status = 'pending_review' then
    -- send back / reopen: the earlier decision is cleared (the audit row keeps who did it)
    new.reviewed_by := null;  new.reviewed_at := null;  new.merge_target_patient_id := null;
    v_allowed := array['reviewed_by','reviewed_at','review_notes','merge_target_patient_id'];

  elsif old.status = 'confirmed_duplicate' and new.status = 'merge_approved' then
    if v_actor = old.reviewed_by then
      raise exception 'two-person rule: the merge approver must differ from the reviewer' using errcode = '42501';
    end if;
    new.approved_by := v_actor;  new.approved_at := now();
    v_allowed := array['approved_by','approved_at','review_notes'];

  elsif old.status = 'merge_approved' and new.status = 'merged' then
    if v_actor not in (old.reviewed_by, old.approved_by) then
      raise exception 'only the reviewer or the approver may execute the merge' using errcode = '42501';
    end if;
    v_source := case when old.merge_target_patient_id = old.patient_a_id then old.patient_b_id else old.patient_a_id end;
    select p.status, p.merged_into_patient_id into v_src_status, v_src_into
      from clinical.patients p where p.id = v_source;
    if v_src_status is distinct from 'merged' or v_src_into is distinct from old.merge_target_patient_id then
      raise exception 'status merged can only be set by clinical.merge_patients()' using errcode = '23000';
    end if;
    new.merged_by := v_actor;  new.merged_at := now();
    v_allowed := array['merged_by','merged_at','merge_snapshot'];
    v_action := 'merge';

  elsif old.status = 'merged' and new.status = 'unmerge_requested' then
    new.unmerge_requested_by := v_actor;
    v_allowed := array['unmerge_requested_by','review_notes'];

  elsif old.status = 'unmerge_requested' and new.status = 'merged' then
    -- unmerge request withdrawn or declined
    new.unmerge_requested_by := null;
    v_allowed := array['unmerge_requested_by','review_notes'];

  elsif old.status = 'unmerge_requested' and new.status = 'unmerge_approved' then
    if v_actor = old.unmerge_requested_by then
      raise exception 'two-person rule: the unmerge approver must differ from the requester' using errcode = '42501';
    end if;
    new.unmerge_approved_by := v_actor;
    v_allowed := array['unmerge_approved_by','review_notes'];

  elsif old.status = 'unmerge_approved' and new.status = 'unmerged' then
    if v_actor not in (old.unmerge_requested_by, old.unmerge_approved_by) then
      raise exception 'only the unmerge requester or approver may execute the unmerge' using errcode = '42501';
    end if;
    v_source := case when old.merge_target_patient_id = old.patient_a_id then old.patient_b_id else old.patient_a_id end;
    select p.status, p.merged_into_patient_id into v_src_status, v_src_into
      from clinical.patients p where p.id = v_source;
    if v_src_status is distinct from 'active' or v_src_into is not null then
      raise exception 'status unmerged can only be set by clinical.unmerge_patients()' using errcode = '23000';
    end if;
    new.unmerged_by := v_actor;  new.unmerged_at := now();
    v_allowed := array['unmerged_by','unmerged_at'];
    v_action := 'unmerge';

  else
    raise exception 'invalid match-candidate transition % -> %', old.status, new.status using errcode = '23000';
  end if;

  v_allowed := v_allowed || array['status','updated_at'];
  if (to_jsonb(new) - v_allowed) is distinct from (to_jsonb(old) - v_allowed) then
    raise exception 'columns outside the % -> % step were changed', old.status, new.status using errcode = '23000';
  end if;

  perform clinical.write_audit(v_action, 'patient_match_candidates', new.id, new.merge_target_patient_id,
            jsonb_build_object('from_status', old.status, 'to_status', new.status));
  return new;
end
$$;
create trigger patient_match_candidates_workflow
  before insert or update on clinical.patient_match_candidates
  for each row execute function clinical.tg_match_candidates_workflow();

-- ---------------------------------------------------------------------------
-- 5. Grant changes are always audited in the database too (not only in FastAPI)
-- ---------------------------------------------------------------------------
create or replace function clinical.tg_access_grants_audit()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  perform clinical.write_audit('grant_change', 'patient_access_grants', new.id, new.patient_id,
            jsonb_build_object('op', lower(tg_op), 'grant_reason', new.grant_reason,
                               'access_level', new.access_level, 'revoked', new.revoked_at is not null));
  if tg_op = 'INSERT' and new.grant_reason = 'break_glass' then
    perform clinical.write_audit('break_glass', 'patient_access_grants', new.id, new.patient_id,
              jsonb_build_object('expires_at', new.expires_at));
  end if;
  return null;
end
$$;
create trigger patient_access_grants_audit
  after insert or update on clinical.patient_access_grants
  for each row execute function clinical.tg_access_grants_audit();
