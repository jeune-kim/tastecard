-- ============================================================
--  TasteCard — Supabase schema  ·  v2 (PRIVATE PALATE)
--  ------------------------------------------------------------
--  Supabase Dashboard → SQL Editor 에 이 파일 전체를 붙여넣고 실행하세요.
--  여러 번 다시 실행해도 안전하도록 작성했습니다(idempotent).
--
--  v2 보안 모델
--   · 로그인 화면은 없지만 "익명 세션"은 있습니다. 앱이 켜질 때
--     supabase.auth.signInAnonymously() 로 사용자(JWT)를 만들고,
--     서버는 그 JWT 의 auth.uid() 로 소유권을 검증합니다.
--   · 모든 쓰기는 SECURITY DEFINER RPC 로만 가능합니다.
--     테이블에는 SELECT 권한만 주고, INSERT/UPDATE/DELETE 정책은 만들지 않습니다.
--   · 모임방/카드는 "그 모임방 멤버"에게만 보입니다(gathering_members 기반 RLS).
--     초대 링크에는 invite_token 이 붙고, 입장 RPC가 토큰을 검증한 뒤 멤버로 등록합니다.
--   · 기존 v1 의 client_id 공개 SELECT · 공개 INSERT 정책은 모두 제거합니다.
-- ============================================================

-- pgcrypto 는 선택입니다. 이 스키마는 PostgreSQL 13+ 내장 gen_random_uuid() 만 씁니다.
do $$
begin
  begin
    create extension if not exists pgcrypto;
  exception when others then
    raise notice 'pgcrypto 없이 진행합니다: %', sqlerrm;
  end;
end $$;

-- ------------------------------------------------------------
-- 0. Supabase 전용 헬퍼 (auth.uid 는 Supabase 에 이미 있습니다)
--    로컬 PostgreSQL 에서 테스트할 때만 아래 두 줄의 주석을 풀어 쓰세요.
-- ------------------------------------------------------------
-- create schema if not exists auth;
-- create or replace function auth.uid() returns uuid language sql stable as
--   $$ select (nullif(current_setting('request.jwt.claims', true), '')::jsonb->>'sub')::uuid $$;

-- ------------------------------------------------------------
-- 1. Tables
-- ------------------------------------------------------------
create table if not exists public.gatherings (
  id             uuid primary key default gen_random_uuid(),
  slug           text not null unique,
  title          text not null check (char_length(title) between 1 and 80),
  default_region text not null default '',
  owner_id       uuid,
  invite_token   text,
  status         text not null default 'active',
  max_members    int  not null default 30,
  expires_at     timestamptz not null default (now() + interval '30 days'),
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);

create table if not exists public.cards (
  id           uuid primary key default gen_random_uuid(),
  gathering_id uuid not null references public.gatherings(id) on delete cascade,
  owner_id     uuid,
  schema_version int not null default 2,
  name_ko      text not null default '',
  name_en      text not null default '',
  likes        text[] not null default '{}',
  avoids       text[] not null default '{}',
  notes        text[] not null default '{}',
  "into"       text[] not null default '{}',
  regions      text[] not null default '{}',
  drink_preferences text[] not null default '{}',
  no_alcohol   boolean not null default false,
  allergies    text[] not null default '{}',
  allergy_none boolean not null default false,
  role         text not null default '',
  contact      text not null default '',
  theme        text not null default 'ivory',
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);

create table if not exists public.gathering_members (
  gathering_id   uuid not null references public.gatherings(id) on delete cascade,
  user_id        uuid not null,
  role           text not null default 'guest',
  consent_shared boolean not null default false,
  joined_at      timestamptz not null default now(),
  primary key (gathering_id, user_id)
);

-- Rate Limit 근거 테이블 (서버 검증용). RPC 만 읽고 씁니다.
create table if not exists public.tastecard_events (
  id      bigserial primary key,
  user_id uuid not null,
  action  text not null,
  at      timestamptz not null default now()
);

