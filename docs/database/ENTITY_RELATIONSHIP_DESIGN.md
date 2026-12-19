# CLINEXUS: Entity-Relationship Design

**Status:** DESIGN. Awaiting approval.
All tables are in schema `clinical` unless marked `audit.`. Mermaid does not allow dots in entity names, so diagrams omit the schema prefix.

---

## 1. Overview: all entities

```mermaid
erDiagram
    profiles ||--o{ staff_hospital_affiliations : "works at"
    hospitals ||--o{ staff_hospital_affiliations : "employs"
    profiles ||--o{ patient_access_grants : "is granted"
    patients ||--o{ patient_access_grants : "is subject of"
    patients |o--o| profiles : "patient login (role=patient)"

    patients ||--o{ patient_identifiers : "identified by"
    hospitals |o--o{ patient_identifiers : "issues"
    patients ||--o{ patient_match_candidates : "candidate A/B"

    patients ||--o{ documents : "owns"
    hospitals |o--o{ documents : "source of"
    documents ||--o{ hospital_document_references : "referenced as"
    hospitals ||--o{ hospital_document_references : "issues"
    documents ||--o{ document_pages : "has"
    documents ||--o{ document_artifacts : "derives"
    documents |o--o{ extraction_runs : "processed by"
    extraction_runs |o--o{ document_artifacts : "produced"

    documents |o--o{ clinical_events : "source of"
    extraction_runs |o--o{ clinical_events : "produced"
    patients ||--o{ clinical_events : "has"
    clinical_events |o--o{ clinical_events : "canonical / supersedes"
    clinical_events ||--o| conditions : "subtype"
    clinical_events ||--o| medications : "subtype"
    clinical_events ||--o| allergies : "subtype"
    clinical_events ||--o| investigations : "subtype"
    clinical_events ||--o| imaging_studies : "subtype"
    documents |o--o{ imaging_studies : "DICOM file"

    clinical_events ||--o{ event_relationships : "source"
    clinical_events |o--o{ event_relationships : "target"
    documents |o--o{ event_relationships : "target (DOCUMENTED_IN)"

    patients ||--o{ conflicts : "has"
    conflicts ||--|{ conflict_events : "involves"
    clinical_events ||--o{ conflict_events : "in conflict"
    conflicts |o--o{ event_relationships : "CONTRADICTS edge"

    clinical_events |o--o{ evidence : "supported by"
    event_relationships |o--o{ evidence : "supported by"
    document_pages |o--o{ evidence : "located on"
    documents ||--o{ evidence : "cited from"

    patients ||--o{ ai_explanations : "about"
    ai_explanations ||--|{ ai_explanation_events : "references"
    clinical_events ||--o{ ai_explanation_events : "referenced by"
```

`audit.access_log` deliberately has **no foreign keys**. It records IDs as plain values so audit rows survive any change to the clinical data and never block it.

## 2. Users, hospitals and access

```mermaid
erDiagram
    profiles {
        uuid id PK "= auth.users.id"
        text role "admin|doctor|records_officer|patient"
        uuid patient_id FK "UK, only when role=patient"
        boolean is_active
        boolean mfa_required
    }
    hospitals {
        uuid id PK
        text short_code UK
        text name
        boolean is_active
    }
    staff_hospital_affiliations {
        uuid profile_id PK,FK
        uuid hospital_id PK,FK
        date valid_from
        date valid_to
    }
    patient_access_grants {
        uuid id PK
        uuid profile_id FK
        uuid patient_id FK
        text grant_reason "care|referral|records_management|break_glass|patient_self"
        text access_level "read|read_write"
        timestamptz expires_at
        timestamptz revoked_at
    }
    profiles ||--o{ staff_hospital_affiliations : ""
    hospitals ||--o{ staff_hospital_affiliations : ""
    profiles ||--o{ patient_access_grants : "grantee"
    patients ||--o{ patient_access_grants : ""
```

- **profiles ↔ auth.users (1:1).** `profiles.id` is the Supabase Auth user id (a cross-schema FK to `auth.users`, `ON DELETE RESTRICT`). The role lives **only** here. It is written by admin endpoints and never read from JWT `user_metadata` or `app_metadata`.
- **profiles → patients (0..1).** Only patient accounts link to a patient record. A check constraint enforces `role='patient' ⇔ patient_id IS NOT NULL`.
- **staff_hospital_affiliations (M:N).** A doctor or records officer may work at several hospitals. Affiliation alone grants **no** patient access. It determines which hospitals a records officer may file documents for.
- **patient_access_grants (M:N with history).** These are the single source of truth for "who may see which patient". Rows are never deleted: they are revoked or they expire. A break-glass grant requires a justification and a short expiry.

## 3. Patients and identity

