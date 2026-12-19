-- =============================================================================
-- CLINEXUS M04: hospitals, patients, profiles, staff affiliations,
--               patient access grants, patient identifiers
-- Spec: docs/database/TABLE_SPECIFICATIONS.md modules I, B, A (tables 1-4, 6, 7)
--
-- Not idempotent by design: it fails if the objects already exist, so a
-- differing definition can never be skipped silently. The CLI tracks
-- applied migrations.
-- RLS is enabled as each table is created. With RLS on and no policies,
-- non-owner roles see nothing until M15 (fail closed).
-- No grants here: all privileges are in M14.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- hospitals (not PHI)
-- ---------------------------------------------------------------------------
create table clinical.hospitals (
  id                   uuid primary key default gen_random_uuid(),
  name                 text not null check (char_length(name) between 1 and 300),
  short_code           text not null check (short_code ~ '^[A-Z0-9_]{2,20}$'),
  hospital_type        text check (hospital_type in ('hospital','clinic','diagnostic_lab','imaging_center','other')),
  registration_number  text check (char_length(registration_number) <= 100),
  city                 text check (char_length(city) <= 100),
  state                text check (char_length(state) <= 100),
  postal_code          text check (char_length(postal_code) <= 20),
  country_code         text not null default 'IN' check (country_code ~ '^[A-Z]{2}$'),
  mrn_label            text check (char_length(mrn_label) <= 50),
  is_active            boolean not null default true,
  created_by           uuid,                -- FK added after profiles exists
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now(),
  constraint hospitals_short_code_uq unique (short_code)
);
alter table clinical.hospitals enable row level security;
create index hospitals_name_idx on clinical.hospitals (name);

-- ---------------------------------------------------------------------------
-- patients: minimum demographics for identity resolution and display
-- ---------------------------------------------------------------------------
create table clinical.patients (
  id                       uuid primary key default gen_random_uuid(),
  status                   text not null default 'active' check (status in ('active','merged','inactive')),
  merged_into_patient_id   uuid references clinical.patients (id) on delete restrict,
  given_name               text check (char_length(given_name)  <= 200),
  middle_name              text check (char_length(middle_name) <= 200),
  family_name              text check (char_length(family_name) <= 200),
  -- concat_ws() is not IMMUTABLE, so the expression below is used instead
  full_name_search         text not null generated always as (
                             btrim(regexp_replace(lower(
                               coalesce(given_name, '') || ' ' ||
                               coalesce(middle_name, '') || ' ' ||
                               coalesce(family_name, '')), '\s+', ' ', 'g'))
                           ) stored,
  date_of_birth            date,
  date_of_birth_precision  text not null default 'unknown' check (date_of_birth_precision in ('day','month','year','unknown')),
  sex_at_birth             text not null default 'unknown' check (sex_at_birth in ('female','male','intersex','unknown')),
  phone_e164               text check (phone_e164 ~ '^\+[1-9][0-9]{7,14}$'),
  email                    text check (char_length(email) <= 320),
  city                     text check (char_length(city) <= 100),
  state                    text check (char_length(state) <= 100),
  postal_code              text check (char_length(postal_code) <= 20),
  country_code             text check (country_code ~ '^[A-Z]{2}$'),
  registration_source      text not null check (registration_source in ('records_officer','hospital_integration','patient_self','backfill')),
  created_by               uuid,            -- FK added after profiles exists
  created_at               timestamptz not null default now(),
  updated_at               timestamptz not null default now(),
  constraint patients_merged_ck        check ((status = 'merged') = (merged_into_patient_id is not null)),
  constraint patients_not_self_ck      check (merged_into_patient_id <> id),
  constraint patients_dob_precision_ck check (date_of_birth_precision = 'unknown' or date_of_birth is not null)
);
alter table clinical.patients enable row level security;
create index patients_status_idx      on clinical.patients (status);
create index patients_dob_idx         on clinical.patients (date_of_birth);
create index patients_name_idx        on clinical.patients (family_name, given_name);
create index patients_name_trgm_idx   on clinical.patients using gin (full_name_search extensions.gin_trgm_ops);
create index patients_merged_into_idx on clinical.patients (merged_into_patient_id) where merged_into_patient_id is not null;

-- ---------------------------------------------------------------------------
-- profiles: application identity, the ONLY source of authorization role
-- ---------------------------------------------------------------------------
create table clinical.profiles (
  id                                uuid primary key references auth.users (id) on delete restrict,
  role                              text not null check (role in ('admin','doctor','records_officer','patient')),
  display_name                      text not null check (char_length(display_name) between 1 and 200),
  patient_id                        uuid references clinical.patients (id) on delete restrict,
  professional_registration_number  text check (char_length(professional_registration_number) <= 100),
  is_active                         boolean not null default true,
  mfa_required                      boolean not null default true,
  deactivated_at                    timestamptz,
  deactivated_by                    uuid references clinical.profiles (id) on delete restrict,
  created_by                        uuid references clinical.profiles (id) on delete restrict,
  created_at                        timestamptz not null default now(),
  updated_at                        timestamptz not null default now(),
  constraint profiles_patient_uq        unique (patient_id),
  constraint profiles_patient_role_ck   check ((role = 'patient') = (patient_id is not null)),
  constraint profiles_deactivation_ck   check (is_active or deactivated_at is not null)
);
alter table clinical.profiles enable row level security;
create index profiles_active_role_idx on clinical.profiles (role) where is_active;

