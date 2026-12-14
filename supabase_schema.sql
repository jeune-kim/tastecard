-- ============================================================
--  TasteCard — Supabase schema  ·  v2.2 (PRIVATE PALATE)
--  ------------------------------------------------------------
--  Supabase Dashboard → SQL Editor 에 이 파일 전체를 붙여넣고 실행하세요.
--  여러 번 다시 실행해도 안전하도록 작성했습니다(idempotent).
--
--  v2.2 정책 (v2.1 → v2.2 에서 달라진 점)
--   · 강제 퇴장(참석자 내보내기)은 "영구 차단"입니다. public.gathering_bans 에
--     (gathering_id, user_id) 를 남기고, 차단된 사용자는 초대 토큰이 재발급되어도
--     다시 입장할 수 없습니다(42501 / member_banned).
--   · 차단 등록은 tastecard_kick_member 안에서 카드·민감정보 삭제, 멤버 제거와
--     같은 트랜잭션으로 처리합니다(일부만 반영되는 상태가 없음).
--   · 입장 RPC 는 토큰·정원 검사보다 먼저 차단을 확인합니다.
--   · 자발적 탈퇴(tastecard_leave_gathering)는 차단을 만들지 않습니다.
--   · 방장은 tastecard_unban_member 로 차단을 해제할 수 있습니다(해제하면 다시 입장 가능).
--   · 모임 삭제 시 차단 기록도 cascade 로 함께 사라집니다.
--   · 차단 목록은 방장만 읽고 지울 수 있습니다(tastecard_is_host).
--
--  v2.1 보안 모델 (v2 → v2.1 에서 달라진 점)
--   · v1 의 SECURITY DEFINER RPC(tastecard_save_card(uuid,text,jsonb) 등)와
--     client_id 컬럼을 파일 첫 부분에서 명시적으로 제거합니다.
--   · 개인정보(연락처·알레르기)는 public.cards 가 아니라 public.card_private 에
--     저장합니다. cards 에는 민감정보가 남지 않으므로 Realtime 구독으로도
--     새어 나가지 않습니다. card_private 는 "카드 주인이 모임방 공유에 동의한
--     경우"에만 멤버에게 보입니다(RLS). 철회하면 즉시 빈 값이 됩니다.
--   · 카드 저장 RPC 는 p_consent=true 가 아니면 거부합니다.
--     방장도 모임 생성 시 자동 동의되지 않고, 첫 카드 저장 때 동의해야 합니다.
--   · 알레르기 '없음' 과 알레르기 항목이 동시에 오면 조용히 지우지 않고
--     에러(22023)로 거부합니다. 데이터 유실 방지.
--   · '술을 마시지 않아요' + '논알코올' 칩은 함께 허용됩니다(주류만 제거).
--   · 모임 입장은 gatherings 행 FOR UPDATE 잠금으로 정원 경쟁 상태를 막고,
--     Rate Limit 은 사용자·행동 단위 advisory 트랜잭션 잠금으로 원자화합니다.
--   · 방장 토큰 재발급 / 참석자 내보내기 / 본인 탈퇴 RPC 추가.
--   · 만료 정리(tastecard_cleanup_expired)는 service_role 전용입니다.
--   · 모든 public 함수의 PUBLIC/anon 실행 권한을 파일 끝에서 일괄 회수합니다.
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
-- 0-b. v1 잔재 명시적 제거 (실서비스 연결 전 필수)
--      v1 은 client_id 를 신뢰했고, 함수가 PUBLIC 에 열려 있었습니다.
--      → v1 시그니처를 지우고, v2 초기 시그니처(동의 인자 이전)도 지웁니다.
--      → 이 후 v1 서명 호출은 42883(undefined_function) 으로 실패합니다.
-- ------------------------------------------------------------
drop function if exists public.tastecard_save_card(uuid, text, jsonb);
drop function if exists public.tastecard_delete_card(uuid, text);
drop function if exists public.tastecard_save_card(uuid, jsonb);

-- v1 은 브라우저가 만든 client_id 로 소유권을 판단했습니다. 컬럼 자체를 없앱니다.
alter table if exists public.cards drop column if exists client_id;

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

-- cards 에는 민감정보(연락처·알레르기)를 저장하지 않습니다 → card_private.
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
  role         text not null default '',
  theme        text not null default 'ivory',
  consent_shared boolean not null default false,
  consent_version text,
  consented_at timestamptz,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);

