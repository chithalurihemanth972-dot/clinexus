# CLINEXUS: RAG Readiness

**Status:** DESIGN ONLY. **No RAG table is created in the upcoming schema implementation.** No embedding model or vector dimension has been chosen, and no embeddings are generated. This document describes how the approved schema accommodates RAG later, and what must be decided first.

References: the [pgvector README](https://github.com/pgvector/pgvector) (HNSW limits; storing mixed dimensions in one column and indexing them with expression and partial indexes; iterative index scans since 0.8.0) and the [Supabase vector indexes guide](https://supabase.com/docs/guides/ai/vector-indexes).

---

## 1. What the core schema already provides for RAG

| RAG need | Already in the core schema |
|---|---|
| Patient-scoped retrieval | `patient_id` on every document-derived table, composite FKs, and RLS keyed on `patient_id` |
| Document-level references | `documents` (type, date, hospital, immutable original) |
| Page-level references | `document_pages(document_id, page_number)` with `page_text` and `text_version` |
| Exact citation spans | `char_start`/`char_end` against a versioned page text. The same model as `evidence`. |
| Keyword search | `document_pages.text_tsv` (generated `tsvector` + GIN) |
| Provenance | `extraction_runs` (pipeline, provider, model, version) |
| Separation of generated text | `ai_explanations` (`explanation_type = 'question_answer'`) + `ai_explanation_events` |
| Vector capability | `vector 0.8.2` installed in `extensions`. `hnsw` and `ivfflat` verified. |

## 2. Future tables (proposed design, not created)

### 2.1 `clinical.embedding_models`: configurable dimensions

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| provider, model_name, model_version | text | `UNIQUE (provider, model_name, model_version)` |
| dimensions | integer | `CHECK (dimensions BETWEEN 1 AND 16000)`. **Set when the model is chosen. Nothing is hard-coded in the schema.** |
| storage_type | text | `vector` \| `halfvec` (`halfvec` is needed for indexed models with > 2,000 dimensions) |
| distance_metric | text | `cosine` \| `inner_product` \| `l2` |
| is_normalized | boolean | whether vectors are unit-normalised (inner product is then equivalent to cosine) |
| max_input_tokens | integer | |
| hosting | text | `self_hosted` \| `external_api`. This decides whether PHI leaves the platform (§6). |
| status | text | `candidate` \| `active` \| `retired`. At most one `active` model (partial unique index). |
| UNIQUE (id, dimensions) | | the composite-FK target used below |

### 2.2 `clinical.document_chunks`: retrieval units with page-exact provenance

| Column | Type | Notes |
|---|---|---|
| id | uuid PK, `UNIQUE (id, patient_id)` | |
| patient_id | uuid | composite FK `(document_id, patient_id) → documents` |
| document_id | uuid | |
| page_number | integer | FK `(document_id, page_number) → document_pages` |
| char_start, char_end | integer | span in the page's `page_text` |
| text_version | integer | the page OCR version the span refers to |
| chunk_index | integer | order within the document. `UNIQUE (document_id, chunking_version, chunk_index)`. |
| section_name | text | e.g. `findings`, `impression`, `medications` (section-aware chunking) |
| chunk_text | text | an exact copy of the span (fast reads, and lets quotes be checked) |
| token_count | integer | |
| chunking_version | text | strategy and parameters version |
| text_tsv | tsvector | generated. The text-search configuration is decision R5. |
| record_status | text | `active` \| `stale` (stale after re-OCR or re-chunking) |
| created_at | timestamptz | |

**Decision built into the design: chunks never cross a page boundary.** Every retrieved chunk then cites exactly one page and span. That suits clinical evidence, where a reviewer opens the page. Context that spans pages is recovered at query time by also fetching neighbouring chunks (`chunk_index ± 1`). The trade-off is that a section split across two pages becomes two chunks, which neighbour expansion handles.

### 2.3 `clinical.document_embeddings`: one row per (chunk, model)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| chunk_id, patient_id | uuid | composite FK `(chunk_id, patient_id) → document_chunks(id, patient_id)` |
| embedding_model_id | uuid | |
| dimensions | integer | composite FK `(embedding_model_id, dimensions) → embedding_models(id, dimensions)` |
| embedding | `extensions.vector` (**no fixed dimension**), or `halfvec` | `CHECK (vector_dims(embedding) = dimensions)` |
| embedding_run_id | uuid | FK `extraction_runs` (`run_type` will gain `embedding`) |
| created_at | timestamptz | |
| | | `UNIQUE (chunk_id, embedding_model_id)` |

**How dimensions stay configurable:** the column is untyped `vector`. Each row's length is tied to its model's declared `dimensions` through the composite FK plus the CHECK. pgvector allows mixed dimensions in one column. Indexes are built per model with **expression and partial indexes**, for example (illustrative values only):

```sql
-- ONLY if an ANN index is ever needed (see §3); D and <model_uuid> come from embedding_models
create index document_embeddings_<model>_hnsw
  on clinical.document_embeddings
  using hnsw ((embedding::extensions.vector(D)) extensions.vector_cosine_ops)
  where embedding_model_id = '<model_uuid>';
-- queries must use the identical cast and predicate for the planner to choose this index
```

Changing the model later means inserting the new model, embedding in the background, switching `active`, and retiring the old model. No `ALTER COLUMN` and no downtime.

*Alternative (decide in the RAG phase):* one typed table per model (`document_embeddings_<model>` with `vector(D)`). It is simpler to index, but every model change needs a migration.

## 3. Patient-scoped retrieval: exact search first, ANN later

CLINEXUS retrieval is **always inside one patient**, and cross-patient search is not a supported feature. A patient's corpus is small. For example, 60 documents × 8 pages × 5 chunks ≈ 2,400 chunks.

| Approach | Recall | Latency at about 2–5k vectors | Notes |
|---|---|---|---|
| **Exact KNN** over that patient's rows, using a B-tree on `(patient_id, embedding_model_id)` | **100%** | low (milliseconds to tens of ms, to be benchmarked) | No index tuning. Matches the RLS predicate. **Recommended starting point.** |
| Global HNSW plus a patient filter | < 100% | low | Post-filtering a global graph down to one patient wastes work and can return too few rows. pgvector 0.8 iterative scans (`hnsw.iterative_scan`) reduce but do not remove this. |
| Per-patient partitions plus HNSW | high | low | Only if individual patients reach tens of thousands of chunks |

An ANN index is added only if benchmarks show exact search is too slow for the largest patients. HNSW limits per pgvector: `vector` ≤ 2,000 dimensions, `halfvec` ≤ 4,000.

## 4. Hybrid retrieval (vector + keyword)

The proposed function `clinical.search_patient_chunks(p_patient_id, p_query_text, p_query_embedding, p_model_id, p_match_count, p_filters)` is `SECURITY INVOKER`, so the caller's RLS applies:

1. **Keyword leg:** `text_tsv @@ websearch_to_tsquery(cfg, p_query_text)` ranked by `ts_rank_cd`, keeping the top *k*. This matters for exact clinical tokens such as drug names, lab codes, "HbA1c" and "L4-L5".
2. **Vector leg:** `ORDER BY embedding <=> p_query_embedding`, top *k*, over the patient's active-model rows.
3. **Fusion:** Reciprocal Rank Fusion, `score = Σ 1/(60 + rank_i)`. Rank-based fusion needs no tuning between incompatible score scales.
4. **Filters:** `document_type`, `document_date` range, `hospital_id`, an explicit document list, `section_name`, and `record_status = 'active'`.
5. **Returns:** `chunk_id, document_id, page_number, char_start, char_end, text_version, section_name, document_date, document_type, fused_score`. That is everything needed for a page-level citation.

`p_patient_id` must also be covered by the caller's grant (RLS). A mismatched patient ID returns zero rows instead of an error that would leak information.

## 5. Evidence-grounded answers

- A generated answer is stored as `ai_explanations(explanation_type='question_answer')`. Citations go in a future `clinical.ai_explanation_citations(explanation_id, chunk_id, patient_id, document_id, page_number, char_start, char_end, quote, quote_match_status)`.
- **Quote checking:** each cited quote is matched against `chunk_text` (exact substring, or normalised fuzzy matching) before display, the same correspondence check used for `evidence`. An unmatched citation is dropped or flagged, never shown as support.
- When retrieval finds no supporting chunks, the answer is "not found in the available records", not a guess.
- RAG answers never write to `clinical_events`, `conflicts` or `evidence`.

## 6. Security of RAG data

- Chunks and embeddings are **PHI** (chunk text is clinical text, and embeddings can partially reveal their input). They live in `clinical` with the same composite FKs, grants (worker writes, API reads), RLS policies and audit as everything else.
- **Sending PHI to an external embedding or LLM API is a compliance decision (R1).** It needs a provider agreement (BAA or DPA), data-residency review and zero-retention terms. A self-hosted embedding model avoids this.
- Query embeddings and query text are not stored, apart from audit metadata (counts and IDs).

## 7. Lifecycle and staleness

| Trigger | Effect |
|---|---|
| Re-OCR of a page (`text_version` changes) | Chunks on that page become `stale`. Re-chunk and re-embed in the background. Stale chunks are excluded from retrieval. |
| New chunking strategy | New `chunking_version` rows. The old version stays until cut-over, then is deleted by the owner-run purge job. |
| New embedding model | New `embedding_models` row as `candidate`, backfill, evaluate, mark `active`, retire the old one, drop its embeddings and index |
| Document soft-deleted | Its chunks and embeddings are excluded immediately and purged together with the document |
| Patient merge | `patient_id` is re-pointed by `clinexus_identity`, exactly like other document-derived rows |

## 8. Decisions required before the RAG implementation phase

| # | Decision | Notes |
|---|---|---|
| R1 | Embedding hosting: self-hosted vs external API | PHI egress, BAA/DPA, residency (Mumbai) |
| R2 | Embedding model | Medical-domain quality. Multilingual if records include Indian languages. Maximum input length. |
| R3 | Dimensions and storage type | Follows from R2. `halfvec` if > 2,000 dimensions and an index is ever needed. |
| R4 | Chunking strategy | Section-aware, page-bounded, target tokens and overlap |
| R5 | Text-search configuration | `english` (stemming) vs `simple` (exact tokens for codes and abbreviations), or both columns |
| R6 | Retrieval evaluation set | Labelled question → page pairs per document type. Recall@k and citation-accuracy targets. |
| R7 | ANN index or not | Only after benchmarking exact search on realistic per-patient sizes |
