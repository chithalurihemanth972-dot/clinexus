-- =============================================================================
-- CLINEXUS M17: allow NIfTI uploads in the private clinical-documents bucket (O5)
--
-- SECURITY-SENSITIVE (Storage configuration). Review points:
--   * Adds 'application/octet-stream' (.nii) and 'application/gzip' (.nii.gz).
--     Storage only checks the Content-Type the client declares, and
--     application/octet-stream is generic. Mitigations, all required:
--       1. Uploads happen ONLY through backend-issued signed upload URLs for a
--          path the backend chose ({ingest_patient_id}/{document_id}/original/{uuid}.nii[.gz]).
--          There are still ZERO storage.objects policies.
--       2. clinical.documents CHECKs only allow these MIME types with
--          document_type = 'nifti' and the matching extension.
--       3. The worker validates the file signature (NIfTI-1: sizeof_hdr = 348 with
--          magic 'n+1'/'ni1'; NIfTI-2: sizeof_hdr = 540 with magic 'n+2'/'ni2';
--          gzip: 1f 8b, then the decompressed header) before processing.
--          A file that fails is set to processing_status = 'quarantined'.
--   * file_size_limit stays NULL, so the bucket inherits the project's global
--     upload limit. Verified 2026-12-19 (supabase.com/docs/guides/storage/uploads/file-limits):
--     Free plan = 50 MB global limit, and a bucket limit cannot exceed the
--     global limit. No other value is invented here. Choose an explicit
--     limit after the plan decision (G0). Large DICOM/NIfTI studies over 50 MB
--     will be rejected on the Free plan.
--   * Does not change `public` (stays false) or any other bucket.
-- Idempotent.
-- =============================================================================

update storage.buckets
   set allowed_mime_types = array[
         'application/pdf','image/png','image/jpeg','image/tiff','application/dicom','application/json',
         'application/octet-stream','application/gzip']
 where id = 'clinical-documents'
   and public = false;

do $$
begin
  if not exists (select 1 from storage.buckets
                  where id = 'clinical-documents' and public = false
                    and 'application/gzip' = any(allowed_mime_types)
                    and 'application/octet-stream' = any(allowed_mime_types)) then
    raise exception 'clinical-documents bucket missing, public, or not updated';
  end if;
end
$$;