-- 민감정보 전용 테이블. 카드 주인과, "주인이 공유에 동의한 모임방 멤버"만 읽습니다.
create table if not exists public.card_private (
  card_id      uuid primary key references public.cards(id) on delete cascade,
  gathering_id uuid not null references public.gatherings(id) on delete cascade,
  owner_id     uuid not null,
  contact      text not null default '',
  allergies    text[] not null default '{}',
  allergy_none boolean not null default false,
  updated_at   timestamptz not null default now()
);

create table if not exists public.gathering_members (
  gathering_id   uuid not null references public.gatherings(id) on delete cascade,
  user_id        uuid not null,
  role           text not null default 'guest',
  consent_shared boolean not null default false,
  consent_version text,
  consented_at   timestamptz,
  joined_at      timestamptz not null default now(),
  primary key (gathering_id, user_id)
);

-- v2.2: 강제 퇴장(내보내기)된 사용자 — 이 모임방 재입장을 영구 차단합니다.
--   · 방장이 해제(unban)하거나 모임이 삭제되면(cascade) 함께 사라집니다.
--   · 자발적 탈퇴는 여기에 기록하지 않습니다(초대 링크로 다시 들어올 수 있음).
--   · 쓰기는 RPC 만 합니다(INSERT/UPDATE 정책 없음).
create table if not exists public.gathering_bans (
  gathering_id uuid not null references public.gatherings(id) on delete cascade,
  user_id      uuid not null,
  banned_at    timestamptz not null default now(),
  banned_by    uuid not null,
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
-- 2. v1 → v2 → v2.1 컬럼 보강 (기존 데이터가 있는 경우)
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

  -- cards (민감정보 컬럼은 아래에서 card_private 로 옮긴 뒤 제거합니다)
  alter table public.cards add column if not exists owner_id uuid;
  alter table public.cards add column if not exists schema_version int not null default 2;
  alter table public.cards add column if not exists notes text[] not null default '{}';
  alter table public.cards add column if not exists "into" text[] not null default '{}';
  alter table public.cards add column if not exists regions text[] not null default '{}';
  alter table public.cards add column if not exists drink_preferences text[] not null default '{}';
  alter table public.cards add column if not exists no_alcohol boolean not null default false;
  alter table public.cards add column if not exists theme text not null default 'ivory';
  alter table public.cards add column if not exists updated_at timestamptz not null default now();
  alter table public.cards add column if not exists consent_shared boolean not null default false;
  alter table public.cards add column if not exists consent_version text;
  alter table public.cards add column if not exists consented_at timestamptz;

  -- gathering_members
  alter table public.gathering_members add column if not exists consent_shared boolean not null default false;
  alter table public.gathering_members add column if not exists consent_version text;
  alter table public.gathering_members add column if not exists consented_at timestamptz;
end $$;

-- v1 행 백필: 접근할 수 없는 임의 owner 를 부여해 "아무나 수정" 상태를 끊습니다.
-- (v1 카드는 #card= 공유 링크로만 열람할 수 있고, 서버 사본은 소유자가 없습니다.)
update public.gatherings set invite_token = replace(gen_random_uuid()::text, '-', '') where invite_token is null;
update public.gatherings set owner_id = gen_random_uuid() where owner_id is null;
update public.cards set owner_id = gen_random_uuid() where owner_id is null;

alter table public.gatherings alter column invite_token set not null;
alter table public.gatherings alter column owner_id set not null;
alter table public.cards alter column owner_id set not null;

-- v2 의 contact/allergies/allergy_none 을 card_private 로 옮기고 cards 에서 제거합니다.
-- (v1 에는 allergies/allergy_none 컬럼이 없으므로 to_jsonb 로 존재 여부와 무관하게 읽습니다.)
do $$
declare
  v_has_contact boolean;
  v_has_allergies boolean;
  v_has_none boolean;
begin
  select exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'cards' and column_name = 'contact'
  ) into v_has_contact;
  select exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'cards' and column_name = 'allergies'
  ) into v_has_allergies;
  select exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'cards' and column_name = 'allergy_none'
  ) into v_has_none;

  if v_has_contact or v_has_allergies or v_has_none then
    execute $sql$
      insert into public.card_private (card_id, gathering_id, owner_id, contact, allergies, allergy_none, updated_at)
      select c.id,
             c.gathering_id,
             c.owner_id,
             coalesce(to_jsonb(c)->>'contact', ''),
             coalesce(
               (select array_agg(v) from jsonb_array_elements_text(coalesce(to_jsonb(c)->'allergies', '[]'::jsonb)) as v),
               '{}'::text[]
             ),
             coalesce((to_jsonb(c)->>'allergy_none')::boolean, false),
             coalesce((to_jsonb(c)->>'updated_at')::timestamptz, now())
        from public.cards c
       where coalesce(to_jsonb(c)->>'contact', '') <> ''
          or jsonb_array_length(coalesce(to_jsonb(c)->'allergies', '[]'::jsonb)) > 0
          or coalesce((to_jsonb(c)->>'allergy_none')::boolean, false)
      on conflict (card_id) do nothing
    $sql$;

    if v_has_contact then
      execute $sql$update public.cards set contact = '' where contact <> ''$sql$;
    end if;
    if v_has_allergies then
      execute $sql$update public.cards set allergies = '{}'::text[] where coalesce(array_length(allergies, 1), 0) > 0$sql$;
    end if;
    if v_has_none then
      execute $sql$update public.cards set allergy_none = false where allergy_none$sql$;
    end if;
  end if;