-- Deferred actor FKs (cycle: profiles -> patients -> profiles)
alter table clinical.patients  add constraint patients_created_by_fk  foreign key (created_by) references clinical.profiles (id) on delete restrict;
alter table clinical.hospitals add constraint hospitals_created_by_fk foreign key (created_by) references clinical.profiles (id) on delete restrict;

-- ---------------------------------------------------------------------------
-- staff_hospital_affiliations: scopes records-officer filing; NOT a patient grant
-- ---------------------------------------------------------------------------
create table clinical.staff_hospital_affiliations (
  profile_id      uuid not null references clinical.profiles (id) on delete restrict,
  hospital_id     uuid not null references clinical.hospitals (id) on delete restrict,
  position_title  text check (char_length(position_title) <= 200),
  valid_from      date not null default current_date,
  valid_to        date,
  created_by      uuid references clinical.profiles (id) on delete restrict,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  primary key (profile_id, hospital_id),
  constraint staff_affiliations_validity_ck check (valid_to is null or valid_to >= valid_from)
);
alter table clinical.staff_hospital_affiliations enable row level security;
create index staff_affiliations_hospital_idx on clinical.staff_hospital_affiliations (hospital_id);

-- ---------------------------------------------------------------------------
-- patient_access_grants: single source of truth for patient-level access
-- ---------------------------------------------------------------------------
create table clinical.patient_access_grants (
  id                 uuid primary key default gen_random_uuid(),
  profile_id         uuid not null references clinical.profiles (id) on delete restrict,
  patient_id         uuid not null references clinical.patients (id) on delete restrict,
  grant_reason       text not null check (grant_reason in ('care_relationship','referral','records_management','break_glass','patient_consent')),
  access_level       text not null default 'read' check (access_level in ('read','read_write')),
  justification      text check (char_length(justification) <= 2000),
  starts_at          timestamptz not null default now(),
  expires_at         timestamptz,
  granted_by         uuid not null references clinical.profiles (id) on delete restrict,
  revoked_at         timestamptz,
  revoked_by         uuid references clinical.profiles (id) on delete restrict,
  revocation_reason  text check (char_length(revocation_reason) <= 1000),
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  constraint grants_break_glass_ck     check (grant_reason <> 'break_glass' or (justification is not null and expires_at is not null)),
  -- timestamptz - timestamptz is IMMUTABLE (unlike timestamptz + interval)
  constraint grants_break_glass_24h_ck check (grant_reason <> 'break_glass' or expires_at - starts_at <= interval '24 hours'),
  constraint grants_expiry_ck          check (expires_at is null or expires_at > starts_at),
  constraint grants_revocation_ck      check ((revoked_at is null) = (revoked_by is null))
);
alter table clinical.patient_access_grants enable row level security;
-- leads with (profile_id, patient_id): also serves the RLS helper lookup
create unique index grants_active_uq      on clinical.patient_access_grants (profile_id, patient_id, grant_reason) where revoked_at is null;
create index grants_patient_idx           on clinical.patient_access_grants (patient_id);

-- ---------------------------------------------------------------------------
-- patient_identifiers: MRNs and health IDs. Aadhaar is NEVER stored.
-- source_document_id FK is added in M06, after documents exists.
-- ---------------------------------------------------------------------------
create table clinical.patient_identifiers (
  id                  uuid primary key default gen_random_uuid(),
  patient_id          uuid not null references clinical.patients (id) on delete restrict,
  hospital_id         uuid references clinical.hospitals (id) on delete restrict,
  identifier_type     text not null check (identifier_type in ('mrn','abha_number','abha_address','insurance_id','other')),
  identifier_value    text not null check (char_length(identifier_value) between 1 and 128),
  status              text not null default 'active' check (status in ('active','retired','entered_in_error')),
  is_verified         boolean not null default false,
  source_document_id  uuid,
  created_by          uuid references clinical.profiles (id) on delete restrict,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  constraint identifiers_value_uq       unique nulls not distinct (hospital_id, identifier_type, identifier_value),
  constraint identifiers_mrn_hospital_ck check (identifier_type <> 'mrn' or hospital_id is not null)
);
alter table clinical.patient_identifiers enable row level security;
create index identifiers_patient_idx on clinical.patient_identifiers (patient_id);
