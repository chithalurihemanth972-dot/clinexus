-- =============================================================================
-- CLINEXUS M13: two-person-approved patient merge and exact unmerge
-- Spec: ENTITY_RELATIONSHIP_DESIGN.md §8, decision O3
--
-- SECURITY INVOKER (NOT definer). Only clinexus_identity gets EXECUTE (M14),
-- and these functions work only because of that role's column grants and RLS:
--   * RLS limits every UPDATE to the two patients named in the
--     transaction-local settings app.merge_source_patient_id and
--     app.merge_target_patient_id, and the function checks that they match
--     the approved candidate.
--   * The candidate must be 'merge_approved' (reviewer != approver, CHECK +
--     trigger). The executor must be the reviewer or the approver.
-- Merge records every moved row id in merge_snapshot. Unmerge moves back
-- EXACTLY those rows. If anything created after the merge depends on them
-- across patients, the deferred composite FKs reject the whole unmerge at
-- COMMIT and nothing changes. Nothing is guessed.
-- documents.ingest_patient_id and storage paths never change.
-- Must be called inside an explicit transaction that FastAPI commits.
-- =============================================================================

create or replace function clinical.merge_patients(p_candidate_id uuid)
returns jsonb
language plpgsql
volatile
set search_path = ''
as $$
declare
  c          clinical.patient_match_candidates%rowtype;
  v_source   uuid;
  v_target   uuid;
  v_ids      uuid[];
  v_n        bigint;
  v_snapshot jsonb := '{}'::jsonb;
  v_counts   jsonb := '{}'::jsonb;
  t          text;
begin
  if clinical.app_profile_id() is null or clinical.app_role() is distinct from 'records_officer' then
    raise exception 'merge requires a records-officer identity' using errcode = '42501';
  end if;

  select * into c from clinical.patient_match_candidates where id = p_candidate_id for update;
  if not found then
    raise exception 'match candidate % not found', p_candidate_id using errcode = 'P0002';
  end if;
  if c.status <> 'merge_approved' then
    raise exception 'candidate must be merge_approved (two-person approval) before merging; status is %', c.status
      using errcode = '23000';
  end if;

  v_target := c.merge_target_patient_id;
  v_source := case when c.patient_a_id = v_target then c.patient_b_id else c.patient_a_id end;

  if clinical.app_merge_source() is distinct from v_source or clinical.app_merge_target() is distinct from v_target then
    raise exception 'merge scope settings do not match the approved candidate' using errcode = '42501';
  end if;
  if clinical.app_profile_id() not in (c.reviewed_by, c.approved_by) then
    raise exception 'only the reviewer or the approver may execute the merge' using errcode = '42501';
  end if;

  perform 1 from clinical.patients where id in (v_source, v_target) for update;
  if (select count(*) from clinical.patients where id in (v_source, v_target) and status = 'active') <> 2 then
    raise exception 'both patients must be active to merge' using errcode = '23000';
  end if;

  set constraints all deferred;

  -- tables with their own id: re-point and snapshot the ids
  foreach t in array array[
    'patient_identifiers','documents','hospital_document_references','extraction_runs','document_pages',
    'document_artifacts','clinical_events','event_relationships','conflicts','evidence','ai_explanations']
  loop
    execute format(
      'with moved as (update clinical.%I set patient_id = $1 where patient_id = $2 returning id) '
      'select coalesce(array_agg(id), ''{}''::uuid[]) from moved', t)
      into v_ids using v_target, v_source;
    v_snapshot := v_snapshot || jsonb_build_object(t, to_jsonb(v_ids));
    v_counts   := v_counts   || jsonb_build_object(t, cardinality(v_ids));
  end loop;

  -- link tables (composite PK): restored on unmerge through their parents
  update clinical.conflict_events set patient_id = v_target where patient_id = v_source;
  get diagnostics v_n = row_count;
  v_counts := v_counts || jsonb_build_object('conflict_events', v_n);

  update clinical.ai_explanation_events set patient_id = v_target where patient_id = v_source;
  get diagnostics v_n = row_count;
  v_counts := v_counts || jsonb_build_object('ai_explanation_events', v_n);

  -- carry over the source's active access grants (de-duplicated); revoked again on unmerge
  with copied as (
    insert into clinical.patient_access_grants
           (profile_id, patient_id, grant_reason, access_level, justification, starts_at, expires_at, granted_by)
    select g.profile_id, v_target, g.grant_reason, g.access_level, g.justification, g.starts_at, g.expires_at,
           clinical.app_profile_id()
      from clinical.patient_access_grants g
     where g.patient_id = v_source
       and g.revoked_at is null
       and (g.expires_at is null or g.expires_at > now())
       and not exists (select 1 from clinical.patient_access_grants x
                        where x.profile_id = g.profile_id and x.patient_id = v_target
                          and x.grant_reason = g.grant_reason and x.revoked_at is null)
    returning id)
  select coalesce(array_agg(id), '{}'::uuid[]) into v_ids from copied;
  v_snapshot := v_snapshot || jsonb_build_object('copied_grant_ids', to_jsonb(v_ids));
  v_counts   := v_counts   || jsonb_build_object('copied_grants', cardinality(v_ids));

  update clinical.patients set status = 'merged', merged_into_patient_id = v_target where id = v_source;

  -- summaries over the combined record are no longer valid
  update clinical.ai_explanations set status = 'stale' where patient_id = v_target and status = 'generated';

  update clinical.patient_match_candidates
     set status = 'merged', merge_snapshot = v_snapshot
   where id = p_candidate_id;

  perform clinical.write_audit('merge', 'patients', v_source, v_target,
            jsonb_build_object('candidate_id', p_candidate_id, 'target_patient_id', v_target, 'moved', v_counts));
  return v_counts;
