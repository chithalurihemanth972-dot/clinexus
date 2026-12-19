-- =============================================================================
-- CLINEXUS M02: pg_trgm for fuzzy patient-name matching (decision O4)
-- Installed in the `extensions` schema (Supabase convention, Security Advisor clean).
-- Used only by the GIN index on clinical.patients.full_name_search and by
-- clinexus_identity duplicate searches (similarity / % operator).
-- Idempotent.
-- =============================================================================

create extension if not exists pg_trgm with schema extensions;
