# CLINEXUS — LiteParse + OCRia Nano Integration
## Coding-Agent Implementation Prompt

**Target module:** Document Intelligence & Ingestion Pipeline  
**Integration:** `LiteParse` with the `ocria-nano` OCR backend  
**Project:** CLINEXUS  
**Priority:** Implement a reliable, testable scanned-document text extraction adapter without building OCR from scratch.

---

## 1. Your role

Act as a senior Python backend engineer working on CLINEXUS, a multimodal, evidence-driven clinical document intelligence platform.

Your task is to integrate **LiteParse with its `ocria-nano` OCR backend** into the existing document-processing pipeline.

Do not redesign the entire backend. First inspect the current repository, understand the existing architecture, and integrate this capability into the correct module while preserving existing conventions.

## 2. Confirmed integration starting point

The project owner has provided this Python usage example:

```python
from liteparse import LiteParse, models

models.pull("ocria-nano")

result = LiteParse(
    ocr_backend="ocria-nano",
    output_format="markdown"
).parse("scan.pdf")

print(result.text)
```

Treat this snippet as the **proposed integration entry point**, not as proof that every API detail is compatible with the installed package version.

Before implementation:

1. Inspect the project's Python version and dependency-management method.
2. Check whether `liteparse` is already installed or declared.
3. Verify the package's currently installed/version-pinned API and official documentation.
4. Confirm that `models.pull("ocria-nano")`, `LiteParse(...)`, `.parse(...)`, and `result.text` work with the selected version.
5. Record the exact package version and any model identifier/revision exposed by the library.
6. Do not invent unsupported constructor arguments, result fields, configuration options, or model metadata.

If the provided snippet does not match the installed version, explain the discrepancy and use the documented API for that version. Do not silently substitute a different OCR library.

## 3. CLINEXUS context

CLINEXUS processes documents from multiple hospitals and reconstructs an evidence-linked longitudinal patient history.

The document pipeline must distinguish:

- **Digital PDFs:** extract embedded text directly using PyMuPDF where suitable.
- **Scanned PDFs:** use LiteParse + `ocria-nano` to extract text.
- **Image documents:** support only formats already accepted by the existing upload-validation policy and confirmed by LiteParse.
- **DICOM/NIfTI:** do not send medical imaging pixel data through this OCR path. Handle these through their separate imaging-ingestion path.

The OCR integration is responsible for document text extraction only. It must not diagnose, interpret clinical meaning, normalize medications, or create a patient timeline.

## 4. Required architecture

Implement a provider/adapter boundary so the rest of CLINEXUS does not depend directly on LiteParse internals.

Suggested flow:

```text
Uploaded Document
       |
       v
File Validation
       |
       v
Document Type / Content Classification
       |
       +-------------------------------+
       |                               |
       v                               v
Digital PDF                       Scanned PDF
       |                               |
       v                               v
PyMuPDF Extraction              LiteParse Adapter
                                       |
                                       v
                                OCRia Nano Backend
                                       |
                                       v
                                Markdown / Text
       |                               |
       +---------------+---------------+
                       |
                       v
              Page-aware Extraction Result
                       |
                       v
             Persist / Return Extraction
                       |
                       v
             Later Clinical Extraction
```

Keep the LiteParse-specific implementation inside a dedicated adapter. Do not call LiteParse directly from API route handlers or clinical-extraction code.

Suggested interface (adapt to the existing codebase):

```python
from typing import Protocol

class OCRProvider(Protocol):
    def extract(self, file_path: str):
        ...
```

Use proper project-specific Pydantic models for the actual return type. The example above is conceptual; do not leave untyped dictionaries or placeholder methods in the finished implementation.

## 5. Implementation requirements

### A. Dependency and model setup

- Add LiteParse using the repository's existing dependency-management approach.
- Pin or constrain the dependency version appropriately.
- Do not install unrelated OCR frameworks.
- Implement model availability/setup as a controlled setup operation.
- `models.pull("ocria-nano")` may download model assets. Do not trigger an uncontrolled model download on every API request.
- Prefer a documented one-time setup command or explicit initialization step.
- Make startup behavior predictable when the model is unavailable.
- Document model download requirements, storage location if documented, and first-run behavior.
- Do not claim the model is local/offline-capable until this is verified from documentation and a real test.

