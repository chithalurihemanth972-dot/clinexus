# CLINEXUS: Table Specifications

**Status:** APPROVED with revisions (2026-12-19). This is the authoritative column-level specification. The migrations in `supabase/migrations/20261220*` implement it. They are **not applied** yet.

## 0. Conventions (apply to every table unless stated)

| Convention | Rule |
|---|---|
| Schema | `clinical` (`audit.access_log` is in `audit`) |
| Primary key | `id uuid PRIMARY KEY DEFAULT gen_random_uuid()` (pure join tables use a composite PK instead) |
| Timestamps | `created_at timestamptz NOT NULL DEFAULT now()`. Mutable tables also get `updated_at timestamptz NOT NULL DEFAULT now()`, maintained by the trigger `clinical.tg_set_updated_at()` (SECURITY INVOKER). |
| Actor columns | `created_by uuid NULL REFERENCES clinical.profiles(id)`. NULL means a system/pipeline action, and the run is in `extraction_run_id`. |
| Confidence | `numeric(4,3) CHECK (x BETWEEN 0 AND 1)` |
| Vocabularies | `text NOT NULL CHECK (x IN (...))`. No Postgres ENUM types (decision D8). |
| Dates | `date` for clinical dates with day or coarser precision. `timestamptz` for instants. Never `timestamp` without time zone. |
| Patient ownership | Every patient-owned table has `patient_id uuid NOT NULL`, a composite FK through its parent (ERD §7) and an index led by `patient_id`. |
| Deletes | No DELETE grants on clinical tables for application roles. Use soft delete, revoke or supersede. FKs to clinical parents are `ON DELETE RESTRICT`. |
| Composite patient FKs | `DEFERRABLE INITIALLY IMMEDIATE` (merge procedure) |
| FK indexes | Every FK column is indexed, either explicitly or as the leading column of a composite index |
| RLS | `ENABLE ROW LEVEL SECURITY` on every table, with policies defined in SECURITY_ARCHITECTURE.md §6 |
| Text limits | `CHECK (char_length(x) <= N)` on free-text columns that could be abused (names, notes) |

Legend used in column tables: **Req** = `NOT NULL`. **Opt** = nullable.

---

## MODULE I: Users and access

### 1. `clinical.profiles`

**Purpose:** Application identity and **the only authorization role source**, 1:1 with `auth.users`.
**PK:** `id` (no default: it equals the auth user id).
**FKs:** `id → auth.users(id) ON DELETE RESTRICT`. `patient_id → clinical.patients(id)`. `created_by → profiles(id)`.

| Column | Type | Req | Notes |
|---|---|---|---|
| id | uuid | Req | = `auth.users.id` |
| role | text | Req | `admin` \| `doctor` \| `records_officer` \| `patient` |
| display_name | text | Req | ≤ 200 chars |
| patient_id | uuid | Opt | Required iff `role='patient'` |
| professional_registration_number | text | Opt | e.g. medical council registration, for doctors |
| is_active | boolean | Req | default `true`. Deactivate instead of deleting. |
| mfa_required | boolean | Req | default `true` for staff roles (set by backend) |
| deactivated_at | timestamptz | Opt | |
| deactivated_by | uuid | Opt | FK profiles |
| created_by, created_at, updated_at | | | conventions |

**Constraints:** `CHECK ((role = 'patient') = (patient_id IS NOT NULL))`. `UNIQUE (patient_id)` (one login per patient record for now). `CHECK (is_active OR deactivated_at IS NOT NULL)`.
**Indexes:** PK. `UNIQUE(patient_id)`. `(role) WHERE is_active`.
**Relationships:** grantee of `patient_access_grants`, member of `staff_hospital_affiliations`, actor on reviews and uploads.
**Security:** written only by admin endpoints. Never synced from `user_metadata`. RLS lets `clinexus_api` see its own row (and all rows when `app.role='admin'`). No worker access.

### 2. `clinical.staff_hospital_affiliations`

**Purpose:** Which hospitals a staff member works for. It scopes records-officer filing and is **not** a patient-access grant.
**PK:** `(profile_id, hospital_id)`.
**FKs:** `profile_id → profiles(id)`. `hospital_id → hospitals(id)`.

| Column | Type | Req | Notes |
|---|---|---|---|
| profile_id | uuid | Req | |
| hospital_id | uuid | Req | |
| position_title | text | Opt | |
| valid_from | date | Req | default `current_date` |
| valid_to | date | Opt | NULL = current |
| created_by, created_at, updated_at | | | |

**Constraints:** `CHECK (valid_to IS NULL OR valid_to >= valid_from)`. Only staff roles may be affiliated (enforced in the backend; a cross-table CHECK is not possible).
**Indexes:** PK. `(hospital_id)`.
**Security:** admin-managed. Readable by `clinexus_api` (own rows, or all for admin).

### 3. `clinical.patient_access_grants`