-- ------------------------------------------------------------
-- 2. v1 → v2 컬럼 보강 (기존 데이터가 있는 경우)
-- ------------------------------------------------------------
do $$
begin
  -- gatherings
  alter table public.gatherings add column if not exists owner_id uuid;
  alter table public.gatherings add column if not exists invite_token text;
  alter table public.gatherings add column if not exists status text not null default 'active';
  alter table public.gatherings add column if not exists max_members int not null default 30;
  alter table public.gatherings add column if not exists expires_at timestamptz not null default (now() + interval '30 days');
  alter table public.gatherings add column if not exists updated_at timestamptz not null default now();
  alter table public.gatherings alter column default_region set default '';

  -- cards
  alter table public.cards add column if not exists owner_id uuid;
  alter table public.cards add column if not exists schema_version int not null default 2;
  alter table public.cards add column if not exists notes text[] not null default '{}';
  alter table public.cards add column if not exists "into" text[] not null default '{}';
  alter table public.cards add column if not exists regions text[] not null default '{}';
  alter table public.cards add column if not exists drink_preferences text[] not null default '{}';
  alter table public.cards add column if not exists no_alcohol boolean not null default false;
  alter table public.cards add column if not exists allergies text[] not null default '{}';
  alter table public.cards add column if not exists allergy_none boolean not null default false;
  alter table public.cards add column if not exists theme text not null default 'ivory';
  alter table public.cards add column if not exists updated_at timestamptz not null default now();
end $$;

-- v1 행 백필: 접근할 수 없는 임의 owner 를 부여해 "아무나 수정" 상태를 끊습니다.
-- (v1 카드는 #card= 공유 링크로만 열람할 수 있고, 서버 사본은 소유자가 없습니다.)
update public.gatherings set invite_token = replace(gen_random_uuid()::text, '-', '') where invite_token is null;
update public.gatherings set owner_id = gen_random_uuid() where owner_id is null;
update public.cards set owner_id = gen_random_uuid() where owner_id is null;

alter table public.gatherings alter column invite_token set not null;
alter table public.gatherings alter column owner_id set not null;
alter table public.cards alter column owner_id set not null;

-- v1 제약/인덱스 정리
alter table public.cards drop constraint if exists cards_gathering_client_key;
drop index if exists public.cards_gathering_client_idx;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'cards_gathering_owner_key' and conrelid = 'public.cards'::regclass
  ) then
    alter table public.cards add constraint cards_gathering_owner_key unique (gathering_id, owner_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'gatherings_status_check' and conrelid = 'public.gatherings'::regclass
  ) then
    alter table public.gatherings add constraint gatherings_status_check check (status in ('active', 'closed'));
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'gatherings_max_members_check' and conrelid = 'public.gatherings'::regclass
  ) then
    alter table public.gatherings add constraint gatherings_max_members_check check (max_members between 2 and 200);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'cards_theme_check' and conrelid = 'public.cards'::regclass
  ) then
    alter table public.cards add constraint cards_theme_check check (theme in ('ivory', 'obsidian'));
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'gathering_members_role_check' and conrelid = 'public.gathering_members'::regclass
  ) then
    alter table public.gathering_members add constraint gathering_members_role_check check (role in ('host', 'guest'));
  end if;
end $$;

create index if not exists cards_gathering_created_idx on public.cards (gathering_id, created_at);
create index if not exists gatherings_slug_idx on public.gatherings (slug);
create index if not exists gatherings_owner_idx on public.gatherings (owner_id, created_at desc);
create index if not exists gatherings_expires_idx on public.gatherings (expires_at);
create index if not exists gathering_members_user_idx on public.gathering_members (user_id);
create index if not exists tastecard_events_user_idx on public.tastecard_events (user_id, action, at desc);

-- ------------------------------------------------------------
-- 3. Row Level Security
--    · SELECT 만 허용. 쓰기 정책은 하나도 만들지 않습니다(전부 RPC).
--    · 보이는 범위 = 내가 멤버인 모임방 / 그 모임방의 카드.
-- ------------------------------------------------------------
alter table public.gatherings         enable row level security;
alter table public.cards              enable row level security;
alter table public.gathering_members  enable row level security;
alter table public.tastecard_events   enable row level security;

-- v1 공개 정책 제거
drop policy if exists "gatherings are public readable" on public.gatherings;
drop policy if exists "anyone can open a gathering"     on public.gatherings;
drop policy if exists "cards are public readable"       on public.cards;
drop policy if exists "anyone can leave a card"         on public.cards;

