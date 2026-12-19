-- =============================================================================
-- CLINEXUS - Phase 4: private storage bucket `clinical-documents`
--
-- * PRIVATE (public = false). No public URLs.
-- * Creates NO storage.objects policies on purpose. storage.objects has RLS
--   enabled by Supabase, so with zero policies the publishable/anon key and
--   signed-in users get NO access; only the trusted backend (secret key) can
--   read or write. Patient-scoped policies need the profile and patient-access
--   tables, which come in the schema phase (see docs/INFRASTRUCTURE_REPORT.md section 8).
-- * ON CONFLICT DO NOTHING: an existing bucket is never overwritten. If the
--   verification query shows public = true on an existing bucket, STOP and review.
--
-- allowed_mime_types checks the Content-Type the uploader declares; it is NOT
-- content inspection. The backend must still validate file signatures.
-- NIfTI (.nii / .nii.gz) has no registered MIME type, so it is left out until
-- the backend picks a content type (see the report, section 8).
-- file_size_limit is left NULL (project global limit) until the plan and
-- DICOM sizes are confirmed.
-- =============================================================================

insert into storage.buckets (id, name, public, allowed_mime_types)
values (
  'clinical-documents',
  'clinical-documents',
  false,
  array[
    'application/pdf',
    'image/png',
    'image/jpeg',
    'image/tiff',
    'application/dicom',
    'application/json'     -- extracted/ structured outputs
  ]
)
on conflict (id) do nothing;

-- Verification (run after applying):
-- select id, public, file_size_limit, allowed_mime_types
--   from storage.buckets where id = 'clinical-documents';          -- expect public = false
--
-- select policyname, cmd, roles from pg_policies
--  where schemaname = 'storage' and tablename = 'objects'
--    and (qual ilike '%clinical-documents%' or with_check ilike '%clinical-documents%');  -- expect 0 rows