end $$;

alter table if exists public.cards drop column if exists contact;
alter table if exists public.cards drop column if exists allergies;
alter table if exists public.cards drop column if exists allergy_none;

-- 구버전(v2)의 "자동 동의" 값은 신뢰하지 않습니다 — 동의 문구가 바뀌었으므로 재동의가 필요합니다.
update public.gathering_members set consent_shared = false where consent_version is null;
update public.cards set consent_shared = false where consent_version is null;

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
create index if not exists gathering_bans_user_idx on public.gathering_bans (user_id);
create index if not exists card_private_gathering_idx on public.card_private (gathering_id);
create index if not exists card_private_owner_idx on public.card_private (gathering_id, owner_id);
create index if not exists tastecard_events_user_idx on public.tastecard_events (user_id, action, at desc);

-- ------------------------------------------------------------
-- 3. 공통 헬퍼 — 입력 정제 / 배열 정제 / 동의 / Rate Limit
-- ------------------------------------------------------------

-- 동의 문구 버전. 문구를 바꾸면 이 값을 올려 재동의를 받으세요.
create or replace function public.tastecard_consent_version()
returns text
language sql
immutable
set search_path = public, pg_temp
as $$ select '2026-12-v2.1'::text $$;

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

/**
 * '술을 마시지 않아요' 상태에서도 남겨 둘 수 있는 값만 추립니다.
 * 술은 마시지 않지만 무알코올 맥주·음료 취향은 남길 수 있어야 하기 때문입니다.
 */
create or replace function public.tastecard_only_non_alcohol(p_drinks text[])
returns text[]
language sql
immutable
set search_path = public, pg_temp
as $$
  select coalesce(array_agg(d), '{}'::text[])
    from (
      select d
        from unnest(coalesce(p_drinks, '{}'::text[])) as d
       where d = '논알코올'
          or d like '무알코올%'
          or lower(d) like 'non-alcohol%'
          or lower(d) like 'nonalcohol%'
    ) kept;
$$;

/**
 * Rate Limit — 같은 사용자·행동의 동시 요청을 직렬화합니다.
 * count 와 insert 사이에 다른 요청이 끼어들면 제한을 넘길 수 있으므로,
 * (user, action) 해시 키로 advisory 트랜잭션 잠금을 먼저 잡습니다.
 */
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
  perform pg_advisory_xact_lock(hashtextextended(p_user::text || ':' || p_action, 0));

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

/**
 * RLS 정책용 — 호출자가 이 모임방의 방장인가?
 * SECURITY DEFINER 라서 gatherings 의 RLS 를 다시 타지 않습니다(정책 재귀 방지).
 */
create or replace function public.tastecard_is_host(p_gathering uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
    select 1 from public.gatherings g
     where g.id = p_gathering and g.owner_id = auth.uid()
  );
$$;

/**
 * RLS 정책용 — 카드 주인의 민감정보를 호출자가 읽을 수 있는가?
 *   · 내 카드이면 항상 true
 *   · 같은 모임방 멤버이면서 카드 주인이 공유에 동의했으면 true
 */
