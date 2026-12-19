-- =============================================================================
-- CLINEXUS M10: AI explanations, kept separate from clinical facts
-- Spec: docs/database/TABLE_SPECIFICATIONS.md module H (tables 23-24)
--
-- Generated text is never a source for clinical tables. Rows are immutable
-- except status (and patient_id during an approved merge), by trigger (M12).
-- Visible only to doctors (and break-glass admins). Never to patients
-- (decision O6) or records officers.
-- =============================================================================

create table clinical.ai_explanations (
  id                       uuid primary key default gen_random_uuid(),
  patient_id               uuid not null references clinical.patients (id) on delete restrict,
  explanation_type         text not null check (explanation_type in ('timeline_summary','event_summary','conflict_explanation','evidence_summary','question_answer')),
  provider                 text not null check (char_length(provider) between 1 and 100),
  model_name               text not null check (char_length(model_name) between 1 and 200),
  model_version            text not null check (char_length(model_version) between 1 and 100),
  prompt_template_version  text not null check (char_length(prompt_template_version) between 1 and 100),
  generation_params        jsonb check (generation_params is null or jsonb_typeof(generation_params) = 'object'),
  generated_text           text not null check (char_length(generated_text) >= 1),
  input_snapshot_sha256    text not null check (input_snapshot_sha256 ~ '^[0-9a-f]{64}$'),
  status                   text not null default 'generated' check (status in ('generated','stale','withdrawn')),
  requested_by             uuid references clinical.profiles (id) on delete restrict,
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now(),
  constraint ai_explanations_id_patient_uq unique (id, patient_id)
);
alter table clinical.ai_explanations enable row level security;
create index ai_explanations_patient_idx on clinical.ai_explanations (patient_id, created_at desc);
create index ai_explanations_current_idx on clinical.ai_explanations (patient_id) where status = 'generated';

create table clinical.ai_explanation_events (
  explanation_id  uuid not null,
  event_id        uuid not null,
  patient_id      uuid not null references clinical.patients (id) on delete restrict,
  created_at      timestamptz not null default now(),
  primary key (explanation_id, event_id),
  constraint aee_explanation_fk foreign key (explanation_id, patient_id) references clinical.ai_explanations (id, patient_id)
                                on delete restrict deferrable initially immediate,
  constraint aee_event_fk       foreign key (event_id, patient_id) references clinical.clinical_events (id, patient_id)
                                on delete restrict deferrable initially immediate
);
alter table clinical.ai_explanation_events enable row level security;
create index aee_event_idx   on clinical.ai_explanation_events (event_id);
create index aee_patient_idx on clinical.ai_explanation_events (patient_id);
