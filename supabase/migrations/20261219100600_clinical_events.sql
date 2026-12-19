-- =============================================================================
-- CLINEXUS M07: clinical_events (supertype) + 5 subtype tables
-- Spec: docs/database/TABLE_SPECIFICATIONS.md module D (tables 13-18)
--
-- The CHECKs implement "no silent date inference": an undated assertion stays
-- 'unknown', and a relative date must keep its original phrase.
-- The subtype guard is FK (event_id, event_type) -> clinical_events (id, event_type),
-- so a medications row can only hang off a medication event.
-- =============================================================================

create table clinical.clinical_events (
  id                         uuid primary key default gen_random_uuid(),
  patient_id                 uuid not null references clinical.patients (id) on delete restrict,
  event_type                 text not null check (event_type in (
                               'condition','medication','allergy','investigation','imaging_study',
                               'procedure','encounter','symptom','vital_sign','other')),
  source_type                text not null check (source_type in ('document_extraction','manual_entry','structured_import')),
  document_id                uuid,
  extraction_run_id          uuid,
  section_name               text check (char_length(section_name) <= 100),
  original_text              text not null check (char_length(original_text) between 1 and 4000),
  concept_system             text check (concept_system in ('snomed_ct','loinc','icd10','icd11','rxnorm','atc','dicom','local')),
  concept_code               text check (char_length(concept_code) <= 64),
  concept_display            text check (char_length(concept_display) <= 500),
  normalization_method       text check (normalization_method in ('exact_lookup','fuzzy_lookup','model','manual')),
  normalization_confidence   numeric(4,3) check (normalization_confidence between 0 and 1),
  event_date_start           date,
  event_date_end             date,
  event_datetime             timestamptz,
  event_date_precision       text not null default 'unknown' check (event_date_precision in ('datetime','day','month','year','range','unknown')),
  event_date_basis           text not null default 'unknown' check (event_date_basis in ('stated','relative_to_document_date','relative_to_other_event','manual','unknown')),
  date_original_text         text check (char_length(date_original_text) <= 500),
  temporality                text not null default 'unknown' check (temporality in ('current','historical','unknown')),
  is_negated                 boolean not null default false,
  certainty                  text not null default 'unknown' check (certainty in ('confirmed','probable','possible','unknown')),
  subject                    text not null default 'patient' check (subject in ('patient','family_member','other')),
  extraction_confidence      numeric(4,3) check (extraction_confidence between 0 and 1),
  review_status              text not null default 'unreviewed' check (review_status in ('unreviewed','verified','rejected','corrected')),
  reviewed_by                uuid references clinical.profiles (id) on delete restrict,
  reviewed_at                timestamptz,
  record_status              text not null default 'active' check (record_status in ('active','superseded','entered_in_error')),
  superseded_by_event_id     uuid,
  canonical_event_id         uuid,
  created_by                 uuid references clinical.profiles (id) on delete restrict,
  created_at                 timestamptz not null default now(),
  updated_at                 timestamptz not null default now(),
  constraint clinical_events_id_patient_uq unique (id, patient_id),
  constraint clinical_events_id_type_uq    unique (id, event_type),
  constraint clinical_events_document_fk   foreign key (document_id, patient_id) references clinical.documents (id, patient_id)
                                           on delete restrict deferrable initially immediate,
  constraint clinical_events_run_fk        foreign key (extraction_run_id, patient_id) references clinical.extraction_runs (id, patient_id)
                                           on delete restrict deferrable initially immediate,
  -- provenance
  constraint ce_extraction_prov_ck   check (source_type <> 'document_extraction'
                                            or (document_id is not null and extraction_run_id is not null and extraction_confidence is not null)),
  constraint ce_manual_author_ck     check (source_type <> 'manual_entry' or created_by is not null),
  -- no silent date inference
  constraint ce_unknown_pair_ck      check ((event_date_precision = 'unknown') = (event_date_basis = 'unknown')),
  constraint ce_unknown_nodate_ck    check (event_date_precision <> 'unknown' or (event_date_start is null and event_date_end is null and event_datetime is null)),
  constraint ce_datetime_ck          check (event_date_precision <> 'datetime' or event_datetime is not null),
  constraint ce_start_req_ck         check (event_date_precision not in ('day','month','year','range') or event_date_start is not null),
  constraint ce_day_ck               check (event_date_precision <> 'day' or event_date_end is null or event_date_end = event_date_start),
  constraint ce_range_order_ck       check (event_date_end is null or event_date_end >= event_date_start),
  constraint ce_relative_text_ck     check (event_date_basis in ('stated','unknown') or date_original_text is not null or source_type = 'manual_entry'),
  -- lifecycle
  constraint ce_superseded_ck        check (record_status <> 'superseded' or superseded_by_event_id is not null),
  constraint ce_canonical_self_ck    check (canonical_event_id is null or canonical_event_id <> id),
  constraint ce_superseded_self_ck   check (superseded_by_event_id is null or superseded_by_event_id <> id),
  constraint ce_review_ck            check (review_status = 'unreviewed' or (reviewed_by is not null and reviewed_at is not null))
);