**Purpose:** The single source of truth for patient-level access (who may see which patient, why, and until when).
**PK:** `id`.
**FKs:** `profile_id → profiles`, `patient_id → patients`, `granted_by → profiles`, `revoked_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| profile_id | uuid | Req | grantee |
| patient_id | uuid | Req | |
| grant_reason | text | Req | `care_relationship` \| `referral` \| `records_management` \| `break_glass` \| `patient_consent` |
| access_level | text | Req | `read` \| `read_write` (write = may upload, edit metadata, verify or reject events, and resolve conflicts, within the caller's role) |
| justification | text | Opt | **Required** for `break_glass`. ≤ 2000 chars. |
| starts_at | timestamptz | Req | default `now()` |
| expires_at | timestamptz | Opt | **Required** for `break_glass` (≤ 24 h, backend-enforced) |
| granted_by | uuid | Req | |
| revoked_at | timestamptz | Opt | |
| revoked_by | uuid | Opt | |
| revocation_reason | text | Opt | |
| created_at, updated_at | | | |

**Constraints:**
- `CHECK (grant_reason <> 'break_glass' OR (justification IS NOT NULL AND expires_at IS NOT NULL))`
- `CHECK (expires_at IS NULL OR expires_at > starts_at)`
- `CHECK ((revoked_at IS NULL) = (revoked_by IS NULL))`
- Partial unique: `UNIQUE (profile_id, patient_id, grant_reason) WHERE revoked_at IS NULL`

**Indexes:** `(profile_id, patient_id) WHERE revoked_at IS NULL` (drives the RLS function). `(patient_id)`.
**Security:** never deleted. Created or revoked by admin and by records officers (`records_management` and care grants requested by doctors, per the RBAC matrix). Every change is audited.

---

## MODULE B: Hospitals

### 4. `clinical.hospitals`

**Purpose:** Organisations that contribute records.
**PK:** `id`.

| Column | Type | Req | Notes |
|---|---|---|---|
| name | text | Req | ≤ 300 |
| short_code | text | Req | UNIQUE, `^[A-Z0-9_]{2,20}$`. Used in UI and logs. |
| hospital_type | text | Opt | `hospital` \| `clinic` \| `diagnostic_lab` \| `imaging_center` \| `other` |
| registration_number | text | Opt | government or accreditation registration |
| city, state, postal_code | text | Opt | |
| country_code | text | Req | default `'IN'`, `^[A-Z]{2}$` |
| mrn_label | text | Opt | how this hospital names its patient number (e.g. "UHID") |
| is_active | boolean | Req | default true |
| created_by, created_at, updated_at | | | |

**Indexes:** `UNIQUE(short_code)`. `(name)`.
**Security:** not PHI. Readable by all application roles. Writable by admin only.

### 5. `clinical.hospital_document_references`

**Purpose:** References a hospital uses for a document (accession number, report id, encounter number, DICOM StudyInstanceUID). Used for linking related documents and detecting duplicate uploads.
**PK:** `id`.
**FKs:** `(document_id, patient_id) → documents(id, patient_id)`. `hospital_id → hospitals`.

| Column | Type | Req | Notes |
|---|---|---|---|
| document_id | uuid | Req | |
| patient_id | uuid | Req | |
| hospital_id | uuid | Req | |
| reference_type | text | Req | `accession_number` \| `report_id` \| `encounter_id` \| `order_id` \| `study_instance_uid` \| `other` |
| reference_value | text | Req | ≤ 128 |
| source | text | Req | `extracted` \| `uploader_entered` \| `dicom_header` |
| extraction_run_id | uuid | Opt | FK extraction_runs |
| created_by, created_at | | | |

**Constraints:** `UNIQUE (document_id, reference_type, reference_value)`.
**Indexes:** `(hospital_id, reference_type, reference_value)` (cross-document lookup). `(patient_id)`.
**Security:** PHI-adjacent and patient-scoped by RLS.

---

## MODULE A: Patients

### 6. `clinical.patients`

**Purpose:** The internal patient record. The demographics are the **minimum needed for identity resolution and display**.
**PK:** `id`.
**FKs:** `merged_into_patient_id → patients(id)`. `created_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| status | text | Req | `active` \| `merged` \| `inactive` |
| merged_into_patient_id | uuid | Opt | set only when `status='merged'` |
| given_name | text | Opt | ≤ 200 |
| middle_name | text | Opt | |
| family_name | text | Opt | |
| full_name_search | text | Req | **generated** `btrim(regexp_replace(lower(coalesce(given_name,'') \|\| ' ' \|\| coalesce(middle_name,'') \|\| ' ' \|\| coalesce(family_name,'')), '\s+', ' ', 'g'))` for matching (`concat_ws` is not immutable, so it can't be used in a generated column) |
| date_of_birth | date | Opt | |
| date_of_birth_precision | text | Req | `day` \| `month` \| `year` \| `unknown` (default `unknown`) |
| sex_at_birth | text | Req | `female` \| `male` \| `intersex` \| `unknown` (default `unknown`) |
| phone_e164 | text | Opt | `^\+[1-9][0-9]{7,14}$` |
| email | text | Opt | |
| city, state, postal_code | text | Opt | only to the degree needed for matching |
| country_code | text | Opt | |
| registration_source | text | Req | `records_officer` \| `hospital_integration` \| `patient_self` \| `backfill` |
| created_by, created_at, updated_at | | | |

**Constraints:**
- `CHECK ((status = 'merged') = (merged_into_patient_id IS NOT NULL))`
- `CHECK (merged_into_patient_id <> id)`
- `CHECK (date_of_birth_precision = 'unknown' OR date_of_birth IS NOT NULL)`
- A merge target must itself be `active`, which prevents chains. This is enforced by the merge procedure plus a constraint trigger.

**Indexes:** `(status)`. `(date_of_birth)`. `(family_name, given_name)`. `GIN (full_name_search extensions.gin_trgm_ops)` (`pg_trgm` approved, decision O4). `(merged_into_patient_id) WHERE merged_into_patient_id IS NOT NULL`.
**Security:** the most sensitive identity table. Patient-scoped RLS (`id` is the patient key). National IDs are **not** stored here.

### 7. `clinical.patient_identifiers`

**Purpose:** Many identifiers per patient across hospitals, plus national health IDs.
**PK:** `id`.
**FKs:** `patient_id → patients`. `hospital_id → hospitals`. `(source_document_id, patient_id) → documents(id, patient_id)`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_id | uuid | Req | |
| hospital_id | uuid | Opt | NULL for national or health IDs (ABHA) |
| identifier_type | text | Req | `mrn` \| `abha_number` \| `abha_address` \| `insurance_id` \| `other` |
| identifier_value | text | Req | normalised (trimmed, upper-cased where the type allows), ≤ 128 |
| status | text | Req | `active` \| `retired` \| `entered_in_error` |
| is_verified | boolean | Req | default false. True once confirmed against a source document or by staff. |
| source_document_id | uuid | Opt | where it was observed |
| created_by, created_at, updated_at | | | |

**Constraints:**
- `UNIQUE NULLS NOT DISTINCT (hospital_id, identifier_type, identifier_value)`. One identifier maps to one patient. A collision is an identity conflict and is routed to `patient_match_candidates`.
- `CHECK (identifier_type <> 'mrn' OR hospital_id IS NOT NULL)`.
- **Aadhaar numbers must not be stored.** Any future government ID needs HMAC-only storage and a legal review. This is enforced as policy, and the type is deliberately absent from the CHECK list.

**Indexes:** the unique index above (the lookup path). `(patient_id)`.
**Security:** patient-scoped RLS. Records officers create identifiers.

### 8. `clinical.patient_match_candidates`

**Purpose:** Duplicate detection plus the **human-reviewed, two-person-approved** merge and unmerge workflow, with its history.
**PK:** `id`.
**FKs:** `patient_a_id`, `patient_b_id`, `merge_target_patient_id → patients`. `reviewed_by`, `approved_by`, `merged_by`, `unmerge_requested_by`, `unmerge_approved_by → profiles`. `detected_by_run_id → extraction_runs`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_a_id | uuid | Req | |
| patient_b_id | uuid | Req | |
| match_score | numeric(5,4) | Req | 0–1 |
| match_method | text | Req | `deterministic_identifier` \| `probabilistic_demographic` \| `document_identity_mismatch` \| `manual_report` |
| matched_fields | jsonb | Opt | per-field agreement detail (flexible metadata, **no raw identifier values**) |
| detected_by_run_id | uuid | Opt | |
| status | text | Req | `pending_review` → `confirmed_duplicate` / `rejected_not_duplicate` → `merge_approved` → `merged` → `unmerge_approved` → `unmerged` |
| reviewed_by / reviewed_at / review_notes | | Opt | **person 1**: confirms or rejects the duplicate and picks the surviving patient |
| merge_target_patient_id | uuid | Opt | must be A or B. Required from `confirmed_duplicate` onwards. |
| approved_by / approved_at | | Opt | **person 2**: must differ from `reviewed_by` |
| merged_by / merged_at | | Opt | executor (person 1 or 2) |
| moved_document_ids / moved_manual_event_ids | uuid[] | Opt | merge snapshot used for unmerge |
| unmerge_requested_by / unmerge_approved_by / unmerged_at | | Opt | unmerge also needs two different people |
| created_at, updated_at | | | |

**Constraints:**
- `CHECK (patient_a_id < patient_b_id)` and `UNIQUE (patient_a_id, patient_b_id)`
- `CHECK (status = 'pending_review' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))`, so **no decision without a human**
- `CHECK (status NOT IN ('confirmed_duplicate','merge_approved','merged','unmerge_approved','unmerged') OR merge_target_patient_id IS NOT NULL)`
- `CHECK (status NOT IN ('merge_approved','merged','unmerge_approved','unmerged') OR (approved_by IS NOT NULL AND approved_at IS NOT NULL AND approved_by <> reviewed_by))`: **two-person rule**
- `CHECK (status NOT IN ('merged','unmerge_approved','unmerged') OR (merged_by IS NOT NULL AND merged_at IS NOT NULL AND moved_document_ids IS NOT NULL))`
- `CHECK (status NOT IN ('unmerge_approved','unmerged') OR (unmerge_requested_by IS NOT NULL AND unmerge_approved_by IS NOT NULL AND unmerge_requested_by <> unmerge_approved_by))`
- `CHECK (status <> 'unmerged' OR unmerged_at IS NOT NULL)`
- `CHECK (merge_target_patient_id IS NULL OR merge_target_patient_id IN (patient_a_id, patient_b_id))`
- Workflow trigger `clinical.tg_match_candidates_workflow()` (SECURITY INVOKER):
  - Allows only the transitions listed above.
  - Requires that whoever is recorded for a step (`reviewed_by`, `approved_by`, `merged_by`, `unmerge_*`) is the **calling profile** (`app.profile_id`).
  - Writes an `audit.access_log` row for every transition.

**Indexes:** `(status) WHERE status IN ('pending_review','confirmed_duplicate','merge_approved')`. `(patient_b_id)` (A is covered by the unique index).
**Security:** the worker may INSERT detections only. Workflow columns are updatable only by `clinexus_identity` (column grants) for records officers. `clinexus_api` (records officer) can read. **A merge is never executed automatically.**

---

## MODULE C: Documents

### 9. `clinical.documents`

**Purpose:** Metadata for one immutable original source file in Storage.
**PK:** `id`. **Also** `UNIQUE (id, patient_id)` as the composite-FK target.
**FKs:** `patient_id → patients`. `hospital_id → hospitals`. `uploaded_by`, `deleted_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_id | uuid | Req | current owner (changes only on merge) |
| ingest_patient_id | uuid | Req | patient at upload. **Immutable.** It is the storage prefix. |
| hospital_id | uuid | Opt | NULL if the origin is unknown (e.g. a patient-uploaded scan) |
| document_type | text | Req | `mri_report` \| `ct_report` \| `xray_report` \| `ultrasound_report` \| `other_imaging_report` \| `blood_test_report` \| `lab_report` \| `prescription` \| `discharge_summary` \| `medical_history` \| `clinical_note` \| `dicom` \| `nifti` \| `other` |
| title | text | Opt | |
| storage_bucket | text | Req | `CHECK (storage_bucket = 'clinical-documents')` |
| storage_path | text | Req | UNIQUE. **Immutable.** |
| original_filename | text | Req | **Immutable.** Never used in the storage path. ≤ 255. |
| mime_type | text | Req | **Immutable.** `application/pdf`, `image/png`, `image/jpeg`, `image/tiff`, `application/dicom`, `application/octet-stream` (`.nii`), `application/gzip` (`.nii.gz`). The two NIfTI types are allowed **only** for `document_type='nifti'` and only with a matching file extension. |
| file_size_bytes | bigint | Opt | **Immutable once set.** `> 0`. NULL while `pending_upload`. |
| sha256 | text | Opt | **Immutable once set.** `^[0-9a-f]{64}$`. NULL while `pending_upload`. |
| page_count | integer | Opt | `>= 0` |
| language | text | Opt | BCP-47, e.g. `en`, `hi` |
| document_date | date | Opt | the date the document itself states (report or issue date) |
| document_date_precision | text | Req | `day` \| `month` \| `year` \| `unknown` |
| document_date_source | text | Req | `stated_in_document` \| `uploader_entered` \| `dicom_header` \| `unknown` |
| upload_channel | text | Req | `records_officer` \| `patient` \| `hospital_integration` \| `backfill` |
| uploaded_by | uuid | Opt | NULL for integrations |
| uploaded_at | timestamptz | Req | default `now()` |
| processing_status | text | Req | `pending_upload` \| `queued` \| `processing` \| `processed` \| `failed` \| `quarantined` |
| ocr_status | text | Req | document-level **text acquisition** status (PyMuPDF text layer and/or OCR): `pending` \| `running` \| `completed` \| `partial` \| `failed` \| `not_required` (DICOM, NIfTI) |
| extraction_status | text | Req | `pending` \| `running` \| `completed` \| `failed` \| `needs_review` \| `not_applicable` |
| identity_verification_status | text | Req | `unverified` \| `matched` \| `mismatch_flagged` \| `confirmed_by_staff` |
| identity_match_score | numeric(4,3) | Opt | |
| last_error | text | Opt | ≤ 1000. **No PHI in error text.** |
| metadata | jsonb | Opt | e.g. DICOM header summary (modality, StudyInstanceUID), scanner info |
| legal_hold | boolean | Req | default false |
| retention_until | date | Opt | set by policy (open decision O7) |
| deleted_at / deleted_by / deletion_reason | | Opt | soft delete |
| created_at, updated_at | | | |

**Constraints:**
- `CHECK (storage_path LIKE ingest_patient_id::text || '/' || id::text || '/original/%')`
- `CHECK (processing_status = 'pending_upload' OR (sha256 IS NOT NULL AND file_size_bytes IS NOT NULL))`
- `CHECK (document_date_precision = 'unknown' OR document_date IS NOT NULL)`
- `CHECK (deleted_at IS NULL OR NOT legal_hold)`
- NIfTI rules: `CHECK ((mime_type IN ('application/octet-stream','application/gzip')) = (document_type = 'nifti'))`, `CHECK (mime_type <> 'application/gzip' OR storage_path LIKE '%.nii.gz')`, `CHECK (mime_type <> 'application/octet-stream' OR storage_path LIKE '%.nii')`. A generic MIME type is never trusted on its own: the worker must validate the file signature (NIfTI-1/2 header `sizeof_hdr` + magic `n+1`/`n+2`, gzip magic `1f 8b`) before `processing_status` leaves `queued`.
- `CHECK (position('..' IN storage_path) = 0)`
- `CHECK ((deleted_at IS NULL) = (deleted_by IS NULL))`
- Partial unique `UNIQUE (patient_id, sha256) WHERE deleted_at IS NULL AND sha256 IS NOT NULL` blocks duplicate uploads of the same file for one patient
- Immutability trigger `clinical.tg_documents_immutable()` (SECURITY INVOKER) rejects changes to `ingest_patient_id`, `storage_bucket`, `storage_path`, `original_filename` and `mime_type`, and rejects changes to `sha256` or `file_size_bytes` once they are non-NULL

**Indexes:** `(patient_id, document_date DESC)`. `(hospital_id)`. `(processing_status) WHERE processing_status IN ('pending_upload','queued','processing','failed')`. `(uploaded_at)`. `(patient_id) WHERE identity_verification_status = 'mismatch_flagged'`.
**Relationships:** parent of pages, artifacts, references, events, evidence and runs.
**Security:** patient-scoped RLS. No DELETE grant. Downloads only through backend-issued signed URLs.

### 10. `clinical.document_pages`

**Purpose:** Per-page extracted text, which is the anchor for page-level evidence. Text comes either from the PDF's own text layer (PyMuPDF) or from OCR (a Hugging Face model, with optional OpenCV preprocessing).
**PK:** `id`. `UNIQUE (document_id, page_number)` (the evidence FK target).
**FKs:** `(document_id, patient_id) → documents(id, patient_id)`. `(text_run_id, patient_id) → extraction_runs(id, patient_id)`.

| Column | Type | Req | Notes |
|---|---|---|---|
| document_id | uuid | Req | |
| patient_id | uuid | Req | |
| page_number | integer | Req | `>= 1` |
| page_text | text | Opt | the page's extracted text. NULL until extraction completes. |
| text_source | text | Req | `pending` \| `pdf_text_layer` (PyMuPDF) \| `ocr` (HF model) \| `hybrid` (text layer + OCR of embedded images) \| `none` (blank page) |
| text_status | text | Req | page-level processing status: `pending` \| `completed` \| `failed` \| `skipped` |
| text_version | integer | Req | default 1. Incremented every time the page text is re-extracted. |
| text_run_id | uuid | Opt | the `extraction_runs` row (`text_layer_extraction` or `ocr`) that produced `page_text`. That row carries provider, model repository, revision and inference method. |
| ocr_confidence | numeric(4,3) | Opt | page-level OCR confidence. **NULL for text-layer pages** and for models that give no usable score. |
| ocr_confidence_method | text | Opt | `model_token_probability` \| `engine_reported` \| `heuristic`. Required when `ocr_confidence` is set. |
| page_image_path | text | Opt | Storage path under `processed/` (the rendered or preprocessed image that was OCR'd) |
| width_px, height_px | integer | Opt | `> 0` |
| rotation_degrees | integer | Opt | `0` \| `90` \| `180` \| `270` (applied during preprocessing) |
| text_tsv | tsvector | — | `GENERATED ALWAYS AS (to_tsvector('english', coalesce(page_text,''))) STORED` |
| created_at, updated_at | | | |

**Constraints:**
- `CHECK (text_status <> 'completed' OR (text_source <> 'pending' AND text_run_id IS NOT NULL))`
- `CHECK (text_source <> 'pdf_text_layer' OR ocr_confidence IS NULL)`
- `CHECK ((ocr_confidence IS NULL) = (ocr_confidence_method IS NULL))`

**Indexes:** `UNIQUE (document_id, page_number)`. `(patient_id)`. `(text_run_id)`. `GIN (text_tsv)`. `(document_id) WHERE text_status IN ('pending','failed')`.
**Security:** contains PHI text and is patient-scoped by RLS. Written by the worker only. Not visible to the patient role (decision O6: raw machine text is not clinician-reviewed).

### 11. `clinical.document_artifacts`

**Purpose:** Derived files (`processed/`, `extracted/`), kept separate from the immutable original.
**PK:** `id`.
**FKs:** `(document_id, patient_id) → documents`. `produced_by_run_id → extraction_runs`.

| Column | Type | Req | Notes |
|---|---|---|---|
| document_id, patient_id | uuid | Req | |
| artifact_type | text | Req | `normalized_pdf` \| `page_image` \| `preprocessed_image` (OpenCV output) \| `ocr_raw_output` (model output JSON) \| `ocr_layout` \| `extraction_json` \| `dicom_metadata_json` \| `thumbnail` |
| page_number | integer | Opt | for per-page artifacts |
| storage_path | text | Req | UNIQUE. `CHECK (storage_path ~ ('/' \|\| document_id::text \|\| '/(processed\|extracted)/'))` |
| mime_type | text | Req | |
| sha256 | text | Req | |
| file_size_bytes | bigint | Req | |
| produced_by_run_id | uuid | Req | |
| created_at | | | |

**Indexes:** `(document_id)`. `(patient_id)`. `(produced_by_run_id)`.
**Security:** patient-scoped. Worker writes, API reads. Rows are immutable (insert-only; superseded artifacts point to a newer run).

### 12. `clinical.extraction_runs`

**Purpose:** Provenance for every machine-processing step: PyMuPDF text-layer extraction, Hugging Face OCR, entity extraction, normalization, temporal resolution, relationships, deduplication, conflict detection and identity matching. **This is where the OCR model actually used is recorded, per run.** There is deliberately **no OCR-model table**. Which model is *configured* lives in worker configuration, not in the database (Architecture §10).
**PK:** `id`. `UNIQUE (id, patient_id)`.
**FKs:** `patient_id → patients`. `(document_id, patient_id) → documents` (nullable). `triggered_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_id | uuid | Req | |
| document_id | uuid | Opt | NULL for patient-level runs (conflict detection, dedup, identity matching) |
| run_type | text | Req | `text_layer_extraction` \| `ocr` \| `entity_extraction` \| `normalization` \| `temporal_resolution` \| `relationship_extraction` \| `deduplication` \| `conflict_detection` \| `identity_matching` |
| pipeline_version | text | Req | semver of the CLINEXUS pipeline |
| provider | text | Opt | `pymupdf` \| `huggingface` \| `internal` \| `google` \| `anthropic` \| `openai` \| `other` |
| model_repository | text | Opt | Hugging Face repository id `owner/name`. Required when `provider='huggingface'`. |
| model_revision | text | Opt | **Pinned 40-hex commit SHA** of the HF repository. Required when `provider='huggingface'`. A branch name like `main` is rejected. |
| model_name / model_version | text | Opt | for non-HF models, and the library version for PyMuPDF (e.g. `1.24.x`) |
| inference_method | text | Opt | `local` \| `hf_inference_endpoint` \| `hf_inference_providers` \| `other_hosted` \| `not_applicable`. Required for `ocr` runs. |
| prompt_template_version | text | Opt | for LLM / VLM prompts |
| parameters | jsonb | Opt | e.g. `{"dpi":300,"preprocessing":["deskew","denoise","adaptive_threshold"],"device":"cuda"}`. OpenCV steps are recorded here. |
| status | text | Req | `queued` \| `running` \| `succeeded` \| `failed` \| `cancelled` |
| started_at / finished_at | timestamptz | Opt | |
| error_message | text | Opt | ≤ 1000, no PHI |
| triggered_by | uuid | Opt | NULL = automatic |
| created_at | | | |

**Constraints:**
- `CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)`
- `CHECK (run_type NOT IN ('text_layer_extraction','ocr','entity_extraction') OR document_id IS NOT NULL)`
- `CHECK (run_type <> 'text_layer_extraction' OR provider = 'pymupdf')`
- `CHECK (run_type <> 'ocr' OR (provider IS NOT NULL AND inference_method IS NOT NULL AND inference_method <> 'not_applicable'))`
- `CHECK (provider <> 'huggingface' OR (model_repository ~ '^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$' AND model_revision ~ '^[0-9a-f]{40}$'))`
- `CHECK (status <> 'succeeded' OR finished_at IS NOT NULL)`

**Indexes:** `(document_id, run_type, created_at DESC)`. `(patient_id)`. `(status) WHERE status IN ('queued','running')`. `(provider, model_repository, model_revision) WHERE provider = 'huggingface'` (finds every page produced by a given model revision, for re-processing).
**Security:** patient-scoped. Worker writes. Hosted inference (`hf_inference_*`, `other_hosted`) sends PHI off-platform, so it is **not permitted with real data until compliance gate G0 approves that provider**. This is enforced in worker configuration and audited through this column.

---

## MODULE D: Clinical events

### 13. `clinical.clinical_events` (supertype)

**Purpose:** One clinical **assertion**: a statement made in one document, or one manual clinician entry. It is the backbone of the timeline.
**PK:** `id`. Also `UNIQUE (id, patient_id)` and `UNIQUE (id, event_type)` as composite-FK targets.
**FKs:** `patient_id → patients`. `(document_id, patient_id) → documents`. `(extraction_run_id, patient_id) → extraction_runs(id, patient_id)`. `(canonical_event_id, patient_id) → clinical_events(id, patient_id)`. `(superseded_by_event_id, patient_id) → clinical_events(id, patient_id)`. `reviewed_by`, `created_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_id | uuid | Req | |
| event_type | text | Req | `condition` \| `medication` \| `allergy` \| `investigation` \| `imaging_study` \| `procedure` \| `encounter` \| `symptom` \| `vital_sign` \| `other` |
| source_type | text | Req | `document_extraction` \| `manual_entry` \| `structured_import` |
| document_id | uuid | Opt | required for `document_extraction` |
| extraction_run_id | uuid | Opt | required for `document_extraction` |
| section_name | text | Opt | document section where the statement was found (e.g. `impression`, `past_history`) |
| original_text | text | Req | verbatim wording (≤ 4000) |
| concept_system | text | Opt | `snomed_ct` \| `loinc` \| `icd10` \| `icd11` \| `rxnorm` \| `atc` \| `dicom` \| `local` |
| concept_code | text | Opt | |
| concept_display | text | Opt | normalised preferred term |
| normalization_method | text | Opt | `exact_lookup` \| `fuzzy_lookup` \| `model` \| `manual` |
| normalization_confidence | numeric(4,3) | Opt | |
| event_date_start | date | Opt | start of the stated date range |
| event_date_end | date | Opt | end of the range (for month or year precision, or real ranges) |
| event_datetime | timestamptz | Opt | only for `datetime` precision |
| event_date_precision | text | Req | `datetime` \| `day` \| `month` \| `year` \| `range` \| `unknown` |
| event_date_basis | text | Req | `stated` \| `relative_to_document_date` \| `relative_to_other_event` \| `manual` \| `unknown` |
| date_original_text | text | Opt | verbatim date phrase, e.g. "3 years ago", "since childhood" |
| temporality | text | Req | `current` \| `historical` \| `unknown` |
| is_negated | boolean | Req | default false ("no evidence of fracture") |
| certainty | text | Req | `confirmed` \| `probable` \| `possible` \| `unknown` (as stated in the source) |
| subject | text | Req | `patient` \| `family_member` \| `other`. Default `patient`. |
| extraction_confidence | numeric(4,3) | Opt | required for `document_extraction` |
| review_status | text | Req | `unreviewed` \| `verified` \| `rejected` \| `corrected` |
| reviewed_by / reviewed_at | | Opt | |
| record_status | text | Req | `active` \| `superseded` \| `entered_in_error` |
| superseded_by_event_id | uuid | Opt | |
| canonical_event_id | uuid | Opt | NULL = this row is canonical |
| created_by, created_at, updated_at | | | |

**Constraints:** these implement *no silent date inference*.
- `CHECK (source_type <> 'document_extraction' OR (document_id IS NOT NULL AND extraction_run_id IS NOT NULL AND extraction_confidence IS NOT NULL))`
- `CHECK (source_type <> 'manual_entry' OR created_by IS NOT NULL)`
- `CHECK ((event_date_precision = 'unknown') = (event_date_basis = 'unknown'))`
- `CHECK (event_date_precision <> 'unknown' OR (event_date_start IS NULL AND event_date_end IS NULL AND event_datetime IS NULL))`
- `CHECK (event_date_precision <> 'datetime' OR event_datetime IS NOT NULL)`
- `CHECK (event_date_precision NOT IN ('day','month','year','range') OR event_date_start IS NOT NULL)`
- `CHECK (event_date_precision <> 'day' OR event_date_end IS NULL OR event_date_end = event_date_start)`
- `CHECK (event_date_end IS NULL OR event_date_end >= event_date_start)`
- `CHECK (event_date_basis = 'stated' OR event_date_basis = 'unknown' OR date_original_text IS NOT NULL OR source_type = 'manual_entry')`. A relative date must keep its original phrase.
- `CHECK (record_status <> 'superseded' OR superseded_by_event_id IS NOT NULL)`
- `CHECK (canonical_event_id IS NULL OR canonical_event_id <> id)`. Canonical rows must themselves be canonical, which a constraint trigger checks.
- `CHECK (review_status = 'unreviewed' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))`

**Indexes:**
- `(patient_id, event_date_start) WHERE record_status = 'active' AND canonical_event_id IS NULL`: timeline
- `(patient_id, event_type, event_date_start)`: per-type history
- `(document_id)`, `(extraction_run_id)`
- `(concept_system, concept_code)`
- `(canonical_event_id) WHERE canonical_event_id IS NOT NULL`
- `(patient_id) WHERE review_status = 'unreviewed'`: review queue

**Security:** patient-scoped RLS. Worker inserts extractions. `clinexus_api` inserts manual entries and updates only the review, supersession and canonical columns (column grants).

### 14–18. Subtype tables (1:1 with `clinical_events`)

Shared pattern for every subtype table:
- `event_id uuid PRIMARY KEY`
- `event_type text NOT NULL DEFAULT '<type>' CHECK (event_type = '<type>')`
- `FOREIGN KEY (event_id, event_type) REFERENCES clinical.clinical_events(id, event_type) ON DELETE RESTRICT`
- No `patient_id`. Access goes through the parent event: RLS uses `EXISTS` on `clinical_events` and the parent's `patient_id` index.
- `created_at`, `updated_at`

#### 14. `clinical.conditions`
Diagnoses, problems and findings (including imaging findings).

| Column | Type | Req | Notes |
|---|---|---|---|
| clinical_status | text | Req | `active` \| `recurrence` \| `relapse` \| `inactive` \| `remission` \| `resolved` \| `unknown` |
| severity | text | Opt | `mild` \| `moderate` \| `severe` \| `unknown` |
| body_site_text | text | Opt | |
| body_site_code | text | Opt | SNOMED body structure |
| laterality | text | Opt | `left` \| `right` \| `bilateral` \| `not_applicable` \| `unknown` |
| stage_text | text | Opt | |
| is_finding | boolean | Req | default false. True for imaging or lab findings that are not established diagnoses. |

#### 15. `clinical.medications`

| Column | Type | Req | Notes |
|---|---|---|---|
| medication_action | text | Req | `prescribed` \| `administered` \| `dispensed` \| `continued` \| `discontinued` \| `changed` \| `reported_taking` |
| drug_text | text | Req | as written |
| strength_value | numeric | Opt | `> 0` |
| strength_unit | text | Opt | |
| dose_value | numeric | Opt | `> 0` |
| dose_unit | text | Opt | |
| dose_text | text | Opt | original dose phrase |
| route | text | Opt | `oral` \| `iv` \| `im` \| `sc` \| `topical` \| `inhaled` \| `sublingual` \| `rectal` \| `other` \| `unknown` |
| frequency_text | text | Opt | as written, e.g. "1-0-1", "BD" |
| frequency_code | text | Opt | normalised, e.g. `BID` |
| duration_text | text | Opt | |
| duration_days | integer | Opt | `> 0`, only when stated |
| is_prn | boolean | Opt | |
| indication_text | text | Opt | |

**Constraint:** `CHECK (dose_value IS NULL OR dose_unit IS NOT NULL)`.

#### 16. `clinical.allergies`

| Column | Type | Req | Notes |
|---|---|---|---|
| substance_text | text | Req | |
| allergy_type | text | Req | `allergy` \| `intolerance` \| `unknown` |
| category | text | Opt | `medication` \| `food` \| `environment` \| `biologic` \| `other` |
| reaction_text | text | Opt | |
| reaction_code | text | Opt | SNOMED |
| severity | text | Opt | `mild` \| `moderate` \| `severe` \| `unknown` |
| criticality | text | Opt | `low` \| `high` \| `unable_to_assess` |

"No known drug allergies" is stored as an allergy event with `is_negated = true` and `concept_code` set to the SNOMED "no known allergy" concept. This is what makes it detectable as a contradiction.

#### 17. `clinical.investigations`
Laboratory and blood tests: one row per result analyte.

| Column | Type | Req | Notes |
|---|---|---|---|
| test_name_text | text | Req | as written |
| panel_name | text | Opt | e.g. "CBC", "Lipid profile" |
| specimen_type | text | Opt | |
| value_type | text | Req | `numeric` \| `text` \| `coded` \| `range` \| `ratio` |
| value_numeric | numeric | Opt | |
| value_comparator | text | Opt | `<` \| `<=` \| `=` \| `>=` \| `>` |
| value_text | text | Opt | |
| unit_text | text | Opt | as written |
| unit_ucum | text | Opt | normalised UCUM |
| reference_low / reference_high | numeric | Opt | |
| reference_text | text | Opt | as printed |
| interpretation | text | Opt | `normal` \| `low` \| `high` \| `critical_low` \| `critical_high` \| `abnormal` \| `unknown` |
| interpretation_source | text | Opt | `report_flag` \| `computed_from_reference_range`. **A computed interpretation is labelled as such.** |
| result_status | text | Opt | `preliminary` \| `final` \| `amended` \| `unknown` |

**Constraints:** `CHECK (value_type <> 'numeric' OR value_numeric IS NOT NULL)`. `CHECK (reference_high IS NULL OR reference_low IS NULL OR reference_high >= reference_low)`. `CHECK ((interpretation IS NULL) = (interpretation_source IS NULL))`.

#### 18. `clinical.imaging_studies`
MRI, CT, X-ray, ultrasound and other imaging reports.
**Extra FK:** `dicom_document_id → documents(id)`. Subtype tables have no `patient_id`, so same-patient consistency cannot come from a composite FK here. A constraint trigger checks instead that the DICOM document's `patient_id` equals the parent event's `patient_id` and that its `document_type = 'dicom'`.

| Column | Type | Req | Notes |
|---|---|---|---|
| modality | text | Req | DICOM codes: `MR` \| `CT` \| `CR` \| `DX` \| `US` \| `PT` \| `NM` \| `MG` \| `XA` \| `OT` |
| body_part_text | text | Opt | |
| body_part_code | text | Opt | |
| laterality | text | Opt | as in conditions |
| contrast | text | Opt | `with` \| `without` \| `with_and_without` \| `unknown` |
| study_description | text | Opt | |
| study_instance_uid | text | Opt | `^[0-9]+(\.[0-9]+)*$`, ≤ 64 |
| accession_number | text | Opt | |
| technique_text | text | Opt | |
| findings_text | text | Opt | verbatim findings section |
| impression_text | text | Opt | verbatim impression section |
| report_status | text | Opt | `preliminary` \| `final` \| `amended` \| `addendum` \| `unknown` |
| reporting_radiologist | text | Opt | |
| dicom_document_id | uuid | Opt | the DICOM file (document_type `dicom`) |

**Indexes:** `(study_instance_uid)`. `(accession_number)`. `(dicom_document_id)`.
**Radiology integration:**
1. The report document produces an `imaging_study` event, with evidence on its findings and impression pages.
2. Individual findings become `condition` events (`is_finding = true`), linked by `RESULTED_IN`.
3. DICOM files are documents (`document_type='dicom'`). Their header summary (StudyInstanceUID, PatientID, StudyDate, Modality) goes into `documents.metadata` and `hospital_document_references`.
4. Report and study are matched by UID or accession and linked through `dicom_document_id` and `DOCUMENTED_IN`.
5. A DICOM PatientID that differs from the patient's MRN at that hospital raises `identity_verification_status = 'mismatch_flagged'`.

---

## MODULE E: Event relationships

### 19. `clinical.event_relationships`

**Purpose:** Typed, provenance-bearing edges between events, or from an event to a document.
**PK:** `id`. `UNIQUE (id, patient_id)`.
**FKs:** `(source_event_id, patient_id)`, `(target_event_id, patient_id) → clinical_events(id, patient_id)`. `(target_document_id, patient_id) → documents(id, patient_id)`. `(extraction_run_id, patient_id) → extraction_runs`. `conflict_id → conflicts` (composite with `patient_id`). `created_by`, `reviewed_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_id | uuid | Req | |
| relationship_type | text | Req | `DIAGNOSED_WITH` \| `PRESCRIBED` \| `TESTED_FOR` \| `RESULTED_IN` \| `CHANGED_TO` \| `CONTRADICTS` \| `DOCUMENTED_IN` |
| source_event_id | uuid | Req | |
| target_event_id | uuid | Opt | |
| target_document_id | uuid | Opt | only for `DOCUMENTED_IN` |
| origin | text | Req | `extracted` \| `rule_inferred` \| `manual` |
| extraction_run_id | uuid | Opt | required unless `origin='manual'` |
| rule_id / rule_version | text | Opt | required for `rule_inferred` |
| confidence | numeric(4,3) | Opt | required unless `origin='manual'` |
| conflict_id | uuid | Opt | required for `CONTRADICTS` |
| review_status | text | Req | `unreviewed` \| `verified` \| `rejected` |
| reviewed_by / reviewed_at | | Opt | |
| record_status | text | Req | `active` \| `retracted` |
| created_by, created_at, updated_at | | | |

