-- ============================================================
--  TasteCard — Supabase schema
--  ------------------------------------------------------------
--  Supabase Dashboard → SQL Editor 에 이 파일 전체를 붙여넣고 실행하세요.
--  여러 번 다시 실행해도 안전하도록 작성했습니다.
--
--  보안 모델
--   · 로그인 없는 앱이므로 anon(공개) 키로 읽기/쓰기만 허용합니다.
--   · 카드 수정/삭제는 아무나 할 수 없습니다. 앱이 브라우저에 보관하는
--     client_id(비공개 임의 문자열)와 일치할 때만 RPC 함수가 처리합니다.
--   · 카드는 누구나 읽을 수 있습니다(같은 모임방 통계를 보여주기 위해).
-- ============================================================

create extension if not exists pgcrypto;

-- ------------------------------------------------------------
-- 1. Tables
-- ------------------------------------------------------------
create table if not exists public.gatherings (
  id             uuid primary key default gen_random_uuid(),
  slug           text not null unique,
  title          text not null check (char_length(title) between 1 and 80),
  default_region text default '',
  created_at     timestamptz not null default now()
);

create table if not exists public.cards (
  id           uuid primary key default gen_random_uuid(),
  gathering_id uuid not null references public.gatherings(id) on delete cascade,
  client_id    text,
  name_ko      text not null default '',
  name_en      text default '',
  likes        text[] not null default '{}',
  avoids       text[] not null default '{}',
  notes        text[] not null default '{}',
  "into"       text[] not null default '{}',
  regions      text[] not null default '{}',
  role         text default '',
  contact      text default '',
  theme        text not null default 'ivory' check (theme in ('ivory', 'obsidian')),
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  constraint cards_gathering_client_key unique (gathering_id, client_id)
);

-- 기존에 만든 테이블이 있다면 아래 컬럼/제약을 보강합니다.
alter table public.cards add column if not exists client_id text;
alter table public.cards add column if not exists updated_at timestamptz not null default now();
alter table public.cards add column if not exists notes text[] not null default '{}';
alter table public.cards add column if not exists "into" text[] not null default '{}';
alter table public.cards add column if not exists regions text[] not null default '{}';
alter table public.cards add column if not exists theme text not null default 'ivory';

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'cards_gathering_client_key'
      and conrelid = 'public.cards'::regclass
  ) then
    alter table public.cards
      add constraint cards_gathering_client_key unique (gathering_id, client_id);
  end if;
end $$;

create index if not exists cards_gathering_created_idx
  on public.cards (gathering_id, created_at);
create index if not exists gatherings_slug_idx on public.gatherings (slug);

-- ------------------------------------------------------------
-- 2. Row Level Security
-- ------------------------------------------------------------
alter table public.gatherings enable row level security;
alter table public.cards enable row level security;

drop policy if exists "gatherings are public readable" on public.gatherings;
create policy "gatherings are public readable"
  on public.gatherings for select
  to anon, authenticated
  using (true);

drop policy if exists "anyone can open a gathering" on public.gatherings;
create policy "anyone can open a gathering"
  on public.gatherings for insert
  to anon, authenticated
  with check (true);

drop policy if exists "cards are public readable" on public.cards;
create policy "cards are public readable"
  on public.cards for select
  to anon, authenticated
  using (true);

-- 앱은 기본적으로 RPC(tastecard_save_card)를 사용합니다.
-- RPC가 없는 구버전 스키마에서도 동작하도록 insert 는 열어 둡니다.
drop policy if exists "anyone can leave a card" on public.cards;
create policy "anyone can leave a card"
  on public.cards for insert
  to anon, authenticated
  with check (true);

grant usage on schema public to anon, authenticated;
grant select, insert on public.gatherings to anon, authenticated;
grant select, insert on public.cards to anon, authenticated;