drop policy if exists "members can read their gatherings" on public.gatherings;
create policy "members can read their gatherings"
  on public.gatherings for select
  to authenticated
  using (
    exists (
      select 1 from public.gathering_members m
      where m.gathering_id = gatherings.id and m.user_id = auth.uid()
    )
  );

drop policy if exists "members can read cards" on public.cards;
create policy "members can read cards"
  on public.cards for select
  to authenticated
  using (
    exists (
      select 1 from public.gathering_members m
      where m.gathering_id = cards.gathering_id and m.user_id = auth.uid()
    )
  );

drop policy if exists "members can read their own membership" on public.gathering_members;
create policy "members can read their own membership"
  on public.gathering_members for select
  to authenticated
  using (user_id = auth.uid());

-- 권한: 읽기만 부여. anon 에게는 아무 권한도 주지 않습니다.
revoke all on public.gatherings        from anon, authenticated;
revoke all on public.cards             from anon, authenticated;
revoke all on public.gathering_members from anon, authenticated;
revoke all on public.tastecard_events  from anon, authenticated;
revoke all on sequence public.tastecard_events_id_seq from anon, authenticated;

grant usage on schema public to authenticated;
grant select on public.gatherings        to authenticated;
grant select on public.cards             to authenticated;
grant select on public.gathering_members to authenticated;

-- ------------------------------------------------------------
-- 4. 공통 헬퍼 — 입력 정제 / 배열 정제 / Rate Limit
-- ------------------------------------------------------------
create or replace function public.tastecard_clean_text(p_value text, p_max int default 50)
returns text
language plpgsql
immutable
set search_path = public, pg_temp
as $$
declare
  v text;
begin
  v := coalesce(p_value, '');
  v := regexp_replace(v, E'[\\x00-\\x1F\\x7F]', '', 'g');  -- 제어문자
  v := regexp_replace(v, '<[^>]*>', '', 'g');              -- HTML 태그
  v := btrim(regexp_replace(v, '\s+', ' ', 'g'));
  if char_length(v) > p_max then
    raise exception '항목은 %자까지 입력할 수 있습니다.', p_max using errcode = '22023', hint = 'too_long';
  end if;
  return v;
end;
$$;

create or replace function public.tastecard_clean_array(
  p_values jsonb,
  p_max_items int default 20,
  p_max_len int default 50
)
returns text[]
language plpgsql
immutable
set search_path = public, pg_temp
as $$
declare
  v_out text[] := '{}';
  v_item jsonb;
  v_text text;
