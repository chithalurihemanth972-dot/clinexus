-- =============================================================================
-- CLINEXUS M06: documents, extraction runs (OCR / text provenance), pages,
--               artifacts, hospital document references, match candidates
-- Spec: docs/database/TABLE_SPECIFICATIONS.md module C (tables 9-12, 5) and table 8
--
-- Text acquisition (decision: no in-house OCR):
--   * digital PDFs:   PyMuPDF text layer -> run_type 'text_layer_extraction', provider 'pymupdf'
--   * scanned pages:  pretrained Hugging Face OCR model (optional OpenCV preprocessing)
--                     -> run_type 'ocr', provider 'huggingface', model_repository +
--                        pinned model_revision (40-hex commit SHA) + inference_method
--   * There is NO OCR-model table. The configured model lives in worker config.
--     The model actually used is recorded per run here.
-- Composite (x_id, patient_id) FKs are DEFERRABLE INITIALLY IMMEDIATE so the
-- two-person-approved merge can re-point patient_id in one transaction.
-- =============================================================================

-- ---------------------------------------------------------------------------
-- documents: one immutable original file in Storage
-- ---------------------------------------------------------------------------
create table clinical.documents (
  id                            uuid primary key default gen_random_uuid(),
  patient_id                    uuid not null references clinical.patients (id) on delete restrict,
  ingest_patient_id             uuid not null references clinical.patients (id) on delete restrict,
  hospital_id                   uuid references clinical.hospitals (id) on delete restrict,
  document_type                 text not null check (document_type in (
                                  'mri_report','ct_report','xray_report','ultrasound_report','other_imaging_report',
                                  'blood_test_report','lab_report','prescription','discharge_summary',
                                  'medical_history','clinical_note','dicom','nifti','other')),
  title                         text check (char_length(title) <= 500),
  storage_bucket                text not null default 'clinical-documents' check (storage_bucket = 'clinical-documents'),
  storage_path                  text not null check (char_length(storage_path) <= 1024),
  original_filename             text not null check (char_length(original_filename) between 1 and 255),
  mime_type                     text not null check (mime_type in (
                                  'application/pdf','image/png','image/jpeg','image/tiff','application/dicom',
                                  'application/octet-stream',   -- .nii only (see nifti checks)
                                  'application/gzip')),         -- .nii.gz only
  file_size_bytes               bigint check (file_size_bytes > 0),
  sha256                        text check (sha256 ~ '^[0-9a-f]{64}$'),
  page_count                    integer check (page_count >= 0),
  language                      text check (language ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'),
  document_date                 date,
  document_date_precision       text not null default 'unknown' check (document_date_precision in ('day','month','year','unknown')),
  document_date_source          text not null default 'unknown' check (document_date_source in ('stated_in_document','uploader_entered','dicom_header','unknown')),
  upload_channel                text not null check (upload_channel in ('records_officer','clinician','patient','hospital_integration','backfill')),
  uploaded_by                   uuid references clinical.profiles (id) on delete restrict,
  uploaded_at                   timestamptz not null default now(),
  processing_status             text not null default 'pending_upload' check (processing_status in ('pending_upload','queued','processing','processed','failed','quarantined')),
  -- document-level text acquisition status (PyMuPDF text layer and/or OCR)
  ocr_status                    text not null default 'pending' check (ocr_status in ('pending','running','completed','partial','failed','not_required')),
  extraction_status             text not null default 'pending' check (extraction_status in ('pending','running','completed','failed','needs_review','not_applicable')),
  identity_verification_status  text not null default 'unverified' check (identity_verification_status in ('unverified','matched','mismatch_flagged','confirmed_by_staff')),
  identity_match_score          numeric(4,3) check (identity_match_score between 0 and 1),
  last_error                    text check (char_length(last_error) <= 1000),
  metadata                      jsonb check (metadata is null or jsonb_typeof(metadata) = 'object'),
  legal_hold                    boolean not null default false,
  retention_until               date,                       -- policy deferred (decision O7)
  deleted_at                    timestamptz,
  deleted_by                    uuid references clinical.profiles (id) on delete restrict,
  deletion_reason               text check (char_length(deletion_reason) <= 1000),
  created_at                    timestamptz not null default now(),
  updated_at                    timestamptz not null default now(),
  constraint documents_id_patient_uq      unique (id, patient_id),
  constraint documents_storage_path_uq    unique (storage_path),
  constraint documents_storage_path_ck    check (storage_path like (ingest_patient_id::text || '/' || id::text || '/original/%')),
  constraint documents_no_dotdot_ck       check (position('..' in storage_path) = 0),
  constraint documents_hash_ck            check (processing_status = 'pending_upload' or (sha256 is not null and file_size_bytes is not null)),
  constraint documents_date_ck            check (document_date_precision = 'unknown' or document_date is not null),
  constraint documents_legal_hold_ck      check (deleted_at is null or not legal_hold),
  constraint documents_deleted_by_ck      check ((deleted_at is null) = (deleted_by is null)),
  -- NIfTI (decision O5). The generic MIME types are accepted only for NIfTI with the
  -- matching extension. The worker MUST validate the file signature (NIfTI-1/2 header,
  -- gzip magic 1f 8b) before processing_status leaves 'queued'.
  constraint documents_nifti_mime_ck      check ((mime_type in ('application/octet-stream','application/gzip')) = (document_type = 'nifti')),
  constraint documents_nifti_gz_ext_ck    check (mime_type <> 'application/gzip'         or storage_path like '%.nii.gz'),
  constraint documents_nifti_ext_ck       check (mime_type <> 'application/octet-stream' or storage_path like '%.nii')
);
alter table clinical.documents enable row level security;
create index documents_patient_date_idx    on clinical.documents (patient_id, document_date desc);
create index documents_ingest_patient_idx  on clinical.documents (ingest_patient_id);
create index documents_hospital_idx        on clinical.documents (hospital_id);
create index documents_processing_idx      on clinical.documents (processing_status) where processing_status in ('pending_upload','queued','processing','failed');
create index documents_uploaded_at_idx     on clinical.documents (uploaded_at);
create index documents_identity_flag_idx   on clinical.documents (patient_id) where identity_verification_status = 'mismatch_flagged';
create unique index documents_patient_sha_uq on clinical.documents (patient_id, sha256) where deleted_at is null and sha256 is not null;

-- identifiers observed in a document (deferred from M04)
alter table clinical.patient_identifiers
  add constraint identifiers_source_document_fk
  foreign key (source_document_id, patient_id) references clinical.documents (id, patient_id)
  on delete restrict deferrable initially immediate;
create index identifiers_source_document_idx on clinical.patient_identifiers (source_document_id) where source_document_id is not null;

-- ---------------------------------------------------------------------------
-- extraction_runs: provenance of every machine step (incl. which OCR model ran)
-- ---------------------------------------------------------------------------
create table clinical.extraction_runs (
  id                       uuid primary key default gen_random_uuid(),
  patient_id               uuid not null references clinical.patients (id) on delete restrict,
  document_id              uuid,
  run_type                 text not null check (run_type in (
                             'text_layer_extraction','ocr','entity_extraction','normalization','temporal_resolution',
                             'relationship_extraction','deduplication','conflict_detection','identity_matching')),
  pipeline_version         text not null check (pipeline_version ~ '^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.+-]+)?$'),
  provider                 text check (provider in ('pymupdf','huggingface','internal','google','anthropic','openai','other')),
  model_repository         text check (char_length(model_repository) <= 200),
  model_revision           text check (char_length(model_revision) <= 100),
  model_name               text check (char_length(model_name) <= 200),
  model_version            text check (char_length(model_version) <= 100),
  inference_method         text check (inference_method in ('local','hf_inference_endpoint','hf_inference_providers','other_hosted','not_applicable')),
  prompt_template_version  text check (char_length(prompt_template_version) <= 100),
  parameters               jsonb check (parameters is null or jsonb_typeof(parameters) = 'object'),
  status                   text not null default 'queued' check (status in ('queued','running','succeeded','failed','cancelled')),
  started_at               timestamptz,
  finished_at              timestamptz,
  error_message            text check (char_length(error_message) <= 1000),
  triggered_by             uuid references clinical.profiles (id) on delete restrict,
  created_at               timestamptz not null default now(),
  constraint extraction_runs_id_patient_uq unique (id, patient_id),
  constraint extraction_runs_document_fk   foreign key (document_id, patient_id) references clinical.documents (id, patient_id)
                                           on delete restrict deferrable initially immediate,
  constraint extraction_runs_times_ck      check (finished_at is null or started_at is null or finished_at >= started_at),
  constraint extraction_runs_finished_ck   check (status <> 'succeeded' or finished_at is not null),
  constraint extraction_runs_doc_req_ck    check (run_type not in ('text_layer_extraction','ocr','entity_extraction') or document_id is not null),
  constraint extraction_runs_text_layer_ck check (run_type <> 'text_layer_extraction' or provider = 'pymupdf'),
  constraint extraction_runs_ocr_ck        check (run_type <> 'ocr' or (provider is not null and inference_method is not null and inference_method <> 'not_applicable')),
  -- Hugging Face models must be pinned: repo id 'owner/name' + full 40-hex commit SHA (no 'main')
  constraint extraction_runs_hf_pin_ck     check (provider <> 'huggingface' or (
                                             model_repository ~ '^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$'
                                             and model_revision ~ '^[0-9a-f]{40}$'))
);
alter table clinical.extraction_runs enable row level security;
create index extraction_runs_document_idx on clinical.extraction_runs (document_id, run_type, created_at desc);
create index extraction_runs_patient_idx  on clinical.extraction_runs (patient_id);
create index extraction_runs_active_idx   on clinical.extraction_runs (status) where status in ('queued','running');
create index extraction_runs_hf_model_idx on clinical.extraction_runs (provider, model_repository, model_revision) where provider = 'huggingface';

-- ---------------------------------------------------------------------------
-- document_pages: per-page extracted text (the evidence anchor)
-- ---------------------------------------------------------------------------
create table clinical.document_pages (
  id                     uuid primary key default gen_random_uuid(),
  document_id            uuid not null,
  patient_id             uuid not null references clinical.patients (id) on delete restrict,
  page_number            integer not null check (page_number >= 1),
  page_text              text,
  text_source            text not null default 'pending' check (text_source in ('pending','pdf_text_layer','ocr','hybrid','none')),
  text_status            text not null default 'pending' check (text_status in ('pending','completed','failed','skipped')),
  text_version           integer not null default 1 check (text_version >= 1),
  text_run_id            uuid,
  ocr_confidence         numeric(4,3) check (ocr_confidence between 0 and 1),
  ocr_confidence_method  text check (ocr_confidence_method in ('model_token_probability','engine_reported','heuristic')),
  page_image_path        text check (char_length(page_image_path) <= 1024),
  width_px               integer check (width_px > 0),
  height_px              integer check (height_px > 0),
  rotation_degrees       integer check (rotation_degrees in (0, 90, 180, 270)),
  text_tsv               tsvector generated always as (to_tsvector('english'::regconfig, coalesce(page_text, ''))) stored,
  created_at             timestamptz not null default now(),
  updated_at             timestamptz not null default now(),
  constraint document_pages_doc_page_uq    unique (document_id, page_number),
  constraint document_pages_document_fk    foreign key (document_id, patient_id) references clinical.documents (id, patient_id)
                                           on delete restrict deferrable initially immediate,
  constraint document_pages_run_fk         foreign key (text_run_id, patient_id) references clinical.extraction_runs (id, patient_id)
                                           on delete restrict deferrable initially immediate,
  constraint document_pages_completed_ck   check (text_status <> 'completed' or (text_source <> 'pending' and text_run_id is not null)),
  constraint document_pages_text_layer_ck  check (text_source <> 'pdf_text_layer' or ocr_confidence is null),
  constraint document_pages_conf_method_ck check ((ocr_confidence is null) = (ocr_confidence_method is null))
);
alter table clinical.document_pages enable row level security;
create index document_pages_patient_idx on clinical.document_pages (patient_id);
create index document_pages_run_idx     on clinical.document_pages (text_run_id);
create index document_pages_tsv_idx     on clinical.document_pages using gin (text_tsv);
create index document_pages_todo_idx    on clinical.document_pages (document_id) where text_status in ('pending','failed');

-- ---------------------------------------------------------------------------
-- document_artifacts: derived files (processed/, extracted/). Insert-only.
-- ---------------------------------------------------------------------------
create table clinical.document_artifacts (
  id                  uuid primary key default gen_random_uuid(),
  document_id         uuid not null,
  patient_id          uuid not null references clinical.patients (id) on delete restrict,
  artifact_type       text not null check (artifact_type in (
                        'normalized_pdf','page_image','preprocessed_image','ocr_raw_output','ocr_layout',
                        'extraction_json','dicom_metadata_json','thumbnail')),
  page_number         integer check (page_number >= 1),
  storage_path        text not null check (char_length(storage_path) <= 1024),
  mime_type           text not null check (char_length(mime_type) <= 100),
  sha256              text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  file_size_bytes     bigint not null check (file_size_bytes > 0),
  produced_by_run_id  uuid not null,
  created_at          timestamptz not null default now(),
  constraint document_artifacts_path_uq     unique (storage_path),
  constraint document_artifacts_path_ck     check (storage_path ~ ('/' || document_id::text || '/(processed|extracted)/')
                                                   and position('..' in storage_path) = 0),
  constraint document_artifacts_document_fk foreign key (document_id, patient_id) references clinical.documents (id, patient_id)
                                            on delete restrict deferrable initially immediate,
  constraint document_artifacts_run_fk      foreign key (produced_by_run_id, patient_id) references clinical.extraction_runs (id, patient_id)
                                            on delete restrict deferrable initially immediate
);
alter table clinical.document_artifacts enable row level security;
create index document_artifacts_document_idx on clinical.document_artifacts (document_id);
create index document_artifacts_patient_idx  on clinical.document_artifacts (patient_id);
create index document_artifacts_run_idx      on clinical.document_artifacts (produced_by_run_id);

-- ---------------------------------------------------------------------------
-- hospital_document_references: accession numbers, report ids, StudyInstanceUID, ...
-- ---------------------------------------------------------------------------
create table clinical.hospital_document_references (
  id                 uuid primary key default gen_random_uuid(),
  document_id        uuid not null,
  patient_id         uuid not null references clinical.patients (id) on delete restrict,
  hospital_id        uuid not null references clinical.hospitals (id) on delete restrict,
  reference_type     text not null check (reference_type in ('accession_number','report_id','encounter_id','order_id','study_instance_uid','other')),
  reference_value    text not null check (char_length(reference_value) between 1 and 128),
  source             text not null check (source in ('extracted','uploader_entered','dicom_header')),
  extraction_run_id  uuid,
  created_by         uuid references clinical.profiles (id) on delete restrict,
  created_at         timestamptz not null default now(),
  constraint hdr_doc_ref_uq      unique (document_id, reference_type, reference_value),
  constraint hdr_document_fk     foreign key (document_id, patient_id) references clinical.documents (id, patient_id)
                                 on delete restrict deferrable initially immediate,
  constraint hdr_run_fk          foreign key (extraction_run_id, patient_id) references clinical.extraction_runs (id, patient_id)
                                 on delete restrict deferrable initially immediate,
  constraint hdr_extracted_ck    check (source <> 'extracted' or extraction_run_id is not null)
);
alter table clinical.hospital_document_references enable row level security;
create index hdr_lookup_idx  on clinical.hospital_document_references (hospital_id, reference_type, reference_value);
create index hdr_patient_idx on clinical.hospital_document_references (patient_id);
create index hdr_run_idx     on clinical.hospital_document_references (extraction_run_id) where extraction_run_id is not null;

-- ---------------------------------------------------------------------------
-- patient_match_candidates: duplicate detection + TWO-PERSON merge workflow (O3)
-- State machine and actor rules are enforced by trigger in M12.
-- ---------------------------------------------------------------------------
create table clinical.patient_match_candidates (
  id                        uuid primary key default gen_random_uuid(),
  patient_a_id              uuid not null references clinical.patients (id) on delete restrict,
  patient_b_id              uuid not null references clinical.patients (id) on delete restrict,
  match_score               numeric(5,4) not null check (match_score between 0 and 1),
  match_method              text not null check (match_method in ('deterministic_identifier','probabilistic_demographic','document_identity_mismatch','manual_report')),
  matched_fields            jsonb check (matched_fields is null or jsonb_typeof(matched_fields) = 'object'),  -- agreement flags only, never raw values
  detected_by_run_id        uuid references clinical.extraction_runs (id) on delete restrict,
  status                    text not null default 'pending_review' check (status in (
                              'pending_review','confirmed_duplicate','rejected_not_duplicate','merge_approved',
                              'merged','unmerge_requested','unmerge_approved','unmerged')),
  review_notes              text check (char_length(review_notes) <= 2000),
  reviewed_by               uuid references clinical.profiles (id) on delete restrict,   -- person 1
  reviewed_at               timestamptz,
  merge_target_patient_id   uuid references clinical.patients (id) on delete restrict,
  approved_by               uuid references clinical.profiles (id) on delete restrict,   -- person 2
  approved_at               timestamptz,
  merged_by                 uuid references clinical.profiles (id) on delete restrict,
  merged_at                 timestamptz,
  merge_snapshot            jsonb check (merge_snapshot is null or jsonb_typeof(merge_snapshot) = 'object'),  -- ids moved, for exact unmerge
  unmerge_requested_by      uuid references clinical.profiles (id) on delete restrict,
  unmerge_approved_by       uuid references clinical.profiles (id) on delete restrict,
  unmerged_by               uuid references clinical.profiles (id) on delete restrict,
  unmerged_at               timestamptz,
  created_at                timestamptz not null default now(),
  updated_at                timestamptz not null default now(),
  constraint pmc_order_ck          check (patient_a_id < patient_b_id),
  constraint pmc_pair_uq           unique (patient_a_id, patient_b_id),
  constraint pmc_target_ck         check (merge_target_patient_id is null or merge_target_patient_id in (patient_a_id, patient_b_id)),
  constraint pmc_reviewed_ck       check (status = 'pending_review' or (reviewed_by is not null and reviewed_at is not null)),
  constraint pmc_target_req_ck     check (status not in ('confirmed_duplicate','merge_approved','merged','unmerge_requested','unmerge_approved','unmerged')
                                          or merge_target_patient_id is not null),
  -- two-person rule for merges
  constraint pmc_two_person_ck     check (status not in ('merge_approved','merged','unmerge_requested','unmerge_approved','unmerged')
                                          or (approved_by is not null and approved_at is not null and approved_by <> reviewed_by)),
  constraint pmc_merged_ck         check (status not in ('merged','unmerge_requested','unmerge_approved','unmerged')
                                          or (merged_by is not null and merged_at is not null and merge_snapshot is not null)),
  constraint pmc_unmerge_req_ck    check (status not in ('unmerge_requested','unmerge_approved','unmerged') or unmerge_requested_by is not null),
  -- two-person rule for unmerges
  constraint pmc_unmerge_two_ck    check (status not in ('unmerge_approved','unmerged')
                                          or (unmerge_approved_by is not null and unmerge_approved_by <> unmerge_requested_by)),
  constraint pmc_unmerged_ck       check (status <> 'unmerged' or (unmerged_by is not null and unmerged_at is not null))
);
alter table clinical.patient_match_candidates enable row level security;
create index pmc_queue_idx     on clinical.patient_match_candidates (status) where status in ('pending_review','confirmed_duplicate','merge_approved','unmerge_requested');
create index pmc_patient_b_idx on clinical.patient_match_candidates (patient_b_id);
create index pmc_run_idx       on clinical.patient_match_candidates (detected_by_run_id) where detected_by_run_id is not null;