```mermaid
erDiagram
    patients {
        uuid id PK
        text status "active|merged|inactive"
        uuid merged_into_patient_id FK
        text given_name
        text family_name
        date date_of_birth
        text date_of_birth_precision
        text sex_at_birth
    }
    patient_identifiers {
        uuid id PK
        uuid patient_id FK
        uuid hospital_id FK "null for national/health IDs"
        text identifier_type "mrn|abha_number|abha_address|insurance_id|other"
        text identifier_value
        text status "active|retired|entered_in_error"
    }
    patient_match_candidates {
        uuid id PK
        uuid patient_a_id FK
        uuid patient_b_id FK
        numeric match_score
        text match_method
        text status "pending_review|confirmed_duplicate|rejected_not_duplicate|merged|unmerged"
        uuid reviewed_by FK
        uuid[] moved_document_ids "merge snapshot"
    }
    patients ||--o{ patient_identifiers : ""
    hospitals |o--o{ patient_identifiers : ""
    patients ||--o{ patient_match_candidates : "A"
    patients ||--o{ patient_match_candidates : "B"
    patients |o--o{ patients : "merged into"
```

- An identifier is unique per `(hospital_id, identifier_type, identifier_value)`, with NULL hospitals treated as equal. If the same MRN at the same hospital is seen on two patients, that is an identity conflict and the insert is rejected. That rejection is what raises a match candidate.
- `patient_match_candidates` stores each pair once (`patient_a_id < patient_b_id`). Scores and the evidence for each matched field are kept, and **every merge requires a human `reviewed_by`**.

## 4. Documents and processing

```mermaid
erDiagram
    documents {
        uuid id PK
        uuid patient_id FK "current owner"
        uuid ingest_patient_id "immutable; storage prefix"
        uuid hospital_id FK
        text document_type
        text storage_path UK "immutable"
        text original_filename "immutable"
        text mime_type "immutable"
        text sha256 "immutable"
        int page_count
        date document_date
        text document_date_precision
        text processing_status
        text ocr_status
        text extraction_status
        text identity_verification_status
        timestamptz uploaded_at
    }
    hospital_document_references {
        uuid id PK
        uuid document_id FK
        uuid patient_id FK
        uuid hospital_id FK
        text reference_type "accession_number|report_id|encounter_id|order_id|study_instance_uid|other"
        text reference_value
    }
    document_pages {
        uuid id PK
        uuid document_id FK
        uuid patient_id FK
        int page_number "UK with document_id"
        text page_text
        int text_version
        tsvector text_tsv "generated"
    }
    document_artifacts {
        uuid id PK
        uuid document_id FK
        uuid patient_id FK
        text artifact_type
        text storage_path UK
        uuid produced_by_run_id FK
    }
    extraction_runs {
        uuid id PK
        uuid patient_id FK
        uuid document_id FK "null for patient-level runs"
        text run_type
        text pipeline_version
        text provider
        text model_name
        text model_version
        text status
    }
    documents ||--o{ hospital_document_references : ""
    documents ||--o{ document_pages : ""
    documents ||--o{ document_artifacts : ""
    documents |o--o{ extraction_runs : ""
    extraction_runs |o--o{ document_artifacts : ""
```

- **The original is kept separate from what is derived from it.** `documents` describes the immutable original in `.../original/`. `document_artifacts` describes everything derived (`processed/`, `extracted/`). A trigger blocks changes to `storage_path`, `sha256`, `original_filename`, `mime_type`, `file_size_bytes` and `ingest_patient_id`.
- **Hospital references.** One accession number can link a radiology report to its DICOM study, and the same document can carry several references. Lookups on `(hospital_id, reference_type, reference_value)` find related or duplicate uploads.
- **Pages.** One row per page holds the current OCR text and its `text_version`. Evidence records the version it was matched against.

## 5. Clinical events, relationships, conflicts and evidence