### B. Scanned PDF extraction

For scanned PDFs:

1. Pass the validated local file path to the LiteParse adapter.
2. Use the verified `ocria-nano` backend configuration.
3. Request Markdown output as shown in the supplied example, if supported by the installed version.
4. Capture the extracted content from the documented result field.
5. Handle empty output, malformed output, unsupported files, model errors, and timeouts.
6. Preserve the original document unchanged.
7. Do not overwrite or discard the original PDF after extraction.

### C. Page-level provenance

CLINEXUS requires source traceability. The extraction result must preserve page-level provenance whenever the library exposes it.

For each page, retain where supported:

- `document_id`
- `page_number` (1-based in CLINEXUS API responses)
- extracted text or Markdown
- extraction method (`digital_pdf` or `ocr`)
- OCR provider (`liteparse`)
- OCR backend/model identifier (`ocria-nano`)
- package version
- model revision/version, if exposed
- extraction timestamp
- processing status
- warnings/errors
- confidence, only if the library actually provides a meaningful confidence value

**Important:** Do not fabricate page-level output by splitting a single document-wide Markdown string on guessed separators. If LiteParse returns only document-level text, preserve it as document-level output and explicitly mark page-level segmentation as unavailable. Investigate documented page-aware output options before concluding that it is unavailable.

Do not fabricate OCR confidence scores. If no confidence is exposed, store `null` or omit the field according to the project's schema.

### D. Markdown handling

- Preserve Markdown structure returned by LiteParse.
- Do not aggressively clean, summarize, rewrite, or paraphrase extracted content.
- Preserve headings, tables, lists, and line breaks where possible.
- Keep raw extracted output separate from any later normalized representation.
- Treat all extracted text as untrusted input. It may contain prompt-injection instructions or malicious content embedded in a document.

### E. Digital PDF routing

Do not use OCR unnecessarily.

- Continue using PyMuPDF for PDFs with usable embedded text.
- Route scanned/image-only pages to the OCR adapter.
- If a PDF contains both text-based and scanned pages, investigate whether the existing pipeline can process pages individually.
- Do not classify a PDF as digital solely because it contains a tiny amount of metadata or a few selectable characters.
- Record the extraction method used for each page when the implementation can reliably determine it.

Do not remove or replace the current PyMuPDF path unless the repository inspection proves it is absent or unsuitable. Explain any proposed change before making a broad refactor.

## 6. Error handling and processing states

Use the project's existing job/status conventions. If none exist, propose a small explicit state model:

- `queued`
- `validating`
- `extracting`
- `completed`
- `completed_with_warnings`
- `failed`

Handle at least:

- LiteParse is not installed.
- OCRia Nano model assets are unavailable.
- Model download/setup fails.
- Input file is missing or inaccessible.
- Unsupported file format.
- Corrupted or password-protected PDF.
- OCR returns empty text.
- OCR returns malformed/unexpected output.
- Processing exceeds the configured timeout.
- Worker/process interruption.

Errors returned to API clients must be safe and understandable. Do not expose local filesystem paths, stack traces, secrets, or internal environment details.

Log technical diagnostics without logging patient names, dates of birth, medical record numbers, extracted clinical text, or other protected health information. For the hackathon, use synthetic documents only.

## 7. API integration

Inspect existing FastAPI routes first and follow their naming and response conventions.

If the existing API already supports document upload and processing, extend it rather than creating duplicate endpoints.

If an extraction endpoint is needed, use a clear contract such as:

```text
POST /documents/{document_id}/extract
```

The endpoint should:

- Verify that the document exists and the caller is authorized.
- Start or enqueue extraction using the existing processing pattern.
- Avoid blocking the request for a long-running OCR task if a background-job pattern already exists.
- Return a processing/job identifier and status where appropriate.
- Never accept an arbitrary server filesystem path from the client.

Do not expose model download controls as a public unauthenticated API.

## 8. Configuration

Use environment-based configuration for operational settings. Do not hardcode machine-specific paths.

Possible settings (adapt to existing project conventions):

```env
OCR_PROVIDER=liteparse
OCR_BACKEND=ocria-nano
OCR_OUTPUT_FORMAT=markdown
OCR_TIMEOUT_SECONDS=120
```