-- self-referencing composite FKs (same patient), added after the unique key exists
alter table clinical.clinical_events
  add constraint clinical_events_canonical_fk  foreign key (canonical_event_id, patient_id)
      references clinical.clinical_events (id, patient_id) on delete restrict deferrable initially immediate,
  add constraint clinical_events_superseded_fk foreign key (superseded_by_event_id, patient_id)
      references clinical.clinical_events (id, patient_id) on delete restrict deferrable initially immediate;

alter table clinical.clinical_events enable row level security;

create index ce_timeline_idx     on clinical.clinical_events (patient_id, event_date_start) where record_status = 'active' and canonical_event_id is null;
create index ce_type_history_idx on clinical.clinical_events (patient_id, event_type, event_date_start);
create index ce_document_idx     on clinical.clinical_events (document_id) where document_id is not null;
create index ce_run_idx          on clinical.clinical_events (extraction_run_id) where extraction_run_id is not null;
create index ce_concept_idx      on clinical.clinical_events (concept_system, concept_code);
create index ce_canonical_idx    on clinical.clinical_events (canonical_event_id) where canonical_event_id is not null;
create index ce_superseded_idx   on clinical.clinical_events (superseded_by_event_id) where superseded_by_event_id is not null;
create index ce_review_queue_idx on clinical.clinical_events (patient_id) where review_status = 'unreviewed';

-- ---------------------------------------------------------------------------
-- Subtypes: 1:1 with clinical_events. No patient_id; access goes through the parent.
-- ---------------------------------------------------------------------------
create table clinical.conditions (
  event_id         uuid primary key,
  event_type       text not null default 'condition' check (event_type = 'condition'),
  clinical_status  text not null default 'unknown' check (clinical_status in ('active','recurrence','relapse','inactive','remission','resolved','unknown')),
  severity         text check (severity in ('mild','moderate','severe','unknown')),
  body_site_text   text check (char_length(body_site_text) <= 500),
  body_site_code   text check (char_length(body_site_code) <= 64),
  laterality       text check (laterality in ('left','right','bilateral','not_applicable','unknown')),
  stage_text       text check (char_length(stage_text) <= 200),
  is_finding       boolean not null default false,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  constraint conditions_event_fk foreign key (event_id, event_type) references clinical.clinical_events (id, event_type) on delete restrict
);
alter table clinical.conditions enable row level security;

create table clinical.medications (
  event_id           uuid primary key,
  event_type         text not null default 'medication' check (event_type = 'medication'),
  medication_action  text not null check (medication_action in ('prescribed','administered','dispensed','continued','discontinued','changed','reported_taking')),
  drug_text          text not null check (char_length(drug_text) between 1 and 500),
  strength_value     numeric check (strength_value > 0),
  strength_unit      text check (char_length(strength_unit) <= 50),
  dose_value         numeric check (dose_value > 0),
  dose_unit          text check (char_length(dose_unit) <= 50),
  dose_text          text check (char_length(dose_text) <= 200),
  route              text check (route in ('oral','iv','im','sc','topical','inhaled','sublingual','rectal','other','unknown')),
  frequency_text     text check (char_length(frequency_text) <= 100),
  frequency_code     text check (char_length(frequency_code) <= 20),
  duration_text      text check (char_length(duration_text) <= 100),
  duration_days      integer check (duration_days > 0),
  is_prn             boolean,
  indication_text    text check (char_length(indication_text) <= 500),
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  constraint medications_event_fk foreign key (event_id, event_type) references clinical.clinical_events (id, event_type) on delete restrict,
  constraint medications_dose_unit_ck check (dose_value is null or dose_unit is not null)
);
alter table clinical.medications enable row level security;