**Constraints:**
- `CHECK (num_nonnulls(target_event_id, target_document_id) = 1)`
- `CHECK ((relationship_type = 'DOCUMENTED_IN') = (target_document_id IS NOT NULL))`
- `CHECK (target_event_id IS NULL OR target_event_id <> source_event_id)`
- `CHECK ((relationship_type = 'CONTRADICTS') = (conflict_id IS NOT NULL))`
- `CHECK (origin = 'manual' OR (extraction_run_id IS NOT NULL AND confidence IS NOT NULL))`
- `CHECK (origin <> 'rule_inferred' OR rule_id IS NOT NULL)`
- `UNIQUE NULLS NOT DISTINCT (relationship_type, source_event_id, target_event_id, target_document_id)`

**Indexes:** `(source_event_id)`. `(target_event_id) WHERE target_event_id IS NOT NULL`. `(target_document_id) WHERE …`. `(patient_id, relationship_type)`. `(conflict_id)`.
**Security:** patient-scoped. Worker inserts. API reviews.

---

## MODULE F: Conflicts

### 20. `clinical.conflicts`

**Purpose:** A review case for contradictions between clinical assertions. **The system never auto-resolves one.**
**PK:** `id`. `UNIQUE (id, patient_id)`.
**FKs:** `patient_id → patients`. `(detected_by_run_id, patient_id) → extraction_runs`. `assigned_to`, `reviewed_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_id | uuid | Req | |
| conflict_type | text | Req | `value_mismatch` \| `temporal_inconsistency` \| `negation_contradiction` \| `medication_discrepancy` \| `allergy_contradiction` \| `laterality_mismatch` \| `identity_mismatch` \| `other` |
| severity | text | Req | `low` \| `medium` \| `high` \| `critical` |
| description | text | Req | factual and system-generated ("Document A states X; Document B states Y"). No clinical judgement. |
| detected_by | text | Req | `rule` \| `model` \| `manual` |
| detection_rule_id / detection_rule_version | text | Opt | required for `rule` |
| detected_by_run_id | uuid | Opt | required for `rule` and `model` |
| status | text | Req | `open` \| `in_review` \| `resolved` \| `dismissed`. Default `open`. |
| assigned_to | uuid | Opt | |
| resolution_type | text | Opt | `confirmed_discrepancy` \| `source_error_identified` \| `not_a_conflict` \| `superseded_by_newer_information` \| `other` |
| resolution_notes | text | Opt | ≤ 4000 |
| reviewed_by / reviewed_at | | Opt | |
| created_by, created_at, updated_at | | | |

**Constraints:**
- `CHECK (status NOT IN ('resolved','dismissed') OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND resolution_type IS NOT NULL AND resolution_notes IS NOT NULL))`. Resolution requires a human and notes.
- `CHECK (detected_by = 'manual' OR detected_by_run_id IS NOT NULL)`

**Indexes:** `(patient_id, status)`. `(status, severity) WHERE status IN ('open','in_review')` (the work queue). `(assigned_to) WHERE status IN ('open','in_review')`.
**Security:** the worker can INSERT and update **no** status or resolution columns (column grants). Only `clinexus_api`, under an `access_level='read_write'` grant, may change status.

### 21. `clinical.conflict_events`

**Purpose:** The events involved in a conflict (M:N).
**PK:** `(conflict_id, event_id)`.
**FKs:** `(conflict_id, patient_id) → conflicts(id, patient_id)`. `(event_id, patient_id) → clinical_events(id, patient_id)`.

| Column | Type | Req | Notes |
|---|---|---|---|
| conflict_id, event_id, patient_id | uuid | Req | |
| role | text | Req | `primary` \| `conflicting` \| `context` |
| created_at | | | |

**Constraint:** each conflict has ≥ 2 rows with role `primary`/`conflicting`. This is checked by a deferred constraint trigger at commit.
**Indexes:** PK. `(event_id)`. `(patient_id)`.

---

## MODULE G: Evidence

### 22. `clinical.evidence`

**Purpose:** Traces one claim (an event or a relationship) to an exact location in a source document. Verification here means **correspondence to the source**, never clinical truth.
**PK:** `id`.
**FKs:** `(document_id, patient_id) → documents`. `(document_id, page_number) → document_pages(document_id, page_number)`. `(clinical_event_id, patient_id) → clinical_events`. `(event_relationship_id, patient_id) → event_relationships`. `(extraction_run_id, patient_id) → extraction_runs`. `verified_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_id | uuid | Req | |
| document_id | uuid | Req | |
| page_number | integer | Opt | NULL only for `locator_type` other than `page_text` |
| locator_type | text | Req | `page_text` \| `document_metadata` \| `dicom_header` |
| clinical_event_id | uuid | Opt | exactly one of event or relationship |
| event_relationship_id | uuid | Opt | |
| supports_field | text | Req | `whole_claim` \| `concept` \| `event_date` \| `negation` \| `certainty` \| `value` \| `dose` \| `frequency` \| `laterality` \| `relationship` \| `other` |
| supporting_text | text | Req | verbatim quote, ≤ 4000 |
| char_start / char_end | integer | Opt | offsets into `document_pages.page_text` at `text_version` |
| text_version | integer | Opt | required for `page_text` |
| bounding_boxes | jsonb | Opt | `[{"x":..,"y":..,"w":..,"h":..}]`, normalised 0–1 |
| extraction_method | text | Req | `rule_based` \| `nlp_model` \| `llm_extraction` \| `manual` \| `structured_import` |
| extraction_run_id | uuid | Opt | required unless `manual` |
| extraction_confidence | numeric(4,3) | Opt | |
| source_match_status | text | Req | `unverified` \| `exact_match` \| `fuzzy_match` \| `not_found` \| `human_confirmed` \| `human_rejected` \| `stale_text_version` |
| source_match_score | numeric(4,3) | Opt | |
| source_match_method | text | Opt | `exact_substring` \| `normalized_fuzzy` \| `human_review` |
| verified_by / verified_at | | Opt | required for `human_*` |
| created_at, updated_at | | | |

