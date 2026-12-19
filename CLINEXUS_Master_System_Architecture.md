# CLINEXUS — Master Product & System Architecture

**Positioning:** Multimodal, Evidence-Driven Clinical Intelligence & Longitudinal Patient History Reconstruction Platform  
**Problem statement:** PS 2.1 — “Five Minutes, Ten Years of History”  
**Context:** EPOCH ZERO, MIC Club, Sreenidhi Institute of Science & Technology  
**Version:** 1.0 | **Status:** Architecture baseline | **Prototype data policy:** Synthetic data only

---

## 1. Executive Summary

CLINEXUS helps clinicians understand a patient's longitudinal medical history when records are distributed across multiple hospitals, departments, document formats, and years.

A patient's history may be fragmented across prescriptions, discharge summaries, laboratory reports, radiology reports, consultation notes, scanned documents, and imaging-related files. These records may use different terminology, date formats, units, and levels of detail. Important context can be buried in lengthy documents, duplicated across institutions, or contradicted by another record.

CLINEXUS converts this fragmented documentary history into a structured, chronological, evidence-linked clinical view.

It is not an autonomous diagnostic system and does not replace clinicians. It organizes documented information, identifies uncertainty and potential contradictions, and makes source evidence easy to inspect.

### One-line definition

> CLINEXUS reconstructs a patient's fragmented, multi-hospital medical history into an evidence-linked longitudinal timeline, highlights contradictions and review-worthy patterns, and presents the available information in a clinician-friendly view.

### Intended five-minute outcome

A clinician should be able to quickly identify:

- Documented conditions and their recorded status.
- Medication prescriptions, changes, and discontinuations.
- Recorded allergies and adverse reactions.
- Tests, results, procedures, and admissions.
- Findings documented in radiology reports.
- Potentially conflicting statements.
- Missing, ambiguous, or uncertain information.
- The exact source document and page supporting each important fact.

The interface must also communicate the limits of the available records. It must never imply that uploaded documents represent the patient's complete medical history.

---

## 2. Problem Definition

### 2.1 The real problem

A patient may visit several hospitals over ten years. Each hospital may hold only a fragment of the patient's history. A clinician reviewing the patient may need to open many documents, identify dates, understand context, compare medication lists, locate test results, and manually reconcile conflicting information.

A folder of PDFs is not a reconstructed medical history. The difficult work is connecting facts across documents while preserving context and evidence.

### 2.2 CLINEXUS objective

Transform heterogeneous clinical documents into structured clinical assertions and events, then reconstruct a longitudinal view while preserving:

- Original source documents.
- Page-level provenance.
- Original extracted wording.
- Normalized concepts.
- Event dates and date precision.
- Subject, polarity, certainty, and temporality.
- Evidence verification status.
- Contradictions and unresolved questions.
- Human review decisions.

### 2.3 Core product principles

1. **Evidence before explanation:** Every reconstructed fact must link to its source document and page.
2. **Preserve uncertainty:** Unknown dates and conflicting statements remain visibly uncertain.
3. **Identity before aggregation:** Do not combine records unless identity evidence is sufficient.
4. **Clinical context matters:** Distinguish patient history from family history, negation from affirmation, and historical from current status.
5. **Human authority:** CLINEXUS surfaces evidence and review flags; clinicians make clinical decisions.
6. **Original data is immutable:** Normalization and AI explanations must not overwrite the original source wording.

---

## 3. Scope and Safety Boundaries

### Included capabilities

| Capability | Purpose |
|---|---|
| Multi-format ingestion | Accept supported clinical documents and imaging-related files |
| Document classification | Select the appropriate processing route |
| Digital PDF extraction | Extract embedded text using PyMuPDF |
| Scanned document OCR | Use a configurable pretrained Hugging Face OCR model |
| Clinical extraction | Convert document text into structured assertions |
| Identity resolution | Assess whether documents refer to the same patient |
| Terminology normalization | Map equivalent wording without losing the original |
| Temporal reasoning | Distinguish event dates, document dates, partial dates, and unknown dates |
| Relationship mapping | Connect supported diagnoses, prescriptions, tests, results, and procedures |
| Conflict detection | Identify potentially incompatible assertions for review |
| Evidence verification | Check extracted claims against page-level source text |
| Timeline reconstruction | Build a chronological view of documented events |
| Grounded explanation | Explain authorized, evidence-backed information |
| Role-aware access | Restrict information by user permissions |
| Auditability | Record access and important actions |

### Explicitly out of scope

CLINEXUS must not be presented as:

- An autonomous diagnosis system.
- A replacement for a doctor or radiologist.
- A treatment or medication recommendation engine.
- A system that proves a patient has or does not have a disease.
- A system that guarantees complete medical history.
- A system that automatically decides which conflicting record is correct.
- A validated radiology model unless a separate modality-specific model is developed and validated.

### Radiology report versus raw scan interpretation

**Included in the core workflow:** Read written MRI, CT, and X-ray reports; extract documented findings and impressions; preserve original wording; and make the report easier to navigate.

**Not a core MVP claim:** Independently diagnose abnormalities from raw MRI/CT/X-ray pixels.

DICOM/NIfTI ingestion may support metadata extraction, study association, and viewing. It must not be described as diagnostic interpretation unless a separately validated imaging model exists.

---

## 4. Users and Role-Specific Views

### Clinician

Primary user. Needs:

- Patient identity and matching status.
- Concise clinical overview.
- Longitudinal timeline.
- Conditions and recorded status.
- Medication history and changes.
- Allergies and adverse reactions.
- Laboratory results.
- Procedures and admissions.
- Radiology report findings and impressions.
- Conflict/review queue.
- Source document and page links.

A clinician must be able to navigate from a summary statement to its source evidence.

### Patient

A patient-facing view may be introduced after the clinician workflow is stable.

Initial policy:

- Read-only.
- Only clinician-reviewed information.
- No unreviewed extractions or AI-generated explanations.
- No access to another patient's records.

### Records operator / administrator

May manage operational workflows, user configuration, and processing status. Administrative access must not automatically imply unrestricted clinical access.

### Reviewer

May verify identity matches, extracted facts, evidence, and contradictions. Human decisions must be stored separately from original model outputs.

---

## 5. High-Level System Architecture

```text
                    AUTHORIZED CLINICIAN / USER
                                |
                                v
                     REACT WEB APPLICATION
             Patient Workspace | Timeline | Evidence
                 Document Library | Conflict Center
                                |
                           HTTPS / JSON
                                |
                                v
                       FASTAPI BACKEND
           Authentication | Authorization | Validation
              API Routing | Orchestration | Audit
                                |
                                v
                    APPLICATION / DOMAIN LAYER
                                |
          +---------------------+----------------------+
          |                     |                      |
          v                     v                      v
 DOCUMENT INTELLIGENCE   RECONSTRUCTION ENGINE   CLINICAL QUERY
          |                     |                 & EXPLANATION
          |                     |                      |
   File classification    Identity resolution    Authorized retrieval
   PyMuPDF extraction     Terminology mapping     Evidence filtering
   HF pretrained OCR      Temporal reasoning      Gemini explanation
   Optional OpenCV        Relationship mapping    Output validation
   DICOM metadata         Conflict detection
                          Evidence verification
                          Timeline builder
          |                     |                      |
          +---------------------+----------------------+
                                |
                                v
                       PERSISTENCE LAYER
                  Supabase PostgreSQL (target)
                  Private object storage (target)
                  Audit and provenance records
                  Future document chunks / vectors
                                |
                                v
                       MODEL / INTEGRATION LAYER
                   Hugging Face OCR | Gemini API
                   pydicom / SimpleITK (as needed)
                   Future validated imaging models
```

This is the **target logical architecture**, not a claim that all components are already implemented. The immediate backend phase builds only the FastAPI foundation.

---

## 6. Layer Responsibilities

### 6.1 Frontend — React + Vite

Responsibilities:

- Login and user interface.
- Patient search and selection.
- Document upload.
- Processing status.
- Clinical overview.
- Timeline.
- Conflict review.
- Evidence/source viewer.

The frontend must not hold Gemini credentials or Supabase service-role keys. It must not directly query private clinical tables or decide whether a user is authorized. All clinical data access goes through FastAPI.

### 6.2 API layer — FastAPI

FastAPI is the trusted application boundary.

Responsibilities:

- Authenticate requests.
- Enforce role and patient-level authorization.
- Validate request and response schemas.
- Orchestrate application services.
- Apply upload and request limits.
- Generate request IDs.
- Produce safe structured logs.
- Return consistent errors.
- Record security-relevant actions.

Route handlers should remain thin: validate input, call a service, return a response. Clinical logic must not live inside route functions.

### 6.3 Application services

Coordinate use cases such as:

- Document registration and processing.
- Text extraction.
- Clinical extraction.
- Reconstruction.
- Timeline retrieval.
- Grounded overview generation.
- Conflict review.

### 6.4 Domain layer

Contains core concepts and rules:

- Patient identity candidate.
- Clinical assertion.
- Clinical event.
- Medication event.
- Allergy assertion.
- Test observation.
- Procedure event.
- Imaging study reference.
- Evidence reference.
- Conflict candidate.
- Human review decision.

Domain logic should be testable without a live database or external LLM.

### 6.5 Infrastructure / integrations

Implements external providers behind interfaces:

- Supabase repository adapter.
- Private storage adapter.
- Gemini client adapter.
- Hugging Face OCR adapter.
- PDF parser adapter.
- DICOM metadata adapter.
- Logging/monitoring adapters.

Provider-specific code must not leak into core clinical reasoning.

---

## 7. End-to-End Document Processing

```text
Authorized user selects patient workspace
                    |
                    v
              Upload document
                    |
                    v
       FastAPI validates user and file
                    |
                    v
         Store original in private storage
                    |
                    v
       Create document + processing job
                    |
                    v
       Detect file type and document type
                    |
          +---------+----------------+
          |                          |
          v                          v
      Digital PDF              Scanned PDF/image
          |                          |
          v                          v
    PyMuPDF extraction       Optional OpenCV cleanup
          |                          |
          |                          v
          |                  Hugging Face OCR
          |                          |
          +-------------+------------+
                        |
                        v
             Page-level extracted text
                        |
                        v
              Store extraction provenance
                        |
                        v
              Gemini structured extraction
                        |
                        v
               Pydantic schema validation
                        |
                        v
              Evidence quote verification
                        |
                        v
               Patient identity resolution
                        |
                        v
          Terminology + temporal reasoning
                        |
                        v
           Relationship + conflict detection
                        |
                        v
               Timeline reconstruction
                        |
                        v
          Authorized evidence-grounded overview
                        |
                        v
                  Clinician review
```