create table clinical.allergies (
  event_id        uuid primary key,
  event_type      text not null default 'allergy' check (event_type = 'allergy'),
  substance_text  text not null check (char_length(substance_text) between 1 and 500),
  allergy_type    text not null default 'unknown' check (allergy_type in ('allergy','intolerance','unknown')),
  category        text check (category in ('medication','food','environment','biologic','other')),
  reaction_text   text check (char_length(reaction_text) <= 500),
  reaction_code   text check (char_length(reaction_code) <= 64),
  severity        text check (severity in ('mild','moderate','severe','unknown')),
  criticality     text check (criticality in ('low','high','unable_to_assess')),
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  constraint allergies_event_fk foreign key (event_id, event_type) references clinical.clinical_events (id, event_type) on delete restrict
);
alter table clinical.allergies enable row level security;

create table clinical.investigations (
  event_id               uuid primary key,
  event_type             text not null default 'investigation' check (event_type = 'investigation'),
  test_name_text         text not null check (char_length(test_name_text) between 1 and 300),
  panel_name             text check (char_length(panel_name) <= 200),
  specimen_type          text check (char_length(specimen_type) <= 100),
  value_type             text not null check (value_type in ('numeric','text','coded','range','ratio')),
  value_numeric          numeric,
  value_comparator       text check (value_comparator in ('<','<=','=','>=','>')),
  value_text             text check (char_length(value_text) <= 500),
  unit_text              text check (char_length(unit_text) <= 50),
  unit_ucum              text check (char_length(unit_ucum) <= 50),
  reference_low          numeric,
  reference_high         numeric,
  reference_text         text check (char_length(reference_text) <= 200),
  interpretation         text check (interpretation in ('normal','low','high','critical_low','critical_high','abnormal','unknown')),
  interpretation_source  text check (interpretation_source in ('report_flag','computed_from_reference_range')),
  result_status          text check (result_status in ('preliminary','final','amended','unknown')),
  created_at             timestamptz not null default now(),
  updated_at             timestamptz not null default now(),
  constraint investigations_event_fk foreign key (event_id, event_type) references clinical.clinical_events (id, event_type) on delete restrict,
  constraint investigations_numeric_ck   check (value_type <> 'numeric' or value_numeric is not null),
  constraint investigations_ref_range_ck check (reference_high is null or reference_low is null or reference_high >= reference_low),
  -- a computed interpretation is always labelled as computed
  constraint investigations_interp_ck    check ((interpretation is null) = (interpretation_source is null))
);
alter table clinical.investigations enable row level security;

create table clinical.imaging_studies (
  event_id               uuid primary key,
  event_type             text not null default 'imaging_study' check (event_type = 'imaging_study'),
  modality               text not null check (modality in ('MR','CT','CR','DX','US','PT','NM','MG','XA','OT')),
  body_part_text         text check (char_length(body_part_text) <= 200),
  body_part_code         text check (char_length(body_part_code) <= 64),
  laterality             text check (laterality in ('left','right','bilateral','not_applicable','unknown')),
  contrast               text check (contrast in ('with','without','with_and_without','unknown')),
  study_description      text check (char_length(study_description) <= 500),
  study_instance_uid     text check (char_length(study_instance_uid) <= 64 and study_instance_uid ~ '^[0-9]+(\.[0-9]+)*$'),
  accession_number       text check (char_length(accession_number) <= 64),
  technique_text         text check (char_length(technique_text) <= 4000),
  findings_text          text check (char_length(findings_text) <= 20000),
  impression_text        text check (char_length(impression_text) <= 8000),
  report_status          text check (report_status in ('preliminary','final','amended','addendum','unknown')),
  reporting_radiologist  text check (char_length(reporting_radiologist) <= 200),
  dicom_document_id      uuid references clinical.documents (id) on delete restrict,  -- same-patient + type checked by trigger (M12)
  created_at             timestamptz not null default now(),
  updated_at             timestamptz not null default now(),
  constraint imaging_studies_event_fk foreign key (event_id, event_type) references clinical.clinical_events (id, event_type) on delete restrict
);
alter table clinical.imaging_studies enable row level security;
create index imaging_studies_uid_idx       on clinical.imaging_studies (study_instance_uid) where study_instance_uid is not null;
create index imaging_studies_accession_idx on clinical.imaging_studies (accession_number) where accession_number is not null;
create index imaging_studies_dicom_idx     on clinical.imaging_studies (dicom_document_id) where dicom_document_id is not null;