**Constraints:**
- `CHECK (num_nonnulls(clinical_event_id, event_relationship_id) = 1)`
- `CHECK (locator_type <> 'page_text' OR (page_number IS NOT NULL AND text_version IS NOT NULL))`
- `CHECK (char_start IS NULL OR (char_start >= 0 AND char_end > char_start))`
- `CHECK (source_match_status NOT IN ('human_confirmed','human_rejected') OR (verified_by IS NOT NULL AND verified_at IS NOT NULL))`
- `CHECK (extraction_method = 'manual' OR extraction_run_id IS NOT NULL)`
- An immutability trigger blocks changes to `supporting_text`, `document_id`, `page_number`, `char_start`, `char_end` and `text_version`. A corrected span becomes a new evidence row.

**Every claim needs evidence.** For `document_extraction` events, a deferred constraint trigger at commit requires at least one evidence row with `supports_field IN ('whole_claim','concept')`.

**Indexes:** `(clinical_event_id)`. `(event_relationship_id)`. `(document_id, page_number)`. `(patient_id)`. `(patient_id) WHERE source_match_status IN ('unverified','not_found','stale_text_version')`.
**Security:** patient-scoped. The worker inserts and sets automated match statuses. Human statuses come only from `clinexus_api`.

---

## MODULE H: AI intelligence