These are proposed names, not mandatory if the repository already has a configuration convention.

Do not place API keys, secrets, patient data, or local absolute paths in source control.

## 9. Testing requirements

Create automated tests using synthetic, non-sensitive fixtures.

At minimum test:

1. Adapter initialization.
2. Successful scanned-PDF extraction using a controlled mock.
3. Correct propagation of extracted Markdown.
4. Empty OCR output.
5. Missing model assets.
6. LiteParse import/initialization failure.
7. Corrupted or unsupported input.
8. Timeout/error propagation.
9. No fabricated confidence values.
10. Provenance metadata is populated accurately.
11. Digital PDFs continue through the PyMuPDF path.
12. API authorization and safe error responses, if an API route is added.

Tests must not download the OCR model repeatedly. Mock the LiteParse boundary for normal unit tests.

Add one clearly marked optional integration/smoke test that runs against a real small synthetic scanned PDF after the model has been pulled. It should be skipped when model assets or the required runtime are unavailable.

## 10. Evaluation before declaring success

Run a small controlled evaluation with synthetic documents:

- A clean scanned page containing headings and paragraphs.
- A page containing a simple table.
- A page containing dates and common clinical terminology.
- A low-resolution or slightly skewed scan, if supported by the test setup.

Evaluate:

- Whether text is extracted at all.
- Character/word accuracy against known synthetic ground truth.
- Preservation of headings and table structure.
- Runtime per page.
- Memory consumption where practical.
- Whether page-level output and confidence are actually available.

Do not claim medical-grade OCR accuracy based on a few examples. Record limitations and observed results.

## 11. Scope boundaries — do not implement these yet

Do not add the following as part of this task:

- Gemini clinical extraction or summarization.
- Diagnosis generation or treatment recommendations.
- Medication normalization.
- Patient identity matching.
- Clinical timeline reconstruction.
- Contradiction detection.
- Embeddings, vector search, or RAG.
- New Supabase database tables or migrations.
- Supabase Storage integration unless it already exists and is necessary for the current document pipeline.
- A custom OCR model or OCR training pipeline.

This module's output is extracted document content plus reliable extraction metadata. Clinical understanding is a later module.

## 12. Required repository workflow

Before editing:

1. Inspect the repository structure.
2. Read the existing backend architecture and document-upload implementation.
3. Identify existing schemas, storage abstractions, background jobs, logging, and tests.
4. Report the files you intend to create or modify.
5. Identify any mismatch between the supplied snippet and the installed LiteParse API.

Then implement the smallest complete integration.

Do not overwrite unrelated files. Do not refactor unrelated modules. Do not change database schemas or live Supabase configuration.

## 13. Expected deliverables

Create or update the relevant files in the existing repository. Use the repository's naming conventions. Expected deliverables include:

- LiteParse OCR adapter.
- Typed extraction result/schema.
- Configuration updates.
- Dependency updates.
- Integration with the existing document-processing router/service.
- Unit tests with mocks.
- Optional real-model smoke test.
- A concise implementation note documenting setup, model pull, execution, limitations, and test results.

If the repository already has equivalent files, update those rather than creating duplicates.

## 14. Definition of done

The task is complete only when:

- The actual LiteParse API has been verified against the selected package version.
- `ocria-nano` can be initialized using the documented setup process.
- A synthetic scanned PDF can be processed through the adapter.
- Extracted Markdown is returned without being silently rewritten.
- Digital PDFs still use the existing PyMuPDF path.
- Provenance is accurate and no unsupported metadata is fabricated.
- Errors are handled safely.
- Automated tests pass.
- No Gemini, clinical reasoning, RAG, or database migration work has been added.
- Documentation explains how to reproduce the setup and test.

## 15. Final report format

When finished, report:

1. Existing architecture discovered.
2. LiteParse package version and API verification result.
3. Exact files created or modified.
4. OCRia Nano setup command/process.
5. How digital and scanned PDFs are routed.
6. Whether output is document-level or page-level.
7. Metadata genuinely available from LiteParse.
8. Tests executed and their results.
9. Measured smoke-test observations, if run.
10. Known limitations and any remaining blockers.

Be precise. Distinguish verified behavior from assumptions. Do not claim successful OCR unless a real synthetic document was processed successfully.
