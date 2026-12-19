-- =============================================================================
-- CLINEXUS ROLLBACK of migrations 20261219100000 .. 20261219101600
--
-- DESTRUCTIVE. NOT A MIGRATION (outside supabase/migrations/). Run ONLY with
-- explicit approval, ONLY before any data exists. It refuses to run if any
-- clinical or audit table holds a row.
-- It does NOT remove pgvector, pg_trgm, or the clinical-documents bucket (it
-- only restores the bucket's original MIME list), and it never touches auth or
-- other projects.
-- After running it: `supabase migration repair --status reverted <versions>`.
-- =============================================================================
begin;

do $$
declare
  r record;
  n bigint;
begin
  for r in
    select n.nspname, c.relname
      from pg_class c join pg_namespace n on n.oid = c.relnamespace
     where n.nspname in ('clinical','audit') and c.relkind in ('r','p')
  loop
    execute format('select count(*) from %I.%I', r.nspname, r.relname) into n;
    if n > 0 then
      raise exception 'ROLLBACK REFUSED: %.% contains % rows', r.nspname, r.relname, n;
    end if;
  end loop;
end
$$;

drop schema if exists clinical cascade;
drop schema if exists audit cascade;

update storage.buckets
   set allowed_mime_types = array['application/pdf','image/png','image/jpeg','image/tiff','application/dicom','application/json']
 where id = 'clinical-documents';

-- roles own nothing after the schemas are gone. Drop their remaining privileges and settings.
do $$
declare r text;
begin
  foreach r in array array['clinexus_api','clinexus_worker','clinexus_identity','clinexus_auditor'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('drop owned by %I', r);
      execute format('drop role %I', r);
    end if;
  end loop;
end
$$;

commit;