create or replace function public.tastecard_can_read_private(p_gathering uuid, p_owner uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select
    auth.uid() is not null
    and (
      auth.uid() = p_owner
      or (
        exists (
          select 1 from public.gathering_members me
           where me.gathering_id = p_gathering and me.user_id = auth.uid()
        )
        and coalesce(
          (select o.consent_shared from public.gathering_members o
            where o.gathering_id = p_gathering and o.user_id = p_owner),
          false
        )
      )
    );
$$;

revoke all on function public.tastecard_clean_text(text, int)      from public;
revoke all on function public.tastecard_clean_array(jsonb, int, int) from public;
revoke all on function public.tastecard_only_non_alcohol(text[])   from public;
revoke all on function public.tastecard_consent_version()          from public;
revoke all on function public.tastecard_rate_check(uuid, text, int, interval) from public;
revoke all on function public.tastecard_require_uid() from public;
revoke all on function public.tastecard_is_host(uuid) from public;
revoke all on function public.tastecard_can_read_private(uuid, uuid) from public;

grant execute on function public.tastecard_clean_text(text, int)      to authenticated;
grant execute on function public.tastecard_clean_array(jsonb, int, int) to authenticated;
grant execute on function public.tastecard_consent_version()          to authenticated;
grant execute on function public.tastecard_is_host(uuid)              to authenticated;
grant execute on function public.tastecard_can_read_private(uuid, uuid) to authenticated;

-- ------------------------------------------------------------
-- 4. Row Level Security
--    · SELECT 만 허용. 쓰기 정책은 하나도 만들지 않습니다(전부 RPC).
--    · 보이는 범위 = 내가 멤버인 모임방 / 그 모임방의 카드.
--    · card_private = 내 카드, 또는 주인이 동의한 모임방의 멤버.
-- ------------------------------------------------------------
alter table public.gatherings         enable row level security;
alter table public.cards              enable row level security;
alter table public.card_private       enable row level security;
alter table public.gathering_members  enable row level security;
alter table public.gathering_bans     enable row level security;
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

drop policy if exists "owner or consented members can read card private" on public.card_private;
create policy "owner or consented members can read card private"
  on public.card_private for select
  to authenticated
  using (public.tastecard_can_read_private(card_private.gathering_id, card_private.owner_id));

drop policy if exists "members can read their own membership" on public.gathering_members;
drop policy if exists "members and hosts can read membership" on public.gathering_members;
create policy "members and hosts can read membership"
  on public.gathering_members for select
  to authenticated
  using (
    user_id = auth.uid()
    or public.tastecard_is_host(gathering_members.gathering_id)
  );

-- 차단 목록 — 방장만 읽고 지웁니다. 일반 참석자(멤버)도 볼 수 없습니다.
drop policy if exists "hosts can read bans" on public.gathering_bans;
create policy "hosts can read bans"
  on public.gathering_bans for select
  to authenticated
  using (public.tastecard_is_host(gathering_bans.gathering_id));

drop policy if exists "hosts can delete bans" on public.gathering_bans;
create policy "hosts can delete bans"
  on public.gathering_bans for delete
  to authenticated
  using (public.tastecard_is_host(gathering_bans.gathering_id));

-- 권한: 읽기만 부여. anon 에게는 아무 권한도 주지 않습니다.
revoke all on public.gatherings        from anon, authenticated;
revoke all on public.cards             from anon, authenticated;
revoke all on public.card_private      from anon, authenticated;
revoke all on public.gathering_members from anon, authenticated;
revoke all on public.gathering_bans    from anon, authenticated;
revoke all on public.tastecard_events  from anon, authenticated;
revoke all on sequence public.tastecard_events_id_seq from anon, authenticated;

grant usage on schema public to authenticated;
grant select on public.gatherings        to authenticated;
grant select on public.cards             to authenticated;
grant select on public.card_private      to authenticated;
grant select on public.gathering_members to authenticated;
grant select, delete on public.gathering_bans to authenticated;

-- 조회용 뷰 — cards + (동의한 범위의) 민감정보.
-- security_invoker 이므로 아래 테이블의 RLS 가 그대로 적용됩니다.
drop view if exists public.cards_view;
create view public.cards_view
with (security_invoker = true)
as
select
  c.id,
  c.gathering_id,
  c.owner_id,
  c.schema_version,
  c.name_ko,
  c.name_en,
  c.likes,
  c.avoids,
  c.notes,
  c."into",
  c.regions,
  c.drink_preferences,
  c.no_alcohol,
  coalesce(p.allergies, '{}'::text[]) as allergies,
  coalesce(p.allergy_none, false)    as allergy_none,
  coalesce(p.contact, '')            as contact,
  c.role,
  c.theme,
  c.consent_shared,
  c.created_at,
  c.updated_at
from public.cards c
left join public.card_private p on p.card_id = c.id;

revoke all on public.cards_view from public, anon, authenticated;
grant select on public.cards_view to authenticated;

-- ------------------------------------------------------------
-- 5. RPC — 모임방 만들기 (방장 등록 + 초대 토큰 발급)
--    v2.1: 방장은 여기서 자동 동의되지 않습니다(첫 카드 저장 때 동의).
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
  values (g.id, v_uid, 'host', false)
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
    'role', 'host',
    'consent_shared', false
  );