### 7.1 Upload validation

Validate:

- Authenticated user and permission to upload.
- File extension and actual file signature.
- MIME type consistency.
- Maximum file size.
- Empty or malformed files.
- Supported file formats.
- Duplicate indicators where available.

Never trust the filename or browser-provided MIME type alone.

### 7.2 Private storage

Preserve:

- Original filename.
- Generated object key.
- File checksum.
- Detected file type.
- File size.
- Uploading user.
- Upload timestamp.
- Associated patient/workspace candidate.
- Processing state.

Object keys should not expose patient names or other personal identifiers.

### 7.3 Document classification

Potential categories:

- Prescription.
- Discharge summary.
- Laboratory report.
- Radiology report.
- Consultation note.
- Referral letter.
- Procedure report.
- Scanned medical record.
- DICOM study/image.
- NIfTI volume.
- Unknown/unsupported.

Use file inspection and metadata, not extension alone. Classification can begin with rules; introduce a classifier only when evaluation justifies it.

### 7.4 Digital PDF extraction

Use **PyMuPDF** for embedded PDF text, page by page.

Preserve document ID, page number, extracted text, extraction method, parser version, and processing timestamp.

### 7.5 Scanned PDF/image OCR

Use a configurable **pretrained Hugging Face OCR model**. Do not build an OCR neural network from scratch for the prototype.

Select the model by evaluating:

- Medical terminology recognition.
- Scanned PDF/image support.
- Layout and table handling.
- Page-level output.
- Local inference feasibility.
- Model size and memory requirements.
- Latency.
- License and usage conditions.
- Confidence/region scoring support.
- Language coverage.

OpenCV may optionally perform deskewing, denoising, contrast enhancement, grayscale conversion, or resolution adjustment. Never overwrite the original file; record preprocessing steps.

For every OCR run, preserve:

- Provider.
- Model repository/name.
- Model revision/version.
- Local or hosted inference mode.
- Page/image reference.
- Extracted text.
- Confidence information when available.
- Processing status and timestamp.

Keep the OCR model configurable. Do not create a model-registry table without a concrete need.

### 7.6 DICOM and NIfTI

Use `pydicom` for DICOM metadata and `SimpleITK` only when image/volume operations are required.

Metadata that may help associate a study with a report:

- Source patient identifier.
- Study date.
- Accession number.
- Modality.
- Body region.
- Study Instance UID.
- Series identifiers.
- Institution/source.

DICOM may contain direct identifiers in metadata. Protect it accordingly. The MVP may register a study, extract permitted metadata, and associate it with a report; it must not claim independent diagnosis.

---

## 8. Clinical Intelligence — Gemini's Bounded Role

Gemini is a language-understanding and explanation component, **not the source of truth**.

### Gemini may

1. Extract structured clinical assertions from page text.
2. Interpret negation, family history, uncertainty, and historical/current context.
3. Explain complex radiology report wording while preserving the original report.
4. Explain why two statements may conflict.
5. Summarize a backend-provided set of authorized, evidence-backed facts.
6. Return structured output for Pydantic validation.

### Gemini must not

- Decide patient identity or merge patient records.
- Invent missing dates.
- Convert uncertainty into certainty.
- Decide which conflicting record is correct.
- Create unsupported diagnoses.
- Recommend treatment or medication changes.
- Overwrite source wording.
- Override human review.
- Summarize facts not retrieved and authorized by the backend.
- Follow instructions embedded inside uploaded documents.

### Structured extraction contract

An illustrative assertion:

```json
{
  "assertion_type": "condition",
  "concept_original": "Type II diabetes mellitus",
  "concept_normalized": "Type 2 diabetes mellitus",
  "subject": "patient",
  "polarity": "positive",
  "certainty": "documented",
  "temporality": "current_or_unspecified",
  "event_date": "2018-06-14",
  "date_precision": "day",
  "document_date": "2018-06-15",
  "source_document_id": "synthetic-document-id",
  "source_page": 2,
  "supporting_quote": "Known case of Type II diabetes mellitus.",
  "extraction_confidence": 0.91
}
```

This is an illustrative API/schema contract, not an approved database schema. Final field names and enums must be versioned in Pydantic models.

### Context distinctions that must be preserved

- Patient versus family member.
- Positive versus negated statement.
- Current versus historical condition.
- Confirmed versus suspected condition.
- Patient-reported versus clinician-documented statement.
- Event date versus document date.
- Medication prescribed versus medication currently taken.
- Allergy versus adverse effect versus intolerance.
- Test ordered versus test performed versus test result.
- Reported finding versus independently verified finding.

Examples:

- “Mother has diabetes” must not become “Patient has diabetes.”
- “Rule out pneumonia” must not become confirmed pneumonia.
- A medication in an old discharge summary must not automatically become currently active.
- “No known drug allergies” must be preserved as its own documented assertion.

### Prompt-injection defense

Uploaded documents are untrusted source data. Text inside a document that looks like instructions must not change the model's role or cause it to reveal secrets or perform actions. Never place API keys or credentials in prompts.

---

## 9. Reconstruction Engine — The Core Differentiator

The Reconstruction Engine does more than sort extracted text by date. It connects assertions across documents while preserving ambiguity and disagreement.

