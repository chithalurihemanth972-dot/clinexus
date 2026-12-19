-- =============================================================================
-- CLINEXUS M09: evidence. Traces each claim to an exact page span.
-- Spec: docs/database/TABLE_SPECIFICATIONS.md module G (table 22)
--
-- "Verified" here means the quote corresponds to the source page text at
-- text_version. It never means the claim is clinically true.
-- Human match statuses can only be set by clinexus_api (doctor) with
-- verified_by = the caller (RLS, M15). The worker cannot set them.
-- =============================================================================

create table clinical.evidence (
  id                      uuid primary key default gen_random_uuid(),
  patient_id              uuid not null references clinical.patients (id) on delete restrict,
  document_id             uuid not null,
  page_number             integer check (page_number >= 1),
  locator_type            text not null default 'page_text' check (locator_type in ('page_text','document_metadata','dicom_header')),
  clinical_event_id       uuid,
  event_relationship_id   uuid,
  supports_field          text not null check (supports_field in (
                            'whole_claim','concept','event_date','negation','certainty','value','dose',
                            'frequency','laterality','relationship','other')),
  supporting_text         text not null check (char_length(supporting_text) between 1 and 4000),
  char_start              integer,
  char_end                integer,
  text_version            integer check (text_version >= 1),
  bounding_boxes          jsonb check (bounding_boxes is null or jsonb_typeof(bounding_boxes) = 'array'),
  extraction_method       text not null check (extraction_method in ('rule_based','nlp_model','llm_extraction','manual','structured_import')),
  extraction_run_id       uuid,
  extraction_confidence   numeric(4,3) check (extraction_confidence between 0 and 1),
  source_match_status     text not null default 'unverified' check (source_match_status in (
                            'unverified','exact_match','fuzzy_match','not_found','human_confirmed','human_rejected','stale_text_version')),
  source_match_score      numeric(4,3) check (source_match_score between 0 and 1),
  source_match_method     text check (source_match_method in ('exact_substring','normalized_fuzzy','human_review')),
  verified_by             uuid references clinical.profiles (id) on delete restrict,
  verified_at             timestamptz,
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now(),
  constraint evidence_document_fk     foreign key (document_id, patient_id) references clinical.documents (id, patient_id)
                                      on delete restrict deferrable initially immediate,
  constraint evidence_page_fk         foreign key (document_id, page_number) references clinical.document_pages (document_id, page_number)
                                      on delete restrict,
  constraint evidence_event_fk        foreign key (clinical_event_id, patient_id) references clinical.clinical_events (id, patient_id)
                                      on delete restrict deferrable initially immediate,
  constraint evidence_relationship_fk foreign key (event_relationship_id, patient_id) references clinical.event_relationships (id, patient_id)
                                      on delete restrict deferrable initially immediate,
  constraint evidence_run_fk          foreign key (extraction_run_id, patient_id) references clinical.extraction_runs (id, patient_id)
                                      on delete restrict deferrable initially immediate,
  constraint evidence_one_claim_ck    check (num_nonnulls(clinical_event_id, event_relationship_id) = 1),
  constraint evidence_page_text_ck    check (locator_type <> 'page_text' or (page_number is not null and text_version is not null)),
  constraint evidence_span_pair_ck    check ((char_start is null) = (char_end is null)),
  constraint evidence_span_ck         check (char_start is null or (char_start >= 0 and char_end > char_start)),
  constraint evidence_human_ck        check (source_match_status not in ('human_confirmed','human_rejected')
                                             or (verified_by is not null and verified_at is not null)),
  constraint evidence_run_req_ck      check (extraction_method = 'manual' or extraction_run_id is not null)
);
alter table clinical.evidence enable row level security;
create index evidence_event_idx        on clinical.evidence (clinical_event_id) where clinical_event_id is not null;
create index evidence_relationship_idx on clinical.evidence (event_relationship_id) where event_relationship_id is not null;
create index evidence_page_idx         on clinical.evidence (document_id, page_number);
create index evidence_patient_idx      on clinical.evidence (patient_id);
create index evidence_run_idx          on clinical.evidence (extraction_run_id) where extraction_run_id is not null;
create index evidence_unverified_idx   on clinical.evidence (patient_id) where source_match_status in ('unverified','not_found','stale_text_version');