```mermaid
erDiagram
    clinical_events {
        uuid id PK
        uuid patient_id FK
        text event_type
        uuid document_id FK
        uuid extraction_run_id FK
        text source_type
        text concept_system
        text concept_code
        text concept_display
        text original_text
        date event_date_start
        date event_date_end
        timestamptz event_datetime
        text event_date_precision
        text event_date_basis
        text date_original_text
        text temporality "current|historical|unknown"
        boolean is_negated
        text certainty
        text subject
        numeric extraction_confidence
        text review_status
        text record_status
        uuid canonical_event_id FK
        uuid superseded_by_event_id FK
    }
    conditions {
        uuid event_id PK,FK
        text clinical_status
    }
    medications {
        uuid event_id PK,FK
        text medication_action
        numeric dose_value
    }
    allergies {
        uuid event_id PK,FK
        text substance_text
    }
    investigations {
        uuid event_id PK,FK
        numeric value_numeric
        text unit_ucum
    }
    imaging_studies {
        uuid event_id PK,FK
        text modality
        text study_instance_uid
        uuid dicom_document_id FK
    }
    event_relationships {
        uuid id PK
        uuid patient_id FK
        text relationship_type
        uuid source_event_id FK
        uuid target_event_id FK
        uuid target_document_id FK
        text origin
        numeric confidence
        uuid conflict_id FK
    }
    conflicts {
        uuid id PK
        uuid patient_id FK
        text conflict_type
        text severity
        text status
        text resolution_type
        text resolution_notes
        uuid reviewed_by FK
    }
    conflict_events {
        uuid conflict_id PK,FK
        uuid event_id PK,FK
        uuid patient_id FK
        text role
    }
    evidence {
        uuid id PK
        uuid patient_id FK
        uuid document_id FK
        int page_number FK
        uuid clinical_event_id FK
        uuid event_relationship_id FK
        text supports_field
        text supporting_text
        int char_start
        int char_end
        int text_version
        text extraction_method
        numeric extraction_confidence
        text source_match_status
    }
    clinical_events ||--o| conditions : ""
    clinical_events ||--o| medications : ""
    clinical_events ||--o| allergies : ""
    clinical_events ||--o| investigations : ""
    clinical_events ||--o| imaging_studies : ""
    clinical_events ||--o{ event_relationships : "source"
    clinical_events |o--o{ event_relationships : "target"
    conflicts ||--|{ conflict_events : ""
    clinical_events ||--o{ conflict_events : ""
    clinical_events |o--o{ evidence : ""
    event_relationships |o--o{ evidence : ""
```

### 5.1 Relationship semantics

| `relationship_type` | Source → target | Example |
|---|---|---|
| `DIAGNOSED_WITH` | event (encounter or investigation) → condition | Admission 2023-04 → Type 2 diabetes |
| `PRESCRIBED` | condition or encounter → medication | T2DM → Metformin 500 mg BD |
| `TESTED_FOR` | investigation or imaging → condition | HbA1c → T2DM |
| `RESULTED_IN` | investigation or imaging → finding (condition) | MRI brain → "no acute infarct" (negated condition) |
| `CHANGED_TO` | medication → medication | Metformin 500 mg → 1000 mg |
| `CONTRADICTS` | event ↔ event (stored once, linked to `conflicts`) | "No known allergies" vs "Penicillin allergy" |
| `DOCUMENTED_IN` | event → **document** (`target_document_id`) | MRI report event → its DICOM study file |

Each edge records `origin` (`extracted` / `rule_inferred` / `manual`), `extraction_run_id`, `confidence`, `rule_id`/`rule_version` and `created_by`. Where text supports an edge, there is at least one `evidence` row with `event_relationship_id`.

### 5.2 Assertions, canonical events and supersession

- Each row in `clinical_events` is **one statement made in one document**, or one manual clinician entry.
- When several documents state the same thing, deduplication groups them: duplicates set `canonical_event_id` to a canonical row whose own `canonical_event_id` is NULL. The timeline shows canonical rows along with a count of supporting assertions. Grouping can be undone.
- A correction or re-extraction creates a new row and sets the old one to `record_status='superseded'` with `superseded_by_event_id`. Nothing is deleted.

### 5.3 Conflicts vs CONTRADICTS edges

- `event_relationships` with type `CONTRADICTS` is the graph fact: these two assertions disagree.
- `conflicts` is the **review case**. It holds type, severity, status, notes and reviewer, and links to 2 or more events through `conflict_events`.
- Resolving a conflict never edits or deletes the events involved. If a clinician decides one source was wrong, they mark that event `entered_in_error` as a separate, audited action.

### 5.4 Evidence

- An evidence row supports **exactly one** claim: either a `clinical_event_id` or an `event_relationship_id`. `supports_field` says which part it supports (for example `concept`, `event_date`, `dose_value` or `negation`), so a single event can have separate evidence for its drug and its date.
- Location: `(document_id, page_number)` is a FK to `document_pages`, with `char_start`/`char_end` in that page's OCR text at `text_version`. Optional bounding boxes (JSONB) support highlighting.
- `source_match_status` describes **only how well the quote matches the source**, for example `exact_match`, `fuzzy_match`, `not_found` or `human_confirmed`. The schema has no column that records clinical truth.

## 6. AI explanations

```mermaid
erDiagram
    ai_explanations {
        uuid id PK
        uuid patient_id FK
        text explanation_type
        text provider
        text model_name
        text model_version
        text prompt_template_version
        text generated_text
        text input_snapshot_sha256
        text status "generated|stale|withdrawn"
        uuid requested_by FK
        timestamptz created_at
    }
    ai_explanation_events {
        uuid explanation_id PK,FK
        uuid event_id PK,FK
        uuid patient_id FK
    }
    ai_explanations ||--|{ ai_explanation_events : ""
    clinical_events ||--o{ ai_explanation_events : ""
```

