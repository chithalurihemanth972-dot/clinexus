-- =============================================================================
-- CLINEXUS - Phase 3: enable pgvector
-- Non-destructive and idempotent. Creates NO tables, columns or indexes:
-- the embedding model and vector dimensions are not decided yet.
--
-- Pre-check (run 00_inspect_environment.sql query 3 first):
--   * If `vector` is already installed in `public`, this is a no-op. Do NOT move it
--     without approval: ALTER EXTENSION ... SET SCHEMA is a security-sensitive change.
-- =============================================================================

create extension if not exists vector with schema extensions;

-- Verification (run after applying):
-- select e.extversion, n.nspname as schema
--   from pg_extension e join pg_namespace n on n.oid = e.extnamespace
--  where e.extname = 'vector';
--
-- select '[1,2,3]'::extensions.vector <=> '[1,2,4]'::extensions.vector as cosine_distance;
--
-- select amname from pg_am where amname in ('hnsw', 'ivfflat');  -- expect both
