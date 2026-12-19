-- =============================================================================
-- CLINEXUS - Phase 6: clear Security Advisor warnings on public.rls_auto_enable()
--
-- rls_auto_enable() is the Supabase-managed SECURITY DEFINER event-trigger
-- function behind "Enable RLS on new tables automatically" (event trigger
-- `ensure_rls`). By default anon/authenticated had EXECUTE on it, which the
-- Security Advisor flags. Postgres checks EXECUTE only when the trigger is
-- created, not when it fires, so revoking it does not disable auto-RLS.
-- Applied and verified 2026-12-19: auto-RLS probe still returned rls_enabled=t,
-- and the Security Advisor went from 2 warnings to 0.
-- =============================================================================

revoke execute on function public.rls_auto_enable() from public, anon, authenticated;