begin
  if p_values is null or jsonb_typeof(p_values) <> 'array' then
    return v_out;
  end if;
  if jsonb_array_length(p_values) > p_max_items then
    raise exception '항목이 너무 많습니다. (최대 %개)', p_max_items using errcode = '22023', hint = 'too_many_items';
  end if;
  for v_item in select * from jsonb_array_elements(p_values) loop
    if jsonb_typeof(v_item) <> 'string' then
      continue;
    end if;
    v_text := public.tastecard_clean_text(v_item #>> '{}', p_max_len);
    if v_text = '' then
      continue;
    end if;
    if not (v_text = any(v_out)) then
      v_out := array_append(v_out, v_text);
    end if;
    if array_length(v_out, 1) > p_max_items then
      raise exception '항목이 너무 많습니다. (최대 %개)', p_max_items using errcode = '22023', hint = 'too_many_items';
    end if;
  end loop;
  return v_out;
end;
$$;

create or replace function public.tastecard_rate_check(
  p_user uuid,
  p_action text,
  p_limit int,
  p_window interval
)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_count int;
begin
  select count(*) into v_count
    from public.tastecard_events
   where user_id = p_user and action = p_action and at > now() - p_window;

  if v_count >= p_limit then
    raise exception '요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.'
      using errcode = 'P0001', hint = 'rate_limited';
  end if;

  insert into public.tastecard_events (user_id, action) values (p_user, p_action);
  delete from public.tastecard_events where at < now() - interval '2 days';
end;
$$;

create or replace function public.tastecard_require_uid()
returns uuid
language plpgsql
stable
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
begin
  if v_uid is null then
    raise exception '익명 세션이 필요합니다. 페이지를 새로고침해 주세요.'
      using errcode = '28000', hint = 'no_session';
  end if;
  return v_uid;
end;
$$;

revoke all on function public.tastecard_clean_text(text, int)      from public;
revoke all on function public.tastecard_clean_array(jsonb, int, int) from public;
revoke all on function public.tastecard_rate_check(uuid, text, int, interval) from public;
revoke all on function public.tastecard_require_uid() from public;
grant execute on function public.tastecard_clean_text(text, int)      to authenticated;
grant execute on function public.tastecard_clean_array(jsonb, int, int) to authenticated;

-- ------------------------------------------------------------
-- 5. RPC — 모임방 만들기 (방장 등록 + 초대 토큰 발급)
-- ------------------------------------------------------------
create or replace function public.tastecard_create_gathering(
  p_title text,
  p_default_region text default '',
  p_max_members int default 30
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_title text;
  v_region text;
  v_slug text;
  v_token text;
  v_limit int := least(greatest(coalesce(p_max_members, 30), 2), 200);
  g public.gatherings;
  i int;
begin
  perform public.tastecard_rate_check(v_uid, 'create_gathering', 5, interval '24 hours');

  v_title := public.tastecard_clean_text(p_title, 80);
  if v_title = '' then
    raise exception '모임 이름을 입력해 주세요.' using errcode = '22023', hint = 'title_required';
  end if;
  v_region := public.tastecard_clean_text(coalesce(p_default_region, ''), 40);
  v_token := replace(gen_random_uuid()::text, '-', '');

  for i in 1..6 loop
    v_slug := substr(replace(gen_random_uuid()::text, '-', ''), 1, 8);
    begin
      insert into public.gatherings (slug, title, default_region, owner_id, invite_token, max_members)
      values (v_slug, v_title, v_region, v_uid, v_token, v_limit)
      returning * into g;
      exit;
    exception when unique_violation then
      if i = 6 then
        raise exception '모임방 주소를 만들지 못했습니다. 다시 시도해 주세요.' using errcode = 'P0001';
      end if;
    end;
  end loop;

  insert into public.gathering_members (gathering_id, user_id, role, consent_shared)
  values (g.id, v_uid, 'host', true)
  on conflict (gathering_id, user_id) do update set role = 'host';

  return jsonb_build_object(
    'id', g.id,
    'slug', g.slug,
    'title', g.title,
    'default_region', g.default_region,
    'owner_id', g.owner_id,
    'invite_token', g.invite_token,
    'status', g.status,
    'max_members', g.max_members,
    'expires_at', g.expires_at,
    'created_at', g.created_at,
    'role', 'host'
  );
end;
$$;

revoke all on function public.tastecard_create_gathering(text, text, int) from public;
grant execute on function public.tastecard_create_gathering(text, text, int) to authenticated;

-- ------------------------------------------------------------
-- 6. RPC — 초대 토큰으로 입장 (멤버 등록)
-- ------------------------------------------------------------
create or replace function public.tastecard_join_gathering(
  p_slug text,
  p_invite_token text,
  p_consent boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_slug text := lower(btrim(coalesce(p_slug, '')));
  v_members int;
  v_role text;
  g public.gatherings;
begin
  if v_slug = '' then
    raise exception '초대 링크가 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_link';
  end if;

  select * into g from public.gatherings where slug = v_slug;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  select role into v_role
    from public.gathering_members
   where gathering_id = g.id and user_id = v_uid;

  if v_role is null then
    if p_invite_token is null or btrim(p_invite_token) = '' or btrim(p_invite_token) <> g.invite_token then
      raise exception '초대 코드가 올바르지 않습니다.' using errcode = '42501', hint = 'invalid_token';
    end if;
    if g.status <> 'active' then
      raise exception '종료된 모임방입니다. 새로 참여할 수 없습니다.' using errcode = 'P0001', hint = 'gathering_closed';
    end if;
    if g.expires_at <= now() then
      raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
    end if;

    select count(*) into v_members from public.gathering_members where gathering_id = g.id;
    if v_members >= g.max_members then
      raise exception '모임방 정원(%명)이 가득 찼습니다.', g.max_members using errcode = 'P0001', hint = 'gathering_full';
    end if;

    perform public.tastecard_rate_check(v_uid, 'join_gathering', 20, interval '1 hour');

    insert into public.gathering_members (gathering_id, user_id, role, consent_shared)
    values (g.id, v_uid, 'guest', coalesce(p_consent, false))
    on conflict (gathering_id, user_id) do nothing;
    v_role := 'guest';
  end if;

  return jsonb_build_object(
    'id', g.id,
    'slug', g.slug,
    'title', g.title,
    'default_region', g.default_region,
    'owner_id', g.owner_id,
    'invite_token', g.invite_token,
    'status', g.status,
    'max_members', g.max_members,
    'expires_at', g.expires_at,
    'created_at', g.created_at,
    'role', v_role
  );
end;
$$;

revoke all on function public.tastecard_join_gathering(text, text, boolean) from public;
grant execute on function public.tastecard_join_gathering(text, text, boolean) to authenticated;

-- ------------------------------------------------------------
-- 7. RPC — 내 카드 저장 (멤버 · active · Rate Limit · 입력 검증)
-- ------------------------------------------------------------
create or replace function public.tastecard_save_card(
  p_gathering uuid,
  p_payload jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_name text;
  v_name_en text;
  v_role text;
  v_contact text;
  v_drinks text[];
  v_allergies text[];
  v_no_alcohol boolean := coalesce((p_payload->>'no_alcohol')::boolean, false);
  v_allergy_none boolean := coalesce((p_payload->>'allergy_none')::boolean, false);
  g public.gatherings;
  r public.cards;
begin
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    raise exception '저장할 내용이 없습니다.' using errcode = '22023', hint = 'empty_payload';
  end if;

  if octet_length(p_payload::text) > 8192 then
    raise exception '저장할 내용이 너무 큽니다. (8KB 이하)' using errcode = '54000', hint = 'payload_too_large';
  end if;

  select * into g from public.gatherings where id = p_gathering;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  if not exists (
    select 1 from public.gathering_members m
     where m.gathering_id = g.id and m.user_id = v_uid
  ) then
    raise exception '모임방에 참여한 사람만 카드를 남길 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  if g.status <> 'active' then
    raise exception '종료된 모임방입니다. 카드를 수정할 수 없습니다.' using errcode = 'P0001', hint = 'gathering_closed';
  end if;
  if g.expires_at <= now() then
    raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
  end if;

  perform public.tastecard_rate_check(v_uid, 'save_card', 10, interval '1 minute');

  v_name := public.tastecard_clean_text(p_payload->>'name_ko', 30);
  if v_name = '' then
    raise exception '이름을 입력해 주세요.' using errcode = '22023', hint = 'name_required';
  end if;
  v_name_en := public.tastecard_clean_text(p_payload->>'name_en', 40);
  v_role    := public.tastecard_clean_text(p_payload->>'role', 60);
  v_contact := public.tastecard_clean_text(p_payload->>'contact', 80);

  v_drinks   := public.tastecard_clean_array(p_payload->'drink_preferences', 20, 50);
  v_allergies := public.tastecard_clean_array(p_payload->'allergies', 20, 50);

  -- 모순 방지: 술을 마시지 않으면 주류 선택은 비우고, 주류를 골랐으면 토글을 끕니다.
  if v_no_alcohol then
    v_drinks := '{}';
  elsif array_length(v_drinks, 1) > 0 then
    v_no_alcohol := false;
  end if;

  -- 알레르기 없음(allergy_none)과 실제 알레르기 항목은 동시에 성립하지 않습니다.
  if v_allergy_none then
    v_allergies := '{}';
  elsif array_length(v_allergies, 1) > 0 then
    v_allergy_none := false;
  end if;

  insert into public.cards (
    gathering_id, owner_id, schema_version, name_ko, name_en,
    likes, avoids, notes, "into", regions,
    drink_preferences, no_alcohol, allergies, allergy_none,
    role, contact, theme, updated_at
  ) values (
    g.id, v_uid, 2, v_name, v_name_en,
    public.tastecard_clean_array(p_payload->'likes', 20, 50),
    public.tastecard_clean_array(p_payload->'avoids', 20, 50),
    public.tastecard_clean_array(p_payload->'notes', 20, 50),
    public.tastecard_clean_array(p_payload->'into', 20, 50),
    public.tastecard_clean_array(p_payload->'regions', 20, 50),
    v_drinks, v_no_alcohol, v_allergies, v_allergy_none,
    v_role, v_contact,
    case when p_payload->>'theme' = 'obsidian' then 'obsidian' else 'ivory' end,
    now()
  )
  on conflict (gathering_id, owner_id) do update set
    schema_version    = 2,
    name_ko           = excluded.name_ko,
    name_en           = excluded.name_en,
    likes             = excluded.likes,
    avoids            = excluded.avoids,
    notes             = excluded.notes,
    "into"            = excluded."into",
    regions           = excluded.regions,
    drink_preferences = excluded.drink_preferences,
    no_alcohol        = excluded.no_alcohol,
    allergies         = excluded.allergies,
    allergy_none      = excluded.allergy_none,
    role              = excluded.role,
    contact           = excluded.contact,
    theme             = excluded.theme,
    updated_at        = now()
  returning * into r;

  return to_jsonb(r);
end;
$$;

revoke all on function public.tastecard_save_card(uuid, jsonb) from public;
grant execute on function public.tastecard_save_card(uuid, jsonb) to authenticated;

-- ------------------------------------------------------------
-- 8. RPC — 카드 삭제 (본인 카드만)
-- ------------------------------------------------------------
create or replace function public.tastecard_delete_card(p_id uuid)
returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_count int;
begin
  delete from public.cards where id = p_id and owner_id = v_uid;
  get diagnostics v_count = row_count;
  return v_count > 0;
end;
$$;

revoke all on function public.tastecard_delete_card(uuid) from public;
grant execute on function public.tastecard_delete_card(uuid) to authenticated;

-- ------------------------------------------------------------
-- 9. RPC — 모임방 종료 / 삭제 (방장만)
-- ------------------------------------------------------------
create or replace function public.tastecard_close_gathering(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
begin
  select * into g from public.gatherings where id = p_gathering;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if g.owner_id <> v_uid then
    raise exception '방장만 모임방을 종료할 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;

  update public.gatherings
     set status = 'closed', updated_at = now()
   where id = g.id
  returning * into g;

  return jsonb_build_object('id', g.id, 'slug', g.slug, 'status', g.status, 'updated_at', g.updated_at);
end;
$$;

create or replace function public.tastecard_delete_gathering(p_gathering uuid)
returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_owner uuid;
  v_count int;
begin
  select owner_id into v_owner from public.gatherings where id = p_gathering;
  if v_owner is null then
    return false;
  end if;
  if v_owner <> v_uid then
    raise exception '방장만 모임방을 삭제할 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;

  delete from public.gatherings where id = p_gathering;
  get diagnostics v_count = row_count;
  return v_count > 0;
end;
$$;

revoke all on function public.tastecard_close_gathering(uuid)  from public;
revoke all on function public.tastecard_delete_gathering(uuid) from public;
grant execute on function public.tastecard_close_gathering(uuid)  to authenticated;
grant execute on function public.tastecard_delete_gathering(uuid) to authenticated;

-- ------------------------------------------------------------
-- 10. RPC — 만료 정리 (만료 30일 + 7일 뒤 삭제)
-- ------------------------------------------------------------
create or replace function public.tastecard_cleanup_expired()
returns integer
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_count int;
begin
  with gone as (
    delete from public.gatherings
     where expires_at < now() - interval '7 days'
     returning 1
  )
  select count(*)::int into v_count from gone;

  delete from public.tastecard_events where at < now() - interval '2 days';
  return v_count;
end;
$$;

revoke all on function public.tastecard_cleanup_expired() from public;
grant execute on function public.tastecard_cleanup_expired() to authenticated;

-- ------------------------------------------------------------
-- 11. Realtime (카드 변경 구독 — RLS 가 적용됩니다)
-- ------------------------------------------------------------
alter table public.cards replica identity full;

do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    if not exists (
      select 1 from pg_publication_tables
      where pubname = 'supabase_realtime'
        and schemaname = 'public'
        and tablename = 'cards'
    ) then
      alter publication supabase_realtime add table public.cards;
    end if;
  else
    raise notice 'supabase_realtime publication 이 없어 Realtime 등록을 건너뜁니다.';
  end if;
exception when others then
  raise notice 'Realtime 등록을 건너뜁니다: %', sqlerrm;
end $$;

-- ------------------------------------------------------------
-- 12. (선택) 만료 정리를 매일 돌리려면 pg_cron 사용
-- ------------------------------------------------------------
-- select cron.schedule('tastecard-cleanup', '17 4 * * *', $$select public.tastecard_cleanup_expired()$$);