### 23. `clinical.ai_explanations`

**Purpose:** Model-generated narrative, stored **separately** from clinical facts. It is never a source for clinical tables.
**PK:** `id`. `UNIQUE (id, patient_id)`.
**FKs:** `patient_id → patients`. `requested_by → profiles`.

| Column | Type | Req | Notes |
|---|---|---|---|
| patient_id | uuid | Req | |
| explanation_type | text | Req | `timeline_summary` \| `event_summary` \| `conflict_explanation` \| `evidence_summary` \| `question_answer` |
| provider | text | Req | |
| model_name | text | Req | |
| model_version | text | Req | |
| prompt_template_version | text | Req | |
| generation_params | jsonb | Opt | |
| generated_text | text | Req | |
| input_snapshot_sha256 | text | Req | hash of the input set (event IDs + record versions) |
| status | text | Req | `generated` \| `stale` \| `withdrawn` |
| requested_by | uuid | Opt | |
| created_at, updated_at | | | |

**Constraints:** rows are immutable except `status`, enforced by trigger.
**Indexes:** `(patient_id, created_at DESC)`. `(patient_id) WHERE status = 'generated'`.
**Security:** patient-scoped. The UI must label every row as AI-generated. Not visible to the records-officer role.

### 24. `clinical.ai_explanation_events`