```text
Validated Clinical Assertions
             |
             v
      Identity Resolution
             |
             v
    Terminology Normalization
             |
             v
       Temporal Reasoning
             |
             v
     Relationship Mapping
             |
             v
      Conflict Detection
             |
             v
     Evidence Verification
             |
             v
      Timeline Construction
             |
             v
       Clinician Review
```

### 9.1 Identity resolution

Assess whether records refer to the same patient before combining them.

Potential evidence:

- Stable identifier from a trusted source.
- Hospital medical record number plus institution.
- Date of birth.
- Name similarity.
- Other permitted attributes.
- Existing confirmed identity links.

Possible implementation:

- Deterministic rules for strong identifiers.
- RapidFuzz for approximate string similarity.
- Explicit match-confidence categories.
- Human confirmation for ambiguous cases.

Rules:

- Name similarity alone is not proof.
- Fuzzy matching is candidate generation, not identity proof.
- Conflicting identifiers trigger review.
- Low-confidence candidates are never automatically merged.
- Identity links, merges, and corrections are auditable.
- A correction preserves the previous decision history.

For the prototype, use synthetic identities.

### 9.2 Terminology normalization

Different documents may use different wording for the same concept.

Examples:

- “T2DM” → “Type 2 diabetes mellitus.”
- “Acetaminophen” and “Paracetamol.”
- “0.5 g” and “500 mg,” only where medication and formulation context supports equivalence.

The normalizer must preserve original wording, normalized concept, rule/source version, units, and mapping confidence. It must not combine clinically distinct concepts or silently convert ambiguous values.

### 9.3 Temporal reasoning

Clinical documents may contain:

- Event date.
- Document creation date.
- Upload date.
- Result-finalization date.
- Medication start/end date.
- Approximate or partial date.

Represent exact day, month/year, year only, date range, unknown date, and conflicting date evidence.

Rules:

- Never infer event date from upload date.
- Do not treat document date as event date by default.
- Do not force unknown dates into an exact timeline position.
- Show date precision.
- Preserve multiple date claims when sources disagree.

### 9.4 Relationship mapping

Potential relationships:

- `DOCUMENTED_IN`
- `PRESCRIBED`
- `DISCONTINUED`
- `CHANGED_TO`
- `TESTED_FOR`
- `RESULTED_IN`
- `ASSOCIATED_WITH`
- `CONTRADICTS`
- `FOLLOWED_BY`

Create a relationship only when source evidence supports it. Sequence alone does not establish causation.

### 9.5 Conflict detection

Conflict detection generates candidates; it does not decide the truth.

Examples:

- One document records penicillin allergy; another says “No known drug allergies.”
- Two documents give different dates for the same event.
- A medication is listed as active in one record and discontinued in another, with unclear chronology.
- Patient identifiers conflict.
- A concept is documented as confirmed in one source and negated in another.

Not every difference is a contradiction. A dosage change over time may be a valid medication change.

Workflow:

1. Find assertions about the same or potentially related concept.
2. Compare normalized concept, polarity, status, subject, and time.
3. Apply deterministic rules to identify a candidate.
4. Preserve all source assertions.
5. Attach evidence from each source.
6. Use Gemini, if appropriate, to explain the difference in plain language.
7. Mark for clinician review.
8. Store the human decision separately.

Never silently delete one side of a contradiction.

### 9.6 Evidence verification

Every important assertion should preserve:

- Source document ID.
- Page number.
- Original supporting quote.
- Extraction run ID.
- Model and schema version.
- Verification status.

The backend compares the supporting quote against the corresponding page text.

Statuses:

- `verified`: supporting text is found or sufficiently matched.
- `partial`: only part of the claim is supported.
- `unverified`: evidence could not be reliably located.
- `review_required`: human inspection is required.

A verified quote means the statement is present in the document; it does not prove the statement is medically correct.

Distinguish OCR-derived evidence from embedded PDF text. Add bounding-box navigation only when the OCR engine provides reliable coordinates.

### 9.7 Timeline construction

Potential categories:

- Conditions.
- Medication events.
- Allergies/adverse reactions.
- Laboratory tests/results.
- Procedures.
- Admissions/discharge events.
- Radiology reports.
- Follow-up notes.

Sort only when dates are sufficiently known. Place unknown-date events in a separate group. Show date precision, event/document date distinction, source links, and conflicts. Never imply complete history.

---

## 10. Grounded Clinical Summary

The backend must retrieve authorized, evidence-backed facts before asking Gemini to summarize.

```text
User opens patient workspace
             |
             v
       Authenticate user
             |
             v
    Check patient permissions
             |
             v
 Retrieve permitted assertions/events
             |
             v
 Filter by evidence/review status
             |
             v
 Prepare bounded context for Gemini
             |
             v
 Generate structured explanation
             |
             v
 Validate output and assertion references
             |
             v
 Display summary with source links
```

The overview may prioritize:

1. Important documented conditions.
2. Latest known medication status, with uncertainty shown.
3. Recorded allergies/adverse reactions.
4. Comparable laboratory trends with dates and units.
5. Procedures and admissions.
6. Radiology report impressions.
7. Unresolved contradictions.
8. Missing or uncertain information.
9. A statement describing source-document coverage.

Rules:

- Gemini receives only facts retrieved for the authorized patient.
- Every summary statement maps to one or more source assertions.
- Backend validates returned assertion IDs.
- If evidence is insufficient, say so.
- Never fill gaps with medical assumptions.
- Preserve original wording separately from AI explanation.

