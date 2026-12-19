-- =============================================================================
-- CLINEXUS M08: conflicts, conflict_events, event_relationships
-- Spec: docs/database/TABLE_SPECIFICATIONS.md modules E, F (tables 19-21)
--
-- Conflicts are review cases. They are NEVER resolved automatically:
-- resolution needs a human reviewer and notes (CHECK), and the worker has no
-- UPDATE grant on status or resolution columns (M14).
-- =============================================================================

create table clinical.conflicts (
  id                      uuid primary key default gen_random_uuid(),
  patient_id              uuid not null references clinical.patients (id) on delete restrict,
  conflict_type           text not null check (conflict_type in (
                            'value_mismatch','temporal_inconsistency','negation_contradiction','medication_discrepancy',
                            'allergy_contradiction','laterality_mismatch','identity_mismatch','other')),
  severity                text not null check (severity in ('low','medium','high','critical')),
  description             text not null check (char_length(description) between 1 and 4000),
  detected_by             text not null check (detected_by in ('rule','model','manual')),
  detection_rule_id       text check (char_length(detection_rule_id) <= 100),
  detection_rule_version  text check (char_length(detection_rule_version) <= 50),
  detected_by_run_id      uuid,
  status                  text not null default 'open' check (status in ('open','in_review','resolved','dismissed')),
  assigned_to             uuid references clinical.profiles (id) on delete restrict,
  resolution_type         text check (resolution_type in ('confirmed_discrepancy','source_error_identified','not_a_conflict','superseded_by_newer_information','other')),
  resolution_notes        text check (char_length(resolution_notes) <= 4000),
  reviewed_by             uuid references clinical.profiles (id) on delete restrict,
  reviewed_at             timestamptz,
  created_by              uuid references clinical.profiles (id) on delete restrict,
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now(),
  constraint conflicts_id_patient_uq unique (id, patient_id),
  constraint conflicts_run_fk        foreign key (detected_by_run_id, patient_id) references clinical.extraction_runs (id, patient_id)
                                     on delete restrict deferrable initially immediate,
  constraint conflicts_resolution_ck check (status not in ('resolved','dismissed')
                                            or (reviewed_by is not null and reviewed_at is not null
                                                and resolution_type is not null and resolution_notes is not null)),
  constraint conflicts_detection_ck  check (detected_by = 'manual' or detected_by_run_id is not null),
  constraint conflicts_rule_ck       check (detected_by <> 'rule' or (detection_rule_id is not null and detection_rule_version is not null)),
  constraint conflicts_manual_ck     check (detected_by <> 'manual' or created_by is not null)
);
alter table clinical.conflicts enable row level security;
create index conflicts_patient_status_idx on clinical.conflicts (patient_id, status);
create index conflicts_queue_idx          on clinical.conflicts (status, severity) where status in ('open','in_review');
create index conflicts_assigned_idx       on clinical.conflicts (assigned_to) where status in ('open','in_review');
create index conflicts_run_idx            on clinical.conflicts (detected_by_run_id) where detected_by_run_id is not null;

create table clinical.conflict_events (
  conflict_id  uuid not null,
  event_id     uuid not null,
  patient_id   uuid not null references clinical.patients (id) on delete restrict,
  role         text not null check (role in ('primary','conflicting','context')),
  created_at   timestamptz not null default now(),
  primary key (conflict_id, event_id),
  constraint conflict_events_conflict_fk foreign key (conflict_id, patient_id) references clinical.conflicts (id, patient_id)
                                         on delete restrict deferrable initially immediate,
  constraint conflict_events_event_fk    foreign key (event_id, patient_id) references clinical.clinical_events (id, patient_id)
                                         on delete restrict deferrable initially immediate
);
alter table clinical.conflict_events enable row level security;
create index conflict_events_event_idx   on clinical.conflict_events (event_id);
create index conflict_events_patient_idx on clinical.conflict_events (patient_id);

create table clinical.event_relationships (
  id                  uuid primary key default gen_random_uuid(),
  patient_id          uuid not null references clinical.patients (id) on delete restrict,
  relationship_type   text not null check (relationship_type in (
                        'DIAGNOSED_WITH','PRESCRIBED','TESTED_FOR','RESULTED_IN','CHANGED_TO','CONTRADICTS','DOCUMENTED_IN')),
  source_event_id     uuid not null,
  target_event_id     uuid,
  target_document_id  uuid,
  origin              text not null check (origin in ('extracted','rule_inferred','manual')),
  extraction_run_id   uuid,
  rule_id             text check (char_length(rule_id) <= 100),
  rule_version        text check (char_length(rule_version) <= 50),
  confidence          numeric(4,3) check (confidence between 0 and 1),
  conflict_id         uuid,
  review_status       text not null default 'unreviewed' check (review_status in ('unreviewed','verified','rejected')),
  reviewed_by         uuid references clinical.profiles (id) on delete restrict,
  reviewed_at         timestamptz,
  record_status       text not null default 'active' check (record_status in ('active','retracted')),
  created_by          uuid references clinical.profiles (id) on delete restrict,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  constraint er_id_patient_uq   unique (id, patient_id),
  constraint er_source_fk       foreign key (source_event_id, patient_id) references clinical.clinical_events (id, patient_id)
                                on delete restrict deferrable initially immediate,
  constraint er_target_fk       foreign key (target_event_id, patient_id) references clinical.clinical_events (id, patient_id)
                                on delete restrict deferrable initially immediate,
  constraint er_target_doc_fk   foreign key (target_document_id, patient_id) references clinical.documents (id, patient_id)
                                on delete restrict deferrable initially immediate,
  constraint er_run_fk          foreign key (extraction_run_id, patient_id) references clinical.extraction_runs (id, patient_id)
                                on delete restrict deferrable initially immediate,
  constraint er_conflict_fk     foreign key (conflict_id, patient_id) references clinical.conflicts (id, patient_id)
                                on delete restrict deferrable initially immediate,
  constraint er_one_target_ck   check (num_nonnulls(target_event_id, target_document_id) = 1),
  constraint er_documented_ck   check ((relationship_type = 'DOCUMENTED_IN') = (target_document_id is not null)),
  constraint er_not_self_ck     check (target_event_id is null or target_event_id <> source_event_id),
  constraint er_contradicts_ck  check ((relationship_type = 'CONTRADICTS') = (conflict_id is not null)),
  constraint er_provenance_ck   check (origin = 'manual' or (extraction_run_id is not null and confidence is not null)),
  constraint er_rule_ck         check (origin <> 'rule_inferred' or (rule_id is not null and rule_version is not null)),
  constraint er_manual_ck       check (origin <> 'manual' or created_by is not null),
  constraint er_review_ck       check (review_status = 'unreviewed' or (reviewed_by is not null and reviewed_at is not null)),
  constraint er_edge_uq         unique nulls not distinct (relationship_type, source_event_id, target_event_id, target_document_id)
);
alter table clinical.event_relationships enable row level security;
create index er_source_idx       on clinical.event_relationships (source_event_id);
create index er_target_idx       on clinical.event_relationships (target_event_id) where target_event_id is not null;
create index er_target_doc_idx   on clinical.event_relationships (target_document_id) where target_document_id is not null;
create index er_patient_type_idx on clinical.event_relationships (patient_id, relationship_type);
create index er_conflict_idx     on clinical.event_relationships (conflict_id) where conflict_id is not null;
create index er_run_idx          on clinical.event_relationships (extraction_run_id) where extraction_run_id is not null;