**PK:** `(explanation_id, event_id)`.
**FKs:** `(explanation_id, patient_id) → ai_explanations(id, patient_id)`. `(event_id, patient_id) → clinical_events(id, patient_id)`.
**Columns:** `explanation_id`, `event_id`, `patient_id` (all Req), `created_at`.
**Indexes:** `(event_id)`, which drives staleness marking when an event changes.

---

## AUDIT

### 25. `audit.access_log`

**Purpose:** An append-only record of every PHI access and every security-relevant action.
**PK:** `id bigint GENERATED ALWAYS AS IDENTITY`.
**FKs:** **none**, on purpose (ERD §1).

| Column | Type | Req | Notes |
|---|---|---|---|
| occurred_at | timestamptz | Req | default `now()` |
| request_id | uuid | Req | correlates with FastAPI logs |
| actor_profile_id | uuid | Opt | NULL for system or worker |
| actor_role | text | Req | `admin` \| `doctor` \| `records_officer` \| `patient` \| `worker` \| `system` |
| db_role | text | Req | default `current_user` |
| action | text | Req | `read` \| `search` \| `create` \| `update` \| `soft_delete` \| `download_url_issued` \| `upload_url_issued` \| `export` \| `access_denied` \| `break_glass` \| `grant_change` \| `merge` \| `unmerge` \| `ai_generate` |
| resource_type | text | Req | table or logical resource name |
| resource_id | uuid | Opt | |
| patient_id | uuid | Opt | |
| outcome | text | Req | `allowed` \| `denied` \| `error` |
| client_ip | inet | Opt | |
| user_agent | text | Opt | truncated to 300 |
| details | jsonb | Opt | **field names and counts only, never PHI values** |

