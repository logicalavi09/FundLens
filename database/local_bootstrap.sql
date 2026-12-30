-- ============================================================================
-- Local development bootstrap – minimal stand-in for Supabase's `auth` schema.
-- Run this BEFORE schema.sql on a plain PostgreSQL instance.
-- Never run this on Supabase: it already provides the real auth schema.
-- ============================================================================
-- Minimal stand-ins for Supabase's built-in roles (plain PostgreSQL does not have them).
do $$
begin
  if not exists (select from pg_roles where rolname = 'anon') then
    create role anon nologin noinherit;
  end if;
  if not exists (select from pg_roles where rolname = 'authenticated') then
    create role authenticated nologin noinherit;
  end if;
end
$$;

create schema if not exists auth;

create table if not exists auth.users (
  id                 uuid primary key default gen_random_uuid(),
  email              text unique,
  raw_user_meta_data jsonb not null default '{}'::jsonb,
  created_at         timestamptz not null default timezone('utc', now())
);

-- Mirrors Supabase's auth.uid(): the `sub` claim of the current JWT.
create or replace function auth.uid()
returns uuid
language sql
stable
as $$
  select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid;
$$;

grant usage on schema auth to anon, authenticated;
grant execute on function auth.uid() to anon, authenticated;