The dependency runs one way: AI → clinical. **No clinical table has a FK to `ai_explanations`.** When a referenced event is superseded or a conflict is resolved, the backend marks dependent explanations `stale`. `input_snapshot_sha256` lets the backend detect changed inputs.

## 7. Patient consistency: the composite-FK pattern

Every table that carries `patient_id` and points at a patient-owned parent uses a **composite foreign key** that includes `patient_id`:

```
documents        UNIQUE (id, patient_id)
clinical_events  UNIQUE (id, patient_id), UNIQUE (id, event_type)

document_pages.(document_id, patient_id)        → documents(id, patient_id)
clinical_events.(document_id, patient_id)       → documents(id, patient_id)
evidence.(document_id, patient_id)              → documents(id, patient_id)
evidence.(clinical_event_id, patient_id)        → clinical_events(id, patient_id)
evidence.(document_id, page_number)             → document_pages(document_id, page_number)
event_relationships.(source_event_id, patient_id) → clinical_events(id, patient_id)
event_relationships.(target_event_id, patient_id) → clinical_events(id, patient_id)
conflict_events.(event_id, patient_id)          → clinical_events(id, patient_id)
conflict_events.(conflict_id, patient_id)       → conflicts(id, patient_id)
conditions.(event_id, event_type)               → clinical_events(id, event_type)   -- subtype guard
```

Effects:
1. Evidence can never cite a document belonging to another patient. A relationship can never join two patients' events. A conflict can never mix patients.
2. A subtype row can only attach to an event of the matching `event_type`. Each subtype table has `event_type` fixed by `CHECK (event_type = 'condition')` and so on.
3. With `MATCH SIMPLE` (the default), a NULL optional reference such as `target_event_id` is not checked, which is the intended behaviour.
4. These FKs are `DEFERRABLE INITIALLY IMMEDIATE`, so the merge procedure can re-point a patient in one transaction with `SET CONSTRAINTS ALL DEFERRED`.

## 8. Patient merge and unmerge (procedure design)

**Precondition:** a `patient_match_candidates` row with `status='confirmed_duplicate'`, `reviewed_by` set, and a reviewer allowed to merge (a records officer or admin, per SECURITY_ARCHITECTURE.md).

**Merge B into A**, as one transaction run by FastAPI's identity service as the dedicated role `clinexus_identity`. Its RLS scope is limited to the two patients named in `app.merge_source_patient_id` and `app.merge_target_patient_id` (SECURITY_ARCHITECTURE.md §4, §6.3):
1. `SET CONSTRAINTS ALL DEFERRED`. Lock both patient rows (`SELECT … FOR UPDATE`).
2. Record a snapshot: B's document IDs → `moved_document_ids`, and B's manual-entry event IDs → `moved_manual_event_ids`.
3. `UPDATE … SET patient_id = A WHERE patient_id = B` across every patient-owned table: identifiers, documents, hospital refs, pages, artifacts, runs, events, relationships, conflicts, conflict events, evidence, explanations and explanation links. Then copy B's active access grants to A, de-duplicated.
4. Set B to `status='merged'` and `merged_into_patient_id = A`. Set the candidate to `status='merged'` with `merged_by` and `merged_at`. Mark A's AI explanations `stale`.
5. Write an `audit.access_log` row with `action='merge'`. Commit, at which point the deferred FKs are checked.

**Unmerge** moves the documents in `moved_document_ids` and everything derived from them back to B, plus `moved_manual_event_ids`. Rows created after the merge that cite both patients' documents (for example a cross-document conflict) are moved to `needs_review` and flagged to a records officer. They are not guessed. `documents.ingest_patient_id` and storage paths never change at any point.

## 9. Timeline reconstruction (view design)

`clinical.v_patient_timeline` (`WITH (security_invoker = true)`, so the caller's RLS applies):
- Source: `clinical_events` where `record_status = 'active'` and `canonical_event_id IS NULL`, joined to `documents` (document date and type) and to subtype summaries.
- `timeline_date = coalesce(event_datetime::date, event_date_start)`. **It never falls back to the document date silently.**
- `timeline_bucket = 'dated' | 'undated'`. Undated events are listed separately, ordered by `documents.document_date`, and labelled *"date not stated; shown at document date"*.
- It also exposes `event_date_precision` and `event_date_basis`, so the UI can show "~2019" or "≈3 years before 2024-02-10".
- It includes the number of supporting assertions and evidence rows, and the number of open conflicts per event.