**Indexes:** `BRIN (occurred_at)`. `(patient_id, occurred_at)`. `(actor_profile_id, occurred_at)`. `(action, occurred_at) WHERE outcome <> 'allowed'`.
**Security:** `clinexus_api` and `clinexus_worker` get **INSERT only** (plus `USAGE` on the identity sequence). There are no UPDATE or DELETE grants. `clinexus_auditor` gets SELECT. RLS is enabled with an INSERT-only policy per writer role.

---

## Views (design)

| View | Purpose | Security |
|---|---|---|
| `clinical.v_patient_timeline` | Canonical active events with dates, precision, basis, document date, evidence counts and open-conflict counts (ERD §9) | `security_invoker = true`, so the caller's grants and RLS apply |
| `clinical.v_review_queue` | Unreviewed events, unverified evidence and open conflicts for the patients the caller can access | `security_invoker = true` |

No materialized views over PHI: they don't support RLS.

## Helper functions (design; all `SECURITY INVOKER`, `SET search_path = ''`)

| Function | Returns | Purpose |
|---|---|---|
| `clinical.app_profile_id()` | uuid | `nullif(current_setting('app.profile_id', true), '')::uuid` |
| `clinical.app_role()` | text | reads `app.role` |
| `clinical.app_job_patient_id()` | uuid | reads `app.job_patient_id` (worker) |
| `clinical.app_accessible_patient_ids()` | setof uuid | the caller's own patient record (patient role) ∪ active, unexpired, unrevoked grants, but only if the profile is active |
| `clinical.app_writable_patient_ids()` | setof uuid | the same, limited to grants with `access_level = 'read_write'` |
| `clinical.app_merge_source()` / `clinical.app_merge_target()` | uuid | read `app.merge_source_patient_id` / `app.merge_target_patient_id` (only `clinexus_identity`) |
| `clinical.tg_set_updated_at()` | trigger | `updated_at = now()` |
| `clinical.tg_documents_immutable()`, `clinical.tg_evidence_immutable()`, `clinical.tg_ai_explanations_immutable()` | trigger | reject changes to immutable columns |
| constraint triggers | trigger | canonical-is-canonical, conflict has ≥ 2 events, extracted event has evidence, DICOM document belongs to the same patient |

EXECUTE on these is revoked from `PUBLIC` and granted only to `clinexus_api` and `clinexus_worker` (SECURITY_ARCHITECTURE.md §4).