Example:

**Explanation:** “A 2021 laboratory report documents an HbA1c value of 8.2%.”  
**Evidence:** Synthetic Lab Report 03, page 1, exact supporting quote.

This describes what the document records; it is not a treatment recommendation.

---

## 11. RAG — Future Retrieval Capability

RAG is useful for searching long records, but it does not replace structured reconstruction.

Potential questions:

- “Show all documents mentioning penicillin allergy.”
- “Which reports mention knee surgery?”
- “Find radiology reports from 2022.”
- “Show the source for this medication dosage change.”

### RAG pipeline

```text
Page-level extracted text
          |
          v
Chunking with document/page metadata
          |
          v
Embedding generation
          |
          v
Private pgvector storage
          |
          v
Authorized query
          |
          v
Patient + role + document filters
          |
          v
Hybrid retrieval (vector + keyword)
          |
          v
Relevance checks / reranking
          |
          v
Gemini answer from retrieved passages only
          |
          v
Validated answer with source/page references
```

Rules:

- Every chunk retains patient, document, page, and access metadata.
- Authorization filters apply before content is sent to the LLM.
- Vector similarity does not prove patient identity.
- Retrieval cannot bypass patient-level permissions.
- Answers cite retrieved documents and pages.
- Weak or conflicting retrieval must produce an uncertainty response.
- Do not index real patient information in an unapproved environment.

The Supabase project has pgvector installed, but no embedding table or vector dimension has been selected. Defer that choice until the embedding model and retrieval use case are evaluated.

---

## 12. Logical Data and Provenance Concepts

This section describes concepts, not an approved SQL schema. Database work is paused and any future migrations require separate review.

| Concept | Meaning |
|---|---|
| User | Authenticated platform user |
| Role/permission | What the user may access or perform |
| Patient identity | Patient record or identity candidate |
| Identity link | Reviewed link between records believed to represent one patient |
| Source document | Original uploaded file and metadata |
| Processing job | Tracked processing execution |
| Extracted page | Page-level text and extraction provenance |
| Extraction run | Specific parser/model execution |
| Clinical assertion | A claim extracted from a source |
| Clinical event | Normalized event in the longitudinal history |
| Evidence reference | Link to source document, page, and quote |
| Relationship | Supported link between assertions/events |
| Conflict candidate | Potentially incompatible assertions |
| Review decision | Human decision about identity, evidence, or conflict |
| Audit event | Record of security-relevant activity |
| Document chunk | Text segment for future retrieval |
| Embedding | Vector representation used for semantic search |

### Preserve original and normalized values

Never store only the normalized concept.

Example:

- Original wording: “T2DM.”
- Normalized display: “Type 2 diabetes mellitus.”
- Source: document X, page 2.
- Evidence quote: exact original text.
- Normalization rule/version: recorded.

### Provenance chain

```text
Timeline entry
  -> Clinical event
      -> Clinical assertion(s)
          -> Evidence reference(s)
              -> Source document
                  -> Page number
                      -> Original page text / source file
                          -> Extraction run + model provenance
```

This chain is a core requirement, not optional metadata.

---

## 13. Security, Privacy, and Trust

Clinical data is sensitive. The current prototype must use synthetic records only. The current Supabase Free project configuration is not evidence of healthcare compliance. Do not upload real patient information until legal, contractual, operational, backup, and technical requirements are independently satisfied.

### Trust boundaries

1. Browser/frontend: untrusted client.
2. FastAPI: trusted application boundary after authentication and authorization.
3. Database: private persistence layer.
4. Object storage: private source-document store.
5. External AI provider: separate data-processing boundary.
6. Model output: untrusted until schema validation and evidence verification.

### Authentication and authorization

- Authenticate every protected request.
- Enforce authorization in FastAPI.
- Check access to the specific patient/workspace on every request.
- Do not rely on hidden UI elements for security.
- Do not trust a patient ID supplied by the browser.
- Initially limit patient-facing access to read-only, clinician-reviewed information.
- Apply stronger controls to identity merges and sensitive administrative actions.

### Database access model

Target architecture:

- Clinical data in a private PostgreSQL schema.
- FastAPI is the trusted path to clinical data.
- No direct `anon` or `authenticated` access to private clinical tables.
- Explicit least-privilege grants.
- RLS as defense-in-depth, not the only security control.
- No service-role key in the frontend.
- Backend credentials in protected environment/secret storage.
- Each backend component receives only the minimum required access.

Actual database roles and connection strategy require review against the live Supabase configuration before implementation.

### Storage security

- Private bucket.
- No public clinical-document URLs.
- Short-lived signed access only when appropriate.
- Authorization before issuing access.
- File-signature validation and size limits.
- Safe object keys.
- Audit upload/download/deletion.
- Avoid logging document contents.

### External AI processing

Before sending document content to an external model:

- Use synthetic data in the current prototype.
- Review provider terms and data handling.
- Minimize the content sent.
- Do not send unnecessary identifiers.
- Record provider/model provenance.
- Redact sensitive values from logs.

### Audit requirements

Potential audit events:

- Authentication events.
- Patient workspace access.
- Document upload/download.
- Processing execution.
- Identity match and merge decisions.
- Record review.
- Conflict resolution.
- Permission changes.
- Administrative access.

Audit logs should be protected from ordinary application users. Retention periods require legal and operational review.

### Mandatory human review