end;
$$;

revoke all on function public.tastecard_create_gathering(text, text, int) from public;
grant execute on function public.tastecard_create_gathering(text, text, int) to authenticated;

-- ------------------------------------------------------------
-- 6. RPC — 초대 토큰으로 입장 (멤버 등록)
--    v2.1: 정원 검사 전에 gatherings 행을 FOR UPDATE 로 잠가
--          동시 입장(레이스 컨디션)으로 정원을 넘기지 못하게 합니다.
--    v2.2: 토큰·정원 검사 전에 gathering_bans 를 확인합니다.
--          차단된 사용자는 새 토큰이 발급되어도 들어올 수 없습니다.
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
  v_consent boolean;
  g public.gatherings;
begin
  if v_slug = '' then
    raise exception '초대 링크가 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_link';
  end if;

  -- 같은 모임방으로 동시에 입장 요청이 오면 여기서 직렬화됩니다.
  select * into g from public.gatherings where slug = v_slug for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  select role, consent_shared into v_role, v_consent
    from public.gathering_members
   where gathering_id = g.id and user_id = v_uid;

  if v_role is null then
    -- 종료/만료는 토큰보다 먼저 확인합니다(닫힌 모임은 즉시 거부).
    if g.status is distinct from 'active' then
      raise exception '이미 종료된 모임입니다' using errcode = 'P0001', hint = 'gathering_closed';
    end if;
    if g.expires_at <= now() then
      raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
    end if;

    -- v2.2: 강제 퇴장된 사용자. 토큰이 재발급되어도, 토큰이 틀려도 차단이 먼저입니다.
    -- (이 모임방 행은 위에서 FOR UPDATE 로 잠겨 있으므로, kick 과 동시에 들어온
    --  입장 요청도 차단 등록 전/후 중 하나로 직렬화됩니다.)
    if exists (
      select 1 from public.gathering_bans b
       where b.gathering_id = g.id and b.user_id = v_uid
    ) then
      raise exception '해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다'
        using errcode = '42501', hint = 'member_banned';
    end if;

    if p_invite_token is null or btrim(p_invite_token) = '' or btrim(p_invite_token) <> g.invite_token then
      raise exception '초대 코드가 올바르지 않습니다.' using errcode = '42501', hint = 'invalid_token';
    end if;

    select count(*) into v_members from public.gathering_members where gathering_id = g.id;
    if v_members >= g.max_members then
      raise exception '모임방 정원(%명)이 가득 찼습니다.', g.max_members using errcode = 'P0001', hint = 'gathering_full';
    end if;

    perform public.tastecard_rate_check(v_uid, 'join_gathering', 20, interval '1 hour');

    insert into public.gathering_members (gathering_id, user_id, role, consent_shared, consent_version, consented_at)
    values (
      g.id, v_uid, 'guest', coalesce(p_consent, false),
      case when coalesce(p_consent, false) then public.tastecard_consent_version() else null end,
      case when coalesce(p_consent, false) then now() else null end
    )
    on conflict (gathering_id, user_id) do nothing;
    v_role := 'guest';
    v_consent := coalesce(p_consent, false);
  elsif coalesce(p_consent, false) and coalesce(v_consent, false) is not true then
    -- 이미 멤버인 사람이 이 화면에서 동의를 다시 주는 경우.
    update public.gathering_members
       set consent_shared = true,
           consent_version = public.tastecard_consent_version(),
           consented_at = now()
     where gathering_id = g.id and user_id = v_uid;
    v_consent := true;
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
    'role', v_role,
    'consent_shared', coalesce(v_consent, false)
  );
end;
$$;

revoke all on function public.tastecard_join_gathering(text, text, boolean) from public;
grant execute on function public.tastecard_join_gathering(text, text, boolean) to authenticated;