-- ------------------------------------------------------------
-- 3. RPC — 내 카드 저장(같은 client_id 는 새 카드 대신 갱신)
-- ------------------------------------------------------------
create or replace function public.tastecard_save_card(
  p_gathering uuid,
  p_client    text,
  p_payload   jsonb
)
returns public.cards
language plpgsql
security definer
set search_path = public
as $$
declare
  r public.cards;
  v_name text := nullif(btrim(coalesce(p_payload->>'name_ko', '')), '');
begin
  if v_name is null then
    raise exception '이름(name_ko)은 필수입니다.' using errcode = '22023';
  end if;
  if p_client is null or char_length(btrim(p_client)) < 6 then
    raise exception 'client id 가 필요합니다.' using errcode = '22023';
  end if;
  if not exists (select 1 from public.gatherings g where g.id = p_gathering) then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = '22023';
  end if;

  insert into public.cards (
    gathering_id, client_id, name_ko, name_en,
    likes, avoids, notes, "into", regions,
    role, contact, theme
  ) values (
    p_gathering,
    btrim(p_client),
    v_name,
    coalesce(p_payload->>'name_en', ''),
    array(select jsonb_array_elements_text(coalesce(p_payload->'likes', '[]'::jsonb))),
    array(select jsonb_array_elements_text(coalesce(p_payload->'avoids', '[]'::jsonb))),
    array(select jsonb_array_elements_text(coalesce(p_payload->'notes', '[]'::jsonb))),
    array(select jsonb_array_elements_text(coalesce(p_payload->'into', '[]'::jsonb))),
    array(select jsonb_array_elements_text(coalesce(p_payload->'regions', '[]'::jsonb))),
    coalesce(p_payload->>'role', ''),
    coalesce(p_payload->>'contact', ''),
    case when p_payload->>'theme' = 'obsidian' then 'obsidian' else 'ivory' end
  )
  on conflict (gathering_id, client_id) do update set
    name_ko    = excluded.name_ko,
    name_en    = excluded.name_en,
    likes      = excluded.likes,
    avoids     = excluded.avoids,
    notes      = excluded.notes,
    "into"     = excluded."into",
    regions    = excluded.regions,
    role       = excluded.role,
    contact    = excluded.contact,
    theme      = excluded.theme,
    updated_at = now()
  returning * into r;

  return r;
end;
$$;

revoke all on function public.tastecard_save_card(uuid, text, jsonb) from public;
grant execute on function public.tastecard_save_card(uuid, text, jsonb) to anon, authenticated;

-- ------------------------------------------------------------
-- 4. RPC — 내 카드 삭제(client_id 가 일치할 때만)
-- ------------------------------------------------------------
create or replace function public.tastecard_delete_card(
  p_id     uuid,
  p_client text
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  v_count integer;
begin
  if p_client is null or char_length(btrim(p_client)) < 6 then
    return false;
  end if;

  delete from public.cards
  where id = p_id and client_id = btrim(p_client);

  get diagnostics v_count = row_count;
  return v_count > 0;
end;
$$;

revoke all on function public.tastecard_delete_card(uuid, text) from public;
grant execute on function public.tastecard_delete_card(uuid, text) to anon, authenticated;

-- ------------------------------------------------------------
-- 5. Realtime
-- ------------------------------------------------------------
alter table public.cards replica identity full;

do $$
begin
  if not exists (
    select 1 from pg_publication_tables
    where pubname = 'supabase_realtime'
      and schemaname = 'public'
      and tablename = 'cards'
  ) then
    alter publication supabase_realtime add table public.cards;
  end if;
end $$;

-- ------------------------------------------------------------
-- 6. (선택) 오래된 모임 정리 — 필요할 때만 사용하세요.
--    모임과 카드가 함께 삭제됩니다.
-- ------------------------------------------------------------
-- create or replace function public.tastecard_prune_gatherings(p_days int default 90)
-- returns integer language sql security definer set search_path = public as $$
--   with gone as (
--     delete from public.gatherings
--     where created_at < now() - (p_days || ' days')::interval
--     returning 1
--   )
--   select count(*)::int from gone;
-- $$;