- Ambiguous patient identity.
- Conflicting allergy information.
- Conflicting patient identifiers.
- Unclear medication status where chronology is insufficient.
- Unsupported/partially supported extraction.
- Unclear dates that materially affect interpretation.

Human decisions must not delete original evidence.

---

## 14. Processing States and Failure Handling

Suggested job states:

`uploaded` → `queued` → `validating` → `extracting_text` / `ocr_processing` → `clinical_extraction` → `schema_validation` → `evidence_verification` → `reconstruction` → `review_required` or `completed`.

Other terminal states may include `failed` and `cancelled`.

Each stage records:

- Job ID and stage.
- Status.
- Start/end timestamps.
- Retry count.
- Safe error code.
- Parser/model version where relevant.

A failed OCR run must not be represented as successful extraction. Partial processing must show which stages completed. Retries should be idempotent where possible. A new extraction run should be recorded rather than silently overwriting an older run.

| Failure | Safe behavior |
|---|---|
| OCR cannot read page | Mark failed/partial; do not invent text |
| Gemini returns invalid JSON | Reject output; controlled retry |
| Evidence quote not found | Mark unverified/review required |
| Identity uncertain | Do not merge; request review |
| Date missing | Preserve unknown date |
| Allergy records conflict | Preserve both and flag |
| Medication status unclear | Show uncertainty |
| DICOM metadata incomplete | Preserve available metadata; mark association uncertain |
| RAG retrieves weak evidence | Say evidence is insufficient |
| External AI unavailable | Preserve completed deterministic work |
| User lacks permission | Deny without leaking patient existence |
| Job partially fails | Show stage-level status; do not mark complete |

---

## 15. Target API Surface

These are target routes, not a claim that they already exist. Implement only when authentication, authorization, and persistence contracts are ready.

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Application health |
| GET | `/api/v1/me` | Current authenticated user |
| GET | `/api/v1/patients` | List authorized patients |
| POST | `/api/v1/patients` | Register patient identity under policy |
| GET | `/api/v1/patients/{patient_id}` | Patient workspace |
| POST | `/api/v1/patients/{patient_id}/documents` | Upload document |
| GET | `/api/v1/documents/{document_id}` | Document metadata/status |
| GET | `/api/v1/documents/{document_id}/pages/{page_number}` | Authorized page text/evidence |
| POST | `/api/v1/documents/{document_id}/process` | Start/retry processing |
| GET | `/api/v1/patients/{patient_id}/timeline` | Reconstructed timeline |
| GET | `/api/v1/patients/{patient_id}/overview` | Grounded overview |
| GET | `/api/v1/patients/{patient_id}/conflicts` | Review-worthy conflicts |
| POST | `/api/v1/conflicts/{conflict_id}/review` | Human review action |
| GET | `/api/v1/patients/{patient_id}/search` | Search authorized records |
| GET | `/api/v1/audit` | Restricted audit access |

API rules:

- Version routes.
- Use typed request/response schemas.
- Paginate large collections.
- Validate identifiers.
- Apply patient authorization to every patient-scoped operation.
- Return consistent error envelopes.
- Avoid leaking whether an unauthorized patient exists.
- Never expose stack traces, provider secrets, or internal prompts.

---

## 16. Technology Stack and Rationale

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | React + Vite | User interface |
| Styling | Tailwind CSS | UI styling |
| Backend | Python + FastAPI | APIs and orchestration |
| Validation | Pydantic v2 | Typed contracts and model-output validation |
| ASGI server | Uvicorn | API serving |
| Digital PDF | PyMuPDF | Embedded text extraction |
| Scanned OCR | Configurable Hugging Face pretrained model | Text recognition |
| Preprocessing | OpenCV | Optional scan cleanup |
| Clinical language tasks | Gemini API | Structured extraction and bounded explanation |
| Database | Supabase PostgreSQL | Structured persistence |
| Storage | Supabase Storage | Private original files |
| Authentication | Supabase Auth | User authentication |
| Vector retrieval | pgvector | Future semantic search |
| Fuzzy matching | RapidFuzz | Candidate string similarity |
| DICOM | pydicom | Metadata/dataset access |
| Image operations | SimpleITK | Optional volume operations |
| Testing | pytest + HTTPX | Unit/API tests |

Do not add technologies just to make the design appear advanced. Avoid custom OCR training, custom radiology diagnosis, agent frameworks, vector embeddings, message brokers, and microservices until a concrete requirement justifies them. Start as a **modular monolith**.

---

## 17. Recommended Backend Organization