-- ------------------------------------------------------------
-- 7. RPC — 내 카드 저장
--    멤버 · 동의 · active · Rate Limit · 입력 검증 · 알레르기 모순 거부
-- ------------------------------------------------------------
create or replace function public.tastecard_save_card(
  p_gathering uuid,
  p_payload jsonb,
  p_consent boolean default false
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
  v_consent boolean;
  g public.gatherings;
  r public.cards;
  v_version text := public.tastecard_consent_version();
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

  -- 멤버 확인 + 개인정보 공유 동의(서버 강제)
  if not exists (
    select 1 from public.gathering_members m
     where m.gathering_id = g.id and m.user_id = v_uid
  ) then
    raise exception '모임방에 참여한 사람만 카드를 남길 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  -- 종료/만료가 먼저입니다(닫힌 모임에는 동의를 받지 않습니다).
  if g.status <> 'active' then
    raise exception '종료된 모임방입니다. 카드를 수정할 수 없습니다.' using errcode = 'P0001', hint = 'gathering_closed';
  end if;
  if g.expires_at <= now() then
    raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
  end if;

  select coalesce(m.consent_shared, false) into v_consent
    from public.gathering_members m
   where m.gathering_id = g.id and m.user_id = v_uid;

  if v_consent is not true then
    if not coalesce(p_consent, false) then
      raise exception '개인정보 모임방 내 공유 동의가 필요합니다'
        using errcode = '42501', hint = 'consent_required';
    end if;
    update public.gathering_members
       set consent_shared = true,
           consent_version = v_version,
           consented_at = now()
     where gathering_id = g.id and user_id = v_uid;
    v_consent := true;
  end if;

  perform public.tastecard_rate_check(v_uid, 'save_card', 10, interval '1 minute');

  v_name := public.tastecard_clean_text(p_payload->>'name_ko', 30);
  if v_name = '' then
    raise exception '이름을 입력해 주세요.' using errcode = '22023', hint = 'name_required';
  end if;
  v_name_en := public.tastecard_clean_text(p_payload->>'name_en', 40);
  v_role    := public.tastecard_clean_text(p_payload->>'role', 60);
  v_contact := public.tastecard_clean_text(p_payload->>'contact', 80);

  v_drinks    := public.tastecard_clean_array(p_payload->'drink_preferences', 20, 50);
  v_allergies := public.tastecard_clean_array(p_payload->'allergies', 20, 50);

  -- 알레르기 모순: '없음' 과 항목이 동시에 오면 데이터를 지우지 않고 거부합니다.
  if v_allergy_none and coalesce(array_length(v_allergies, 1), 0) > 0 then
    raise exception '알레르기 항목과 알레르기 없음이 동시에 지정될 수 없습니다'
      using errcode = '22023', hint = 'allergy_conflict';
  end if;

  -- 주류: 술을 마시지 않아도 '논알코올' 계열 취향은 남깁니다.
  if v_no_alcohol then
    v_drinks := public.tastecard_only_non_alcohol(v_drinks);
  elsif coalesce(array_length(v_drinks, 1), 0) > 0 then
    v_no_alcohol := false;
  end if;

  insert into public.cards (
    gathering_id, owner_id, schema_version, name_ko, name_en,
    likes, avoids, notes, "into", regions,
    drink_preferences, no_alcohol,
    role, theme, consent_shared, consent_version, consented_at, updated_at
  ) values (
    g.id, v_uid, 2, v_name, v_name_en,
    public.tastecard_clean_array(p_payload->'likes', 20, 50),
    public.tastecard_clean_array(p_payload->'avoids', 20, 50),
    public.tastecard_clean_array(p_payload->'notes', 20, 50),
    public.tastecard_clean_array(p_payload->'into', 20, 50),
    public.tastecard_clean_array(p_payload->'regions', 20, 50),
    v_drinks, v_no_alcohol,
    v_role,
    case when p_payload->>'theme' = 'obsidian' then 'obsidian' else 'ivory' end,
    true, v_version, now(), now()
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
    role              = excluded.role,
    theme             = excluded.theme,
    consent_shared    = true,
    consent_version   = excluded.consent_version,
    consented_at      = coalesce(public.cards.consented_at, excluded.consented_at),
    updated_at        = now()
  returning * into r;

  -- 민감정보는 별도 테이블에만 저장합니다(RLS 로 보호).
  insert into public.card_private (card_id, gathering_id, owner_id, contact, allergies, allergy_none, updated_at)
  values (r.id, g.id, v_uid, v_contact, v_allergies, v_allergy_none, now())
  on conflict (card_id) do update set
    gathering_id = excluded.gathering_id,
    owner_id     = excluded.owner_id,
    contact      = excluded.contact,
    allergies    = excluded.allergies,
    allergy_none = excluded.allergy_none,
    updated_at   = now();

  return to_jsonb(r) || jsonb_build_object(
    'contact', v_contact,
    'allergies', to_jsonb(v_allergies),
    'allergy_none', v_allergy_none,
    'consent_shared', true
  );
end;
$$;

revoke all on function public.tastecard_save_card(uuid, jsonb, boolean) from public;
grant execute on function public.tastecard_save_card(uuid, jsonb, boolean) to authenticated;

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
-- 9. RPC — 개인정보 공유 동의 철회
--    데이터는 지우지 않고, 상대방에게는 빈 값으로만 보이게 합니다.
-- ------------------------------------------------------------
create or replace function public.tastecard_revoke_consent(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_count int := 0;
begin
  if not exists (select 1 from public.gatherings g where g.id = p_gathering) then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  if not exists (
    select 1 from public.gathering_members m
     where m.gathering_id = p_gathering and m.user_id = v_uid
  ) then
    raise exception '모임방에 참여한 사람만 동의를 관리할 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  update public.gathering_members
     set consent_shared = false, consented_at = null
   where gathering_id = p_gathering and user_id = v_uid;

  update public.cards
     set consent_shared = false, consented_at = null, updated_at = now()
   where gathering_id = p_gathering and owner_id = v_uid;
  get diagnostics v_count = row_count;

  return jsonb_build_object(
    'gathering_id', p_gathering,
    'consent_shared', false,
    'cards_updated', v_count,
    'revoked_at', now()
  );
end;
$$;

revoke all on function public.tastecard_revoke_consent(uuid) from public;
grant execute on function public.tastecard_revoke_consent(uuid) to authenticated;

-- ------------------------------------------------------------
-- 10. RPC — 초대/멤버 관리 (방장 · 본인)
-- ------------------------------------------------------------

-- 방장: 초대 토큰 재발급 (기존 링크 무효화)
create or replace function public.tastecard_rotate_invite_token(p_gathering uuid)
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
    raise exception '방장만 초대 링크를 재발급할 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;

  update public.gatherings
     set invite_token = replace(gen_random_uuid()::text, '-', ''),
         updated_at = now()
   where id = g.id
  returning * into g;

  return jsonb_build_object(
    'id', g.id,
    'slug', g.slug,
    'invite_token', g.invite_token,
    'updated_at', g.updated_at
  );
end;
$$;

-- 방장: 참석자 내보내기 = 영구 차단 (v2.2)
--   카드·민감정보 삭제, 멤버 제거, 차단 등록을 한 트랜잭션 안에서 처리합니다.
--   차단된 사용자는 초대 토큰이 재발급되어도 재입장할 수 없습니다.
create or replace function public.tastecard_kick_member(p_gathering uuid, p_target_user uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  v_count int := 0;
begin
  -- 입장 RPC 와 같은 행을 먼저 잠급니다.
  -- 이 잠금이 없으면 "차단 확인 → (다른 세션의 kick) 차단 등록 → 멤버 등록" 순서로
  -- 빠져나가는 우회가 가능합니다. kick 과 join 은 이 행에서 직렬화됩니다.
  select * into g from public.gatherings where id = p_gathering for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if g.owner_id <> v_uid then
    raise exception '방장만 참석자를 내보낼 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;
  if p_target_user = v_uid then
    raise exception '방장은 내보낼 수 없습니다. 모임을 종료하거나 삭제해 주세요.' using errcode = '42501', hint = 'cannot_kick_host';
  end if;
  if not exists (
    select 1 from public.gathering_members m
     where m.gathering_id = g.id and m.user_id = p_target_user
  ) then
    raise exception '모임방에 없는 참석자입니다.' using errcode = 'P0002', hint = 'target_not_member';
  end if;

  -- 1) 차단 등록 (이미 차단된 사람을 다시 내보내도 무시)
  insert into public.gathering_bans (gathering_id, user_id, banned_at, banned_by)
  values (g.id, p_target_user, now(), v_uid)
  on conflict (gathering_id, user_id) do nothing;

  -- 2) 그 사람의 카드와 민감정보(card_private) 삭제
  delete from public.cards where gathering_id = g.id and owner_id = p_target_user;
  get diagnostics v_count = row_count;
  delete from public.card_private where gathering_id = g.id and owner_id = p_target_user;

  -- 3) 멤버에서 제거
  delete from public.gathering_members where gathering_id = g.id and user_id = p_target_user;

  return jsonb_build_object(
    'gathering_id', g.id,
    'removed_user', p_target_user,
    'cards_deleted', v_count,
    'banned', true
  );
end;
$$;

-- 방장: 차단 해제 (v2.2) — 해제하면 초대 링크로 다시 입장할 수 있습니다.
create or replace function public.tastecard_unban_member(p_gathering uuid, p_target_user uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  v_count int := 0;
begin
  select * into g from public.gatherings where id = p_gathering for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if g.owner_id <> v_uid then
    raise exception '방장만 차단을 해제할 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;

  delete from public.gathering_bans
   where gathering_id = g.id and user_id = p_target_user;
  get diagnostics v_count = row_count;

  return jsonb_build_object(
    'gathering_id', g.id,
    'unbanned_user', p_target_user,
    'unbanned', v_count > 0,
    'unbanned_at', now()
  );
end;
$$;

-- 본인: 모임 탈퇴 (내 카드도 삭제). 방장은 탈퇴 대신 종료/삭제.
-- v2.2: 자발적 탈퇴는 차단(gathering_bans)을 만들지 않습니다.
--       같은 초대 링크로 다시 입장할 수 있습니다.
create or replace function public.tastecard_leave_gathering(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_owner uuid;
  v_count int := 0;
begin
  select owner_id into v_owner from public.gatherings where id = p_gathering;
  if v_owner is null then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if v_owner = v_uid then
    raise exception '방장은 모임을 나갈 수 없습니다. 모임을 종료하거나 삭제해 주세요.' using errcode = '42501', hint = 'host_cannot_leave';
  end if;
  if not exists (
    select 1 from public.gathering_members m
     where m.gathering_id = p_gathering and m.user_id = v_uid
  ) then
    raise exception '모임방에 참여한 사람만 나갈 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  delete from public.cards where gathering_id = p_gathering and owner_id = v_uid;
  get diagnostics v_count = row_count;
  delete from public.gathering_members where gathering_id = p_gathering and user_id = v_uid;

  return jsonb_build_object('gathering_id', p_gathering, 'left', true, 'cards_deleted', v_count);
end;
$$;

revoke all on function public.tastecard_rotate_invite_token(uuid) from public;
revoke all on function public.tastecard_kick_member(uuid, uuid) from public;
revoke all on function public.tastecard_unban_member(uuid, uuid) from public;
revoke all on function public.tastecard_leave_gathering(uuid) from public;
grant execute on function public.tastecard_rotate_invite_token(uuid) to authenticated;
grant execute on function public.tastecard_kick_member(uuid, uuid) to authenticated;
grant execute on function public.tastecard_unban_member(uuid, uuid) to authenticated;
grant execute on function public.tastecard_leave_gathering(uuid) to authenticated;

-- ------------------------------------------------------------
-- 11. RPC — 모임방 종료 / 삭제 (방장만)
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
-- 12. RPC — 만료 정리 (만료 30일 + 7일 뒤 삭제)
--     service_role(또는 DB postgres) 전용. 일반 사용자는 호출할 수 없습니다.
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

revoke all on function public.tastecard_cleanup_expired() from public, anon, authenticated;
grant execute on function public.tastecard_cleanup_expired() to service_role;

-- ------------------------------------------------------------
-- 13. Realtime (카드 변경 구독 — RLS 가 적용됩니다)
--     cards 에는 민감정보가 없습니다(연락처·알레르기는 card_private).
--     앱은 변경 신호만 받고, 실제 값은 cards_view 로 다시 읽습니다.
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
-- 14. 권한 마감 — public 스키마의 모든 함수에서 PUBLIC/anon 실행 권한 회수
--     (위에서 authenticated/service_role 에게 준 권한만 남습니다.)
-- ------------------------------------------------------------
revoke all on all functions in schema public from public, anon;

-- 확장(extension) 소속 함수는 우리 것이 아닙니다. 예를 들어 pgcrypto 가 public 에
-- 설치된 프로젝트에서 crypt()/gen_salt() 의 PUBLIC 권한까지 회수하면 Supabase Auth 의
-- 비밀번호 처리가 깨질 수 있으므로, 확장 함수만 기본값(PUBLIC 실행)으로 되돌립니다.
do $$
declare
  f record;
begin
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p
      join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public'
       and exists (select 1 from pg_depend d where d.objid = p.oid and d.deptype = 'e')
  loop
    begin
      execute format('grant execute on function %s to public', f.sig);
    exception when others then
      null;
    end;
  end loop;
end $$;

-- ------------------------------------------------------------
-- 15. (선택) 만료 정리를 매일 돌리려면 pg_cron 사용
--     이 함수는 service_role 전용이므로 스케줄러는 DB 관리자로 등록합니다.
-- ------------------------------------------------------------
-- create extension if not exists pg_cron;
-- select cron.schedule(
--   'tastecard-cleanup',
--   '17 4 * * *',
--   $$ select public.tastecard_cleanup_expired() $$
-- );