end
$$;

create or replace function clinical.unmerge_patients(p_candidate_id uuid)
returns jsonb
language plpgsql
volatile
set search_path = ''
as $$
declare
  c        clinical.patient_match_candidates%rowtype;
  v_source uuid;
  v_target uuid;
  v_ids    uuid[];
  v_n      bigint;
  v_counts jsonb := '{}'::jsonb;
  t        text;
begin
  if clinical.app_profile_id() is null or clinical.app_role() is distinct from 'records_officer' then
    raise exception 'unmerge requires a records-officer identity' using errcode = '42501';
  end if;

  select * into c from clinical.patient_match_candidates where id = p_candidate_id for update;
  if not found then
    raise exception 'match candidate % not found', p_candidate_id using errcode = 'P0002';
  end if;
  if c.status <> 'unmerge_approved' then
    raise exception 'candidate must be unmerge_approved (two-person approval) before unmerging; status is %', c.status
      using errcode = '23000';
  end if;

  v_target := c.merge_target_patient_id;
  v_source := case when c.patient_a_id = v_target then c.patient_b_id else c.patient_a_id end;

  if clinical.app_merge_source() is distinct from v_source or clinical.app_merge_target() is distinct from v_target then
    raise exception 'merge scope settings do not match the candidate' using errcode = '42501';
  end if;
  if clinical.app_profile_id() not in (c.unmerge_requested_by, c.unmerge_approved_by) then
    raise exception 'only the unmerge requester or approver may execute the unmerge' using errcode = '42501';
  end if;

  perform 1 from clinical.patients where id in (v_source, v_target) for update;
  if not exists (select 1 from clinical.patients
                  where id = v_source and status = 'merged' and merged_into_patient_id = v_target) then
    raise exception 'source patient is not merged into the target' using errcode = '23000';
  end if;

  set constraints all deferred;

  update clinical.patients set status = 'active', merged_into_patient_id = null where id = v_source;

  foreach t in array array[
    'patient_identifiers','documents','hospital_document_references','extraction_runs','document_pages',
    'document_artifacts','clinical_events','event_relationships','conflicts','evidence','ai_explanations']
  loop
    v_ids := array(select jsonb_array_elements_text(coalesce(c.merge_snapshot -> t, '[]'::jsonb))::uuid);
    execute format('update clinical.%I set patient_id = $1 where id = any($2) and patient_id = $3', t)
      using v_source, v_ids, v_target;
    get diagnostics v_n = row_count;
    if v_n <> cardinality(v_ids) then
      raise exception 'unmerge %: expected % rows on the target, found %; aborting', t, cardinality(v_ids), v_n
        using errcode = '23000';
    end if;
    v_counts := v_counts || jsonb_build_object(t, v_n);
  end loop;

  v_ids := array(select jsonb_array_elements_text(coalesce(c.merge_snapshot -> 'conflicts', '[]'::jsonb))::uuid);
  update clinical.conflict_events set patient_id = v_source where conflict_id = any(v_ids) and patient_id = v_target;
  get diagnostics v_n = row_count;
  v_counts := v_counts || jsonb_build_object('conflict_events', v_n);

  v_ids := array(select jsonb_array_elements_text(coalesce(c.merge_snapshot -> 'ai_explanations', '[]'::jsonb))::uuid);
  update clinical.ai_explanation_events set patient_id = v_source where explanation_id = any(v_ids) and patient_id = v_target;
  get diagnostics v_n = row_count;
  v_counts := v_counts || jsonb_build_object('ai_explanation_events', v_n);

  v_ids := array(select jsonb_array_elements_text(coalesce(c.merge_snapshot -> 'copied_grant_ids', '[]'::jsonb))::uuid);
  update clinical.patient_access_grants
     set revoked_at = now(), revoked_by = clinical.app_profile_id(),
         revocation_reason = 'unmerge: grant had been copied by the merge'
   where id = any(v_ids) and revoked_at is null;
  get diagnostics v_n = row_count;
  v_counts := v_counts || jsonb_build_object('revoked_copied_grants', v_n);

  update clinical.ai_explanations set status = 'stale'
   where patient_id in (v_source, v_target) and status = 'generated';

  update clinical.patient_match_candidates set status = 'unmerged' where id = p_candidate_id;

  perform clinical.write_audit('unmerge', 'patients', v_source, v_target,
            jsonb_build_object('candidate_id', p_candidate_id, 'restored', v_counts));
  return v_counts;
end
$$;

comment on function clinical.merge_patients(uuid)   is 'Two-person-approved merge (clinexus_identity only). Snapshots moved ids for exact unmerge. SECURITY INVOKER.';
comment on function clinical.unmerge_patients(uuid) is 'Two-person-approved exact unmerge from merge_snapshot. Fails closed (deferred FKs) if later rows depend on moved rows. SECURITY INVOKER.';
