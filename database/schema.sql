-- ============================================================================
-- FundLens – PostgreSQL schema (Supabase)
-- ----------------------------------------------------------------------------
-- Conventions
--   * All timestamps are stored in UTC (timestamptz).
--   * Public market data tables are read-only for anon/authenticated (RLS).
--   * User-owned tables are protected by RLS with auth.uid() ownership checks.
--   * The FastAPI backend connects with a trusted Postgres role and additionally
--     enforces ownership in application code (defence in depth).
--   * Vector embeddings use pgvector installed in the `extensions` schema,
--     which is the Supabase-recommended location.
-- ============================================================================

create schema if not exists extensions;
create extension if not exists vector with schema extensions;

-- ----------------------------------------------------------------------------
-- Shared trigger helpers
-- ----------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = timezone('utc', now());
  return new;
end;
$$;

-- ----------------------------------------------------------------------------
-- 1. profiles  (1:1 with auth.users)
-- ----------------------------------------------------------------------------
create table if not exists public.profiles (
  id           uuid primary key references auth.users (id) on delete cascade,
  email        text,
  display_name varchar(80),
  created_at   timestamptz not null default timezone('utc', now()),
  updated_at   timestamptz not null default timezone('utc', now())
);

create trigger profiles_set_updated_at
  before update on public.profiles
  for each row execute function public.set_updated_at();