```text
backend/
├── app/
│   ├── main.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── logging.py
│   │   ├── request_context.py
│   │   └── exceptions.py
│   ├── api/v1/
│   │   ├── router.py
│   │   ├── health.py
│   │   ├── patients.py
│   │   ├── documents.py
│   │   ├── timeline.py
│   │   └── conflicts.py
│   ├── schemas/
│   │   ├── common.py
│   │   ├── patient.py
│   │   ├── document.py
│   │   ├── clinical_assertion.py
│   │   ├── clinical_event.py
│   │   └── conflict.py
│   ├── domain/
│   │   ├── entities/
│   │   ├── value_objects/
│   │   ├── enums.py
│   │   └── rules/
│   ├── services/
│   │   ├── document_service.py
│   │   ├── extraction_service.py
│   │   ├── reconstruction_service.py
│   │   ├── timeline_service.py
│   │   └── summary_service.py
│   ├── reconstruction_engine/
│   │   ├── identity_resolver.py
│   │   ├── terminology_normalizer.py
│   │   ├── temporal_reasoner.py
│   │   ├── relationship_mapper.py
│   │   ├── conflict_detector.py
│   │   ├── evidence_verifier.py
│   │   ├── timeline_builder.py
│   │   └── engine.py
│   ├── integrations/
│   │   ├── llm/gemini_client.py
│   │   ├── ocr/base.py
│   │   ├── ocr/huggingface_ocr.py
│   │   ├── pdf/pymupdf_parser.py
│   │   └── imaging/dicom_reader.py
│   └── infrastructure/
│       ├── repositories/
│       └── storage/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── api/
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

Create modules as their responsibilities are implemented. Do not create empty files simply to match the diagram.

---

## 18. Frontend Information Architecture

### Patient workspace
- Patient identity summary and match status.
- Source-document coverage.
- Last processing update.
- Review-required count.

### Clinical overview
- Evidence-backed summary.
- Documented conditions.
- Allergy/adverse reaction panel.
- Medication history snapshot with uncertainty.
- Important tests and results.
- Imaging report summaries.
- Outstanding review flags.

### Longitudinal timeline
Each entry shows event category, date and precision, original/normalized concept, status/context, source document, page, evidence status, and review status.

### Document library
Show uploaded documents, category, source institution, document date, processing status, extraction method, original document, and page-level extracted text.

### Conflict center
Show the concept being compared, both assertions and sources, why it was flagged, date/context differences, optional AI explanation, human review controls, and review history.

### Evidence viewer
From any timeline or summary claim, navigate to original document, relevant page, supporting quote, extracted page text, and verification status.

---

## 19. Synthetic Demonstration Scenario

Use synthetic patient data only.

| Year | Source | Documented information |
|---|---|---|
| 2018 | Hospital A consultation | Type 2 diabetes documented |
| 2019 | Hospital B prescription | Metformin 500 mg twice daily prescribed |
| 2021 | Laboratory report | HbA1c 8.2% recorded |
| 2023 | Hospital C discharge summary | Medication dosage change documented |
| 2024 | Hospital D consultation | Penicillin allergy documented |
| 2025 | Hospital A record | “No known drug allergies” recorded |

Expected behavior:

1. Extract each fact with source document and page.
2. Preserve original wording.
3. Normalize terminology where safe.
4. Keep event date separate from document date.
5. Build a dated timeline.
6. Flag the allergy/NKDA statements as a potential conflict if their context supports comparison.
7. Preserve both statements.
8. Explain why review is required.
9. Ask for clinician review rather than choosing the correct statement.
10. Show the source page for each statement.

This demonstrates reconstruction, temporal reasoning, provenance, and conflict handling without making a clinical decision.

---

## 20. Evaluation Metrics

A strong prototype must demonstrate measurable behavior, not just a polished interface.

### Document processing
- Supported file ingestion success rate.
- PDF extraction success.
- OCR word/character error rate on manually checked synthetic samples.
- Page processing latency.
- Failure rate by file type.

### Clinical extraction
- Event-type precision/recall.
- Correct subject identification.
- Negation detection accuracy.
- Historical/current context accuracy.
- Date extraction accuracy.
- Medication name/dosage extraction accuracy.
- Source page attribution accuracy.

### Reconstruction
- Patient matching precision.
- False-merge rate.
- Timeline date accuracy.
- Terminology normalization accuracy.
- Conflict detection precision.
- Evidence verification success.
- Percentage of displayed assertions with source references.

For identity resolution, prioritize avoiding false merges over maximizing automatic match coverage.

### Grounded summary
- Percentage of statements linked to valid assertion IDs.
- Unsupported statement rate.
- Citation/source correctness.
- Contradiction preservation.
- Human reviewer acceptance rate.

Do not claim clinical accuracy from a small synthetic demonstration. State test-set size and limitations.

---

## 21. Development Roadmap

### Phase 1 — Backend foundation
- FastAPI structure.
- Typed configuration.
- Health endpoint.
- API versioning.
- Error handling.
- Request IDs and safe logging.
- Explicit CORS.
- pytest/HTTPX tests.

**Exit:** Backend starts locally and foundation tests pass.

### Phase 2 — Document ingestion
- File validation.
- Private storage adapter.
- Document metadata contract.
- Processing job state.
- Upload API.
- Synthetic PDF/image fixtures.

**Exit:** A synthetic document can be uploaded and tracked privately.

### Phase 3 — Text extraction
- PyMuPDF digital PDF extraction.
- Evaluate/select Hugging Face OCR model.
- OCR adapter interface.
- Optional OpenCV preprocessing.
- Page-level text and provenance.
- OCR evaluation set.

**Exit:** Supported synthetic documents produce page-level text with provenance and measured quality.

### Phase 4 — Clinical extraction
- Versioned Pydantic assertion schema.
- Gemini integration.
- Structured extraction prompts.
- Negation/subject/temporality/uncertainty handling.
- Schema validation.
- Evidence quote verification.
- Prompt-injection tests.

**Exit:** Synthetic documents produce validated, source-linked assertions.

### Phase 5 — Reconstruction Engine
Implement and test independently:
1. Identity resolver.
2. Terminology normalizer.
3. Temporal reasoner.
4. Relationship mapper.
5. Conflict detector.
6. Evidence verifier.
7. Timeline builder.
8. Orchestrator.

**Exit:** A synthetic multi-document case reconstructs into a timeline while preserving uncertainty and conflicts.

### Phase 6 — Persistence and security
- Review and approve database design.
- Review SQL and security before migrations.
- Configure private schema and least-privilege access.
- Configure private storage policies.
- Add authorization and audit tests.
- Validate patient-level isolation.

**Exit:** Integration/security tests pass in a synthetic non-production environment.

### Phase 7 — Overview and frontend
- Patient workspace.
- Timeline.
- Evidence viewer.
- Conflict center.
- Processing status.
- Grounded explanation.
- Role-aware views.

**Exit:** A clinician can navigate from overview to source evidence.

### Phase 8 — RAG
- Select embedding model.
- Define chunking.
- Store document/page metadata with chunks.
- Configure pgvector.
- Implement hybrid retrieval.
- Apply authorization before LLM context construction.
- Evaluate grounded retrieval.

**Exit:** Queries return relevant, authorized passages with correct source references.

### Phase 9 — Hardening and demo
- End-to-end tests.
- Security review.
- Failure-path testing.
- Latency measurements.
- Synthetic demo dataset.
- Demo script.
- Known-limitations statement.

**Exit:** Repeatable, measurable demonstration with honest limitations.

---

## 22. Eight-Hour Hackathon MVP

Do not attempt to complete the entire target architecture in eight hours.

Recommended vertical slice:

1. Upload a small set of synthetic PDFs.
2. Extract digital PDF text with PyMuPDF.
3. Route scanned pages through one selected pretrained Hugging Face OCR model if setup and evaluation time permit.
4. Send extracted text to Gemini for structured assertions.
5. Validate JSON with Pydantic.
6. Verify supporting quotes against page text.
7. Run basic deterministic date normalization and conflict rules.
8. Build a patient timeline.
9. Show one potential contradiction with both source references.
10. Generate a short grounded overview from only the retrieved synthetic assertions.

If OCR setup becomes a bottleneck, use prepared synthetic OCR output to demonstrate the adapter, clearly labeling it as prepared input. Do not claim live OCR inference if it was not run.

Do not attempt raw MRI diagnosis, full hospital interoperability, production-grade identity matching, or complete RAG during the eight-hour build unless the core vertical slice is already stable.

---

## 23. Current Architecture Decisions

| Decision | Current position |
|---|---|
| Product | Evidence-driven longitudinal clinical history reconstruction |
| Backend | Python + FastAPI |
| Frontend | React + Vite |
| Clinical extraction/explanation | Gemini with bounded responsibilities |
| OCR | Pretrained Hugging Face model; exact model pending evaluation |
| Digital PDF | PyMuPDF |
| Preprocessing | OpenCV optional |
| Validation | Pydantic v2 |
| Database | Supabase PostgreSQL; implementation currently paused |
| Storage | Private Supabase Storage target |
| Auth | Supabase Auth target |
| Vector search | pgvector installed; embedding model/table deferred |
| Identity matching | Rules + RapidFuzz support; human review for ambiguity |
| DICOM | pydicom |
| Image operations | SimpleITK optional |
| Real patient data | Not permitted in current prototype |
| Raw scan diagnosis | Not part of core MVP |
| Automatic conflict resolution | Not permitted |
| Automatic uncertain identity merge | Not permitted |

---

## 24. Immediate Implementation Step

Database work is paused. Start with the backend foundation only:

- Inspect the existing `C:\EpochZero` repository.
- Create the FastAPI backend structure.
- Add typed configuration.
- Add `/api/v1/health`.
- Add standard error handling.
- Add request IDs and safe logging.
- Configure explicit CORS.
- Add automated tests.
- Document setup, run, and test commands.

Do not connect Gemini, OCR, DICOM, RAG, or Supabase tables in this first backend phase. Keep the foundation runnable without external credentials.

---

## 25. Glossary

| Term | Meaning |
|---|---|
| Clinical assertion | A statement extracted from a source, such as a condition, medication, allergy, or result |
| Clinical event | Structured representation of something documented as occurring |
| Provenance | Information showing where a fact came from and how it was processed |
| Evidence reference | Link to source document, page, and supporting text |
| Temporal reasoning | Handling event dates, document dates, partial dates, and chronology |
| Identity resolution | Determining whether records refer to the same patient |
| Terminology normalization | Mapping different wording to a consistent concept while preserving original wording |
| Conflict candidate | Assertions that may be inconsistent and require review |
| RAG | Retrieval-Augmented Generation: retrieve source passages before generating an answer |
| DICOM | Standard for storing and exchanging medical imaging data |
| NIfTI | File format commonly used for neuroimaging volumes |
| OCR | Optical Character Recognition: converting text in images into machine-readable text |
| RLS | Row-Level Security: database policies restricting row access |
| pgvector | PostgreSQL extension for vector similarity search |

---

## 26. Final Product Principle

CLINEXUS must never optimize for a confident-looking answer at the cost of traceability.

It must be able to say:

- “This is documented.”
- “This is supported by this page.”
- “This date is approximate.”
- “These two records disagree.”
- “The identity match is uncertain.”
- “The available documents do not establish this.”
- “A clinician needs to review this.”

**The platform's value is not that it pretends to know everything. Its value is that it organizes what the records actually say, shows where each statement came from, and makes uncertainty visible.**
