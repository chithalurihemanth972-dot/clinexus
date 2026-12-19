-- =============================================================================
-- CLINEXUS M16: timeline and review-queue views
-- Spec: ENTITY_RELATIONSHIP_DESIGN.md §9, TABLE_SPECIFICATIONS.md "Views"
--
-- security_invoker = true: the CALLER's grants and RLS apply to every base
-- table. A patient therefore sees only verified, active events, and evidence or
-- conflict counts of 0 (those tables are hidden from patients). A records officer
-- sees no events at all. No materialized views (they cannot carry RLS).
-- =============================================================================

create view clinical.v_patient_timeline
with (security_invoker = true)
as
select
  e.id                                   as event_id,
  e.patient_id,
  e.event_type,
  e.concept_system,
  e.concept_code,
  e.concept_display,
  e.original_text,
  e.event_date_start,
  e.event_date_end,
  e.event_datetime,
  e.event_date_precision,
  e.event_date_basis,
  e.date_original_text,
  -- The stated (local) date wins. event_datetime::date uses the session time zone
  -- (UTC on Supabase), so it is only the fallback. There is NO fallback to the
  -- document date.
  coalesce(e.event_date_start, e.event_datetime::date)           as timeline_date,
  case when e.event_date_precision = 'unknown' then 'undated' else 'dated' end as timeline_bucket,
  -- undated events are listed separately, sorted by the document date and labelled as such
  case when e.event_date_precision = 'unknown' then d.document_date end        as undated_sort_date,
  case when e.event_date_precision = 'unknown'
       then 'date not stated; shown at document date' end                     as undated_label,
  e.temporality,
  e.is_negated,
  e.certainty,
  e.subject,
  e.source_type,
  e.review_status,
  e.document_id,
  d.document_type,
  d.document_date,
  d.document_date_precision,
  d.hospital_id,
  1 + (select count(*) from clinical.clinical_events dup
        where dup.canonical_event_id = e.id and dup.patient_id = e.patient_id
          and dup.record_status = 'active')                                   as assertion_count,
  (select count(*) from clinical.evidence ev
    where ev.clinical_event_id = e.id and ev.patient_id = e.patient_id)        as evidence_count,
  (select count(*) from clinical.conflict_events ce
     join clinical.conflicts c on c.id = ce.conflict_id and c.patient_id = ce.patient_id
    where ce.event_id = e.id and ce.patient_id = e.patient_id
      and c.status in ('open','in_review'))                                    as open_conflict_count,
  e.created_at
from clinical.clinical_events e
left join clinical.documents d
       on d.id = e.document_id and d.patient_id = e.patient_id
where e.record_status = 'active'
  and e.canonical_event_id is null
  and (e.document_id is null or d.deleted_at is null);

comment on view clinical.v_patient_timeline is
  'Canonical active events per patient. security_invoker: caller RLS applies. Undated events are flagged, never given the document date.';

create view clinical.v_review_queue
with (security_invoker = true)
as
select 'event'::text as item_type, e.id as item_id, e.patient_id, e.created_at, e.event_type as detail
  from clinical.clinical_events e
 where e.review_status = 'unreviewed' and e.record_status = 'active'
union all
select 'evidence', ev.id, ev.patient_id, ev.created_at, ev.source_match_status
  from clinical.evidence ev
 where ev.source_match_status in ('unverified','not_found','stale_text_version')
union all
select 'conflict', c.id, c.patient_id, c.created_at, c.severity
  from clinical.conflicts c
 where c.status in ('open','in_review');

comment on view clinical.v_review_queue is
  'Unreviewed events, unverified evidence, open conflicts. security_invoker: caller RLS applies.';

revoke all on clinical.v_patient_timeline, clinical.v_review_queue from public, anon, authenticated, service_role;
grant select on clinical.v_patient_timeline, clinical.v_review_queue to clinexus_api;