-- Create a profile row whenever a new Supabase Auth user is created.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, email, display_name)
  values (
    new.id,
    new.email,
    left(
      coalesce(
        nullif(new.raw_user_meta_data ->> 'display_name', ''),
        nullif(new.raw_user_meta_data ->> 'full_name', ''),
        split_part(coalesce(new.email, 'investor'), '@', 1)
      ),
      80
    )
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

revoke execute on function public.handle_new_user() from public, anon, authenticated;

-- ----------------------------------------------------------------------------
-- 2. mutual_funds  (AMFI scheme master)
-- ----------------------------------------------------------------------------
create table if not exists public.mutual_funds (
  id                  uuid primary key default gen_random_uuid(),
  scheme_code         integer not null unique check (scheme_code > 0),
  scheme_name         text not null check (char_length(scheme_name) between 1 and 400),
  fund_name           text,
  amc_name            text,
  category            text,
  scheme_type         text,
  plan                text,
  option              text,
  is_growth           boolean not null default false,
  isin_growth         text,
  isin_reinvestment   text,
  latest_nav          numeric(18, 6) check (latest_nav is null or latest_nav > 0),
  latest_nav_date     date,
  history_start_date  date,
  history_end_date    date,
  nav_points          integer not null default 0 check (nav_points >= 0),
  data_source         text not null default 'AMFI',
  created_at          timestamptz not null default timezone('utc', now()),
  updated_at          timestamptz not null default timezone('utc', now()),
  constraint mutual_funds_history_range check (
    history_start_date is null or history_end_date is null or history_start_date <= history_end_date
  )
);

create index if not exists idx_mutual_funds_amc on public.mutual_funds (amc_name);
create index if not exists idx_mutual_funds_category on public.mutual_funds (category);
create index if not exists idx_mutual_funds_plan on public.mutual_funds (plan);
create index if not exists idx_mutual_funds_has_history on public.mutual_funds (nav_points desc) where nav_points > 0;

create trigger mutual_funds_set_updated_at
  before update on public.mutual_funds
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 3. nav_history  (daily NAV per scheme, AMFI)
-- ----------------------------------------------------------------------------
create table if not exists public.nav_history (
  id           bigserial primary key,
  fund_id      uuid not null references public.mutual_funds (id) on delete cascade,
  nav_date     date not null,
  nav          numeric(18, 6) not null check (nav > 0),
  source       text not null default 'AMFI',
  ingested_at  timestamptz not null default timezone('utc', now()),
  constraint nav_history_fund_date_unique unique (fund_id, nav_date)
);

create index if not exists idx_nav_history_fund_date on public.nav_history (fund_id, nav_date desc);

-- ----------------------------------------------------------------------------
-- 4. fund_metrics  (computed by the backend analytics engine – source of truth)
-- ----------------------------------------------------------------------------
create table if not exists public.fund_metrics (
  id                   uuid primary key default gen_random_uuid(),
  fund_id              uuid not null unique references public.mutual_funds (id) on delete cascade,
  as_of_date           date not null,
  history_start_date   date not null,
  history_end_date     date not null,
  data_points          integer not null check (data_points >= 0),
  methodology_version  text not null default 'v1',
  metrics              jsonb not null default '{}'::jsonb,
  computed_at          timestamptz not null default timezone('utc', now()),
  updated_at           timestamptz not null default timezone('utc', now())
);

create trigger fund_metrics_set_updated_at
  before update on public.fund_metrics
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 5. comparisons  (saved, user-owned)
-- ----------------------------------------------------------------------------
create table if not exists public.comparisons (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references auth.users (id) on delete cascade,
  name        text not null check (char_length(name) between 1 and 120),
  notes       text check (notes is null or char_length(notes) <= 1000),
  created_at  timestamptz not null default timezone('utc', now()),
  updated_at  timestamptz not null default timezone('utc', now())
);

create index if not exists idx_comparisons_user_created on public.comparisons (user_id, created_at desc);

create trigger comparisons_set_updated_at
  before update on public.comparisons
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 6. comparison_funds  (join table, ordered)
-- ----------------------------------------------------------------------------
create table if not exists public.comparison_funds (
  comparison_id uuid not null references public.comparisons (id) on delete cascade,
  fund_id       uuid not null references public.mutual_funds (id) on delete restrict,
  position      smallint not null default 0 check (position >= 0 and position < 10),
  primary key (comparison_id, fund_id)
);

create index if not exists idx_comparison_funds_fund on public.comparison_funds (fund_id);

-- ----------------------------------------------------------------------------
-- 7. chat_history  (user-owned AI conversations)
-- ----------------------------------------------------------------------------
create table if not exists public.chat_history (
  id               uuid primary key default gen_random_uuid(),
  user_id          uuid not null references auth.users (id) on delete cascade,
  conversation_id  uuid not null default gen_random_uuid(),
  role             text not null check (role in ('user', 'assistant', 'system')),
  content          text not null check (char_length(content) between 1 and 20000),
  fund_ids         uuid[] not null default '{}',
  sources          jsonb not null default '[]'::jsonb,
  provider         text,
  model            text,
  latency_ms       integer check (latency_ms is null or latency_ms >= 0),
  token_usage      jsonb,
  created_at       timestamptz not null default timezone('utc', now())
);

create index if not exists idx_chat_history_user_conv on public.chat_history (user_id, conversation_id, created_at);
create index if not exists idx_chat_history_user_created on public.chat_history (user_id, created_at desc);

-- ----------------------------------------------------------------------------
-- 8. knowledge_documents  (RAG corpus metadata)
-- ----------------------------------------------------------------------------
create table if not exists public.knowledge_documents (
  id                uuid primary key default gen_random_uuid(),
  title             text not null check (char_length(title) between 1 and 300),
  source            text,
  doc_type          text not null default 'uploaded_pdf',
  publication_date  date,
  file_name         text,
  content_hash      text not null unique,
  page_count        integer check (page_count is null or page_count >= 0),
  chunk_count       integer not null default 0 check (chunk_count >= 0),
  is_active         boolean not null default true,
  uploaded_by       uuid references auth.users (id) on delete set null,
  created_at        timestamptz not null default timezone('utc', now()),
  updated_at        timestamptz not null default timezone('utc', now())
);

create index if not exists idx_knowledge_documents_active on public.knowledge_documents (is_active);

create trigger knowledge_documents_set_updated_at
  before update on public.knowledge_documents
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 9. document_chunks  (chunked text + pgvector embedding)
--    Embedding dimension 1536 = OpenAI text-embedding-3-small.
--    Changing OPENAI_EMBEDDING_MODEL to a different dimension requires a
--    migration that alters this column.
-- ----------------------------------------------------------------------------
create table if not exists public.document_chunks (
  id           uuid primary key default gen_random_uuid(),
  document_id  uuid not null references public.knowledge_documents (id) on delete cascade,
  chunk_index  integer not null check (chunk_index >= 0),
  content      text not null check (char_length(content) between 1 and 20000),
  token_count  integer check (token_count is null or token_count >= 0),
  page_number  integer check (page_number is null or page_number >= 1),
  metadata     jsonb not null default '{}'::jsonb,
  embedding    extensions.vector(1536),
  created_at   timestamptz not null default timezone('utc', now()),
  constraint document_chunks_doc_index_unique unique (document_id, chunk_index)
);

create index if not exists idx_document_chunks_document on public.document_chunks (document_id);

-- HNSW approximate-nearest-neighbour index for cosine similarity.
create index if not exists idx_document_chunks_embedding_hnsw
  on public.document_chunks
  using hnsw (embedding extensions.vector_cosine_ops)
  with (m = 16, ef_construction = 64);

-- ----------------------------------------------------------------------------
-- 10. evaluation_results  (AI safety / quality evaluation runs)
-- ----------------------------------------------------------------------------
create table if not exists public.evaluation_results (
  id                   uuid primary key default gen_random_uuid(),
  run_id               uuid not null,
  case_id              text not null,
  category             text,
  question             text not null,
  answer               text,
  provider             text,
  model                text,
  expected_criteria    text,
  scores               jsonb not null default '{}'::jsonb,
  passed               boolean not null default false,
  refusal              boolean not null default false,
  latency_ms           integer,
  error                text,
  created_at           timestamptz not null default timezone('utc', now())
);

create index if not exists idx_evaluation_results_run on public.evaluation_results (run_id, passed);

-- ----------------------------------------------------------------------------
-- 11. ingestion_runs  (operational log for NAV ingestion jobs)
-- ----------------------------------------------------------------------------
create table if not exists public.ingestion_runs (
  id             uuid primary key default gen_random_uuid(),
  source         text not null default 'AMFI',
  mode           text not null default 'historical',
  status         text not null default 'running' check (status in ('running', 'success', 'partial', 'failed')),
  started_at     timestamptz not null default timezone('utc', now()),
  finished_at    timestamptz,
  funds_touched  integer not null default 0,
  rows_inserted  integer not null default 0,
  rows_updated   integer not null default 0,
  rows_skipped   integer not null default 0,
  details        jsonb not null default '{}'::jsonb
);

create index if not exists idx_ingestion_runs_started on public.ingestion_runs (started_at desc);

-- ============================================================================
-- Row Level Security
-- ============================================================================
alter table public.profiles            enable row level security;
alter table public.mutual_funds        enable row level security;
alter table public.nav_history         enable row level security;
alter table public.fund_metrics        enable row level security;
alter table public.comparisons         enable row level security;
alter table public.comparison_funds    enable row level security;
alter table public.chat_history        enable row level security;
alter table public.knowledge_documents enable row level security;
alter table public.document_chunks     enable row level security;
alter table public.evaluation_results  enable row level security;
alter table public.ingestion_runs      enable row level security;

-- Least-privilege grants for the Data API roles. The backend uses a trusted
-- Postgres role and does not depend on these grants.
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;

grant select on public.mutual_funds, public.nav_history, public.fund_metrics,
  public.knowledge_documents, public.document_chunks to anon, authenticated;

grant select, update on public.profiles to authenticated;
grant select, insert, update, delete on public.comparisons, public.comparison_funds, public.chat_history to authenticated;

-- profiles: a user may only read and update their own row.
create policy "profiles_select_own" on public.profiles
  for select to authenticated
  using ((select auth.uid()) = id);

create policy "profiles_update_own" on public.profiles
  for update to authenticated
  using ((select auth.uid()) = id)
  with check ((select auth.uid()) = id);

-- Public market data: read-only for everyone, including anonymous visitors.
create policy "mutual_funds_public_read" on public.mutual_funds
  for select to anon, authenticated using (true);

create policy "nav_history_public_read" on public.nav_history
  for select to anon, authenticated using (true);

create policy "fund_metrics_public_read" on public.fund_metrics
  for select to anon, authenticated using (true);

create policy "knowledge_documents_public_read" on public.knowledge_documents
  for select to anon, authenticated using (true);

create policy "document_chunks_public_read" on public.document_chunks
  for select to anon, authenticated using (true);

-- Saved comparisons: strictly owner-only.
create policy "comparisons_select_own" on public.comparisons
  for select to authenticated
  using ((select auth.uid()) = user_id);

create policy "comparisons_insert_own" on public.comparisons
  for insert to authenticated
  with check ((select auth.uid()) = user_id);

create policy "comparisons_update_own" on public.comparisons
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

create policy "comparisons_delete_own" on public.comparisons
  for delete to authenticated
  using ((select auth.uid()) = user_id);

-- Comparison members inherit ownership from their parent comparison.
create policy "comparison_funds_select_own" on public.comparison_funds
  for select to authenticated
  using (exists (
    select 1 from public.comparisons c
    where c.id = comparison_funds.comparison_id
      and c.user_id = (select auth.uid())
  ));

create policy "comparison_funds_insert_own" on public.comparison_funds
  for insert to authenticated
  with check (exists (
    select 1 from public.comparisons c
    where c.id = comparison_funds.comparison_id
      and c.user_id = (select auth.uid())
  ));

create policy "comparison_funds_delete_own" on public.comparison_funds
  for delete to authenticated
  using (exists (
    select 1 from public.comparisons c
    where c.id = comparison_funds.comparison_id
      and c.user_id = (select auth.uid())
  ));

-- AI chat history: strictly owner-only.
create policy "chat_history_select_own" on public.chat_history
  for select to authenticated
  using ((select auth.uid()) = user_id);

create policy "chat_history_insert_own" on public.chat_history
  for insert to authenticated
  with check ((select auth.uid()) = user_id);

create policy "chat_history_delete_own" on public.chat_history
  for delete to authenticated
  using ((select auth.uid()) = user_id);

-- evaluation_results and ingestion_runs have RLS enabled and NO policies:
-- they are internal tables accessed only by the backend's trusted role.
