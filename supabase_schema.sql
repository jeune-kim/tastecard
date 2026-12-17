-- ============================================================
--  TasteCard — Supabase schema  ·  v2.4 (PRIVATE PALATE)
--  ------------------------------------------------------------
--  Supabase Dashboard → SQL Editor 에 이 파일 전체를 붙여넣고 실행하세요.
--  여러 번 다시 실행해도 안전하도록 작성했습니다(idempotent).
--
--  v2.3 은 v2.2 위에 "보안·개인정보·운영 안정성"을 올린 버전입니다.
--  제품(명함 디자인·7개 입력·5개 구획·회원가입 없는 UX)은 바꾸지 않습니다.
--
--  v2.4 는 3단계 — 동의 분리 · 19세 자기확인 · 삭제 코드 · 익명 계정 자동 정리.
--
--  v2.4-1  알레르기 동의를 두 가지로 나눕니다.
--          · allergy_collect_consent — 알레르기 정보의 수집·이용 동의
--          · allergy_share_consent   — 같은 모임방 안에서의 공유 동의
--          서버(RPC)가 네 가지 조합을 강제합니다.
--            수집 X + 공유 X → 저장하지 않음("알레르기 없음" 플래그도 저장 안 함)
--            수집 O + 공유 X → 저장. 나만 볼 수 있음
--            수집 O + 공유 O → 모임방 참석자가 볼 수 있음
--            수집 X + 공유 O → RPC 가 거부(22023 / allergy_consent_invalid)
--          · 공유를 철회하면 즉시 다른 사람에게서 사라집니다(RLS 가 공유 동의만 봄).
--          · 수집을 철회하면 서버의 알레르기 데이터를 삭제하고 공유 동의도 함께 끕니다.
--          · 동의 버전을 v2.4 로 올리고, 부여·철회를 tastecard_consent_events 에 남깁니다.
--          · v2.3 의 consent_allergy 는 두 값의 호환용 미러(수집 AND 공유)로만 유지합니다.
--
--  v2.4-2  19세 이상 자기확인 — adult_confirmed / adult_policy_version.
--          · 신분증·생년월일을 수집하지 않습니다. 서버는 "스스로 확인했다"는 사실만 기록합니다.
--          · Beta 모임 개설·신규 참여 RPC 는 adult_confirmed=true 가 아니면 거부합니다.
--
--  v2.4-3  개인정보 삭제 코드.
--          · 카드를 처음 저장할 때 서버가 고엔트로피 코드를 만들어 한 번만 돌려줍니다
--            (96비트 · gen_random_uuid 기반 · 예: 3f9a-1c2b-77de-40aa-8b51-90cc).
--          · 서버는 코드 원문을 저장하지 않고 salt + SHA-256 해시만 저장합니다.
--          · 코드는 조회·수정·참여 권한을 주지 않습니다. 오직 "이 모임의 내 카드 사본 삭제"만.
--          · 익명 세션을 잃어도 (slug + 코드)로 삭제할 수 있습니다.
--          · 공유 링크·초대 토큰·QR·PNG·응답 로그 어디에도 코드를 넣지 않습니다.
--          · 성공 즉시 코드를 무효화하고, 카드·모임이 삭제되면 함께 사라집니다.
--          · slug 단위 Rate Limit 으로 대입 공격을 늦춥니다.
--
--  v2.4-4  90일 지난 익명 계정 정리 + pg_cron 운영 로그.
--          · tastecard_cron_runs — 작업 이름·시각·상태·삭제 건수·오류 문구만. 개인정보 0.
--          · 모임을 소유하지도, 어떤 모임의 멤버도 아니고, 카드도 없는 90일 지난 익명 계정만.
--          · 모임 개설·입장 RPC 가 auth.users 행에 공유 잠금을 잡아, 정리와 겹쳐도
--            살아 있는 사용자를 지우지 않습니다(for share ↔ for update).
--          · dry-run 을 먼저 돌려 확인한 뒤 실제 삭제를 켭니다.
--          · 매주 월요일 04:27 KST (UTC 일요일 19:27) 실행.
--
--  P0-1  함수 권한을 함수별로 명시합니다.
--        · public 스키마 전체 함수 권한을 일괄 회수하던 코드를 없앴습니다.
--          (Supabase 내부 함수·확장 함수를 건드리지 않기 위해서입니다.)
--        · 내부 전용 함수(rate_check, require_uid, clean_text …)는
--          PUBLIC/anon/authenticated 모두 실행할 수 없습니다.
--        · RLS 정책이 부르는 헬퍼와 공개 RPC만 최소 권한을 줍니다.
--        · 함수 생성 역할의 default privileges 도 닫고, 감사 함수를 둡니다.
--
--  P0-2  개인정보 동의의 단일 출처는 gathering_members 입니다.
--        · cards 에 중복 저장하던 consent_shared/consent_version/consented_at 을
--          마이그레이션에서 정리하고 컬럼을 없앱니다.
--        · RLS·cards_view·앱은 모두 gathering_members 의 상태만 봅니다.
--        · 동의 시각·철회 시각·정책 버전(policy_version)을 함께 남깁니다.
--
--  P0-3  공개 범위를 나눕니다.
--        · 기본 명함 공유(consent_shared) — 모임 참여·카드 저장에 필요
--        · 연락처 공유(consent_contact) — 선택, 기본 비공개
--        · 알레르기 공유(consent_allergy) — 선택, 기본 비공개
--        · 연락처와 알레르기는 서로 다른 테이블(card_contact / card_allergy)에
--          저장하고 각각 RLS 를 겁니다. 한쪽 동의로 다른 쪽이 새지 않습니다.
--        · 민감정보 공유를 거부해도 일반 명함으로 참여할 수 있습니다.
--        · '미입력' / '비공개' / '명시적 없음' 을 allergy_state 로 구분합니다.
--
--  P0-4  외부 재공유 방지는 앱(app.js)에서 처리하고, 서버는 애초에
--        동의하지 않은 값은 API 응답에 담지 않습니다.
--
--  P0-5  무결성·동시성
--        · cards(gathering_id, owner_id) → gathering_members 복합 FK,
--          ON DELETE CASCADE. 멤버가 사라지면 카드도 남지 않습니다.
--        · card_contact/card_allergy → cards 복합 FK, CASCADE.
--        · 모든 RPC 의 잠금 순서를 통일합니다:
--            gatherings 행 → gathering_members 행 → cards/민감정보 행
--        · 동의 철회·카드 저장·강제 퇴장이 서로를 덮어쓰지 못합니다.
--        · 모임 종료/만료 뒤 쓰기 정책을 한 곳(tastecard_gathering_writable)에 모읍니다.
--
--  P0-6  익명 인증·스팸
--        · 앱은 모임 생성·참여 등 인증이 필요한 순간에만 익명 로그인합니다(지연 인증).
--        · 입장 시도는 반드시 tastecard_begin_join_attempt 로 먼저 기록합니다.
--          실패한 시도도 별도 트랜잭션에 남아 제한 횟수에 포함됩니다.
--        · 잘못된 토큰은 모임 행 잠금을 잡기 전에 거부하고, 잠금 뒤 다시 검증합니다.
--
--  P0-7  초대 토큰은 gathering_invites 로 옮겼습니다.
--        · 일반 참석자는 토큰을 SELECT 할 수 없습니다(RLS: 방장만).
--        · 방장만 재발급할 수 있고, 강제 퇴장 때 토큰도 함께 재발급합니다.
--
--  P0-8  보존·자동 삭제
--        · 모임 종료 시 민감정보(card_contact/card_allergy)를 즉시 삭제합니다.
--        · 만료(30일) 시 민감정보 삭제, 만료 7일 뒤 모임 자체를 정리합니다.
--        · pg_cron 등록 SQL·정리 RPC·오래된 익명 계정 정리 정책을 포함합니다.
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
-- 0-b. v1 잔재 명시적 제거
--      v1 은 client_id 를 신뢰했고, 함수가 PUBLIC 에 열려 있었습니다.
--      → v1 시그니처를 지우고, v2 초기 시그니처도 지웁니다.
-- ------------------------------------------------------------
drop function if exists public.tastecard_save_card(uuid, text, jsonb);
drop function if exists public.tastecard_delete_card(uuid, text);
drop function if exists public.tastecard_save_card(uuid, jsonb);

-- 구버전 입장/저장 시그니처. (v2.3 은 인자 기본값으로 3인자 호출도 받습니다)
drop function if exists public.tastecard_join_gathering(text, text, boolean);
drop function if exists public.tastecard_save_card(uuid, jsonb, boolean);

-- v2.4 시그니처 변경 — 예전 시그니처를 남기면 PostgREST 가 어느 함수를 부를지 모호해집니다.
drop function if exists public.tastecard_set_consent(uuid, boolean, boolean, boolean);
drop function if exists public.tastecard_save_card(uuid, jsonb, boolean, boolean, boolean);
drop function if exists public.tastecard_join_gathering(text, text, boolean, boolean, boolean, uuid);
drop function if exists public.tastecard_create_gathering(text, text, int);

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
  status         text not null default 'active',
  max_members    int  not null default 30,
  expires_at     timestamptz not null default (now() + interval '30 days'),
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);

-- cards 에는 민감정보도, 동의 상태도 저장하지 않습니다.
--   동의의 단일 출처 = gathering_members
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
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);

-- 연락처 — 주인과, 주인이 연락처 공유에 동의한 모임방 멤버만.
create table if not exists public.card_contact (
  card_id      uuid primary key references public.cards(id) on delete cascade,
  gathering_id uuid not null references public.gatherings(id) on delete cascade,
  owner_id     uuid not null,
  contact      text not null default '',
  updated_at   timestamptz not null default now()
);

-- 알레르기 — 주인과, 주인이 알레르기 공유에 동의한 모임방 멤버만.
-- allergy_none=true 는 "명시적으로 없음", 행이 없거나 비어 있으면 미입력입니다.
create table if not exists public.card_allergy (
  card_id      uuid primary key references public.cards(id) on delete cascade,
  gathering_id uuid not null references public.gatherings(id) on delete cascade,
  owner_id     uuid not null,
  allergies    text[] not null default '{}',
  allergy_none boolean not null default false,
  updated_at   timestamptz not null default now()
);

-- 동의의 단일 출처.
--   consent_shared  : 기본 명함(이름·취향) 모임방 공유 — 카드 저장에 필요
--   consent_contact : 연락처 공유 — 선택
--   consent_allergy : 알레르기 공유 — 선택
create table if not exists public.gathering_members (
  gathering_id   uuid not null references public.gatherings(id) on delete cascade,
  user_id        uuid not null,
  role           text not null default 'guest',
  consent_shared boolean not null default false,
  consent_contact boolean not null default false,
  consent_allergy boolean not null default false,
  -- v2.4: 알레르기 동의를 수집/이용(collect)과 모임 내 공유(share)로 나뉩니다.
  allergy_collect_consent boolean not null default false,
  allergy_share_consent   boolean not null default false,
  allergy_collect_consented_at timestamptz,
  allergy_share_consented_at   timestamptz,
  -- v2.4: 19세 이상 자기확인(신분증·생년월일 수집 없음)
  adult_confirmed     boolean not null default false,
  adult_confirmed_at  timestamptz,
  adult_policy_version text,
  consent_version text,
  policy_version  text,
  consented_at    timestamptz,
  contact_consented_at timestamptz,
  allergy_consented_at timestamptz,
  revoked_at      timestamptz,
  joined_at       timestamptz not null default now(),
  primary key (gathering_id, user_id)
);

-- v2.2: 강제 퇴장(내보내기)된 사용자 — 재입장을 영구 차단합니다.
create table if not exists public.gathering_bans (
  gathering_id uuid not null references public.gatherings(id) on delete cascade,
  user_id      uuid not null,
  banned_at    timestamptz not null default now(),
  banned_by    uuid not null,
  primary key (gathering_id, user_id)
);

-- v2.3: 초대 토큰 분리 — 방장만 읽습니다(RLS). 일반 참석자 API 에는 나오지 않습니다.
create table if not exists public.gathering_invites (
  gathering_id uuid primary key references public.gatherings(id) on delete cascade,
  invite_token text not null unique,
  created_at   timestamptz not null default now(),
  rotated_at   timestamptz
);

-- Rate Limit 근거. subject_key 는 'user:<uuid>' 또는 'slug:<slug>' 입니다.
create table if not exists public.tastecard_events (
  id      bigserial primary key,
  user_id uuid,
  subject_key text not null default '',
  action  text not null,
  at      timestamptz not null default now()
);

-- v2.3: 입장 시도 기록. begin_join_attempt 가 별도 트랜잭션으로 먼저 남깁니다.
--   실패한 입장도 이 행이 남아 제한 횟수에 포함됩니다.
create table if not exists public.tastecard_join_attempts (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null,
  slug       text not null default '',
  at         timestamptz not null default now(),
  used_at    timestamptz,
  result     text not null default 'pending'
);

-- v2.3: 동의 변경 감사 기록(개인정보 책임). 서비스 역할만 읽습니다.
create table if not exists public.tastecard_consent_events (
  id           bigserial primary key,
  gathering_id uuid,
  user_id      uuid,
  action       text not null,
  field        text not null default '',
  from_value   boolean,
  to_value     boolean,
  policy_version text,
  at           timestamptz not null default now()
);

-- v2.3: v2.2 → v2.3 동의 불일치 해소 기록(마이그레이션 감사).
create table if not exists public.tastecard_consent_migrations (
  id           bigserial primary key,
  gathering_id uuid,
  user_id      uuid,
  member_value boolean,
  card_value   boolean,
  resolved     boolean,
  at           timestamptz not null default now()
);

-- v2.4: 개인정보 삭제 코드 — 코드 원문은 저장하지 않습니다(salt + SHA-256 해시만).
--   · 카드 1장에 코드 1개. 카드·모임이 삭제되면 FK CASCADE 로 함께 사라집니다.
--   · 코드는 조회·수정·참여 권한이 없습니다. 오직 이 카드 사본 삭제에만 쓰입니다.
create table if not exists public.card_deletion_codes (
  card_id      uuid primary key references public.cards(id) on delete cascade,
  gathering_id uuid not null references public.gatherings(id) on delete cascade,
  owner_id     uuid not null,
  code_hash    text not null,
  salt         text not null,
  created_at   timestamptz not null default now(),
  rotated_at   timestamptz,
  constraint card_deletion_codes_code_hash_key unique (code_hash)
);

create index if not exists card_deletion_codes_gathering_idx
  on public.card_deletion_codes (gathering_id);

-- v2.4: 삭제 코드 시도 기록 — 실패한 대입도 제한 횟수에 포함합니다.
--   · 코드 원문·카드 내용은 남기지 않습니다. slug 와 시각, 소비 여부만.
create table if not exists public.tastecard_delete_attempts (
  id      uuid primary key default gen_random_uuid(),
  user_id uuid,
  slug    text not null default '',
  at      timestamptz not null default now(),
  used_at timestamptz,
  result  text not null default 'pending'
);

create index if not exists tastecard_delete_attempts_slug_idx
  on public.tastecard_delete_attempts (slug, at desc);

-- v2.4: pg_cron 운영 로그 — 개인정보를 담지 않습니다.
--   작업 이름 · 실행 시각 · 상태 · 삭제 건수 · 오류 문구뿐입니다.
create table if not exists public.tastecard_cron_runs (
  id            bigserial primary key,
  job           text not null,
  run_at        timestamptz not null default now(),
  status        text not null default 'ok',
  dry_run       boolean not null default false,
  deleted_count int not null default 0,
  error_message text not null default ''
);

create index if not exists tastecard_cron_runs_run_at_idx
  on public.tastecard_cron_runs (run_at desc);

-- ------------------------------------------------------------
-- 2. v1/v2 → v2.3 컬럼 보강 (기존 데이터가 있는 경우)
-- ------------------------------------------------------------
do $$
begin
  -- gatherings
  alter table public.gatherings add column if not exists owner_id uuid;
  alter table public.gatherings add column if not exists status text not null default 'active';
  alter table public.gatherings add column if not exists max_members int not null default 30;
  alter table public.gatherings add column if not exists expires_at timestamptz not null default (now() + interval '30 days');
  alter table public.gatherings add column if not exists updated_at timestamptz not null default now();
  alter table public.gatherings alter column default_region set default '';

  -- cards (민감정보 컬럼은 아래에서 새 테이블로 옮긴 뒤 제거합니다)
  alter table public.cards add column if not exists owner_id uuid;
  alter table public.cards add column if not exists schema_version int not null default 2;
  alter table public.cards add column if not exists notes text[] not null default '{}';
  alter table public.cards add column if not exists "into" text[] not null default '{}';
  alter table public.cards add column if not exists regions text[] not null default '{}';
  alter table public.cards add column if not exists drink_preferences text[] not null default '{}';
  alter table public.cards add column if not exists no_alcohol boolean not null default false;
  alter table public.cards add column if not exists theme text not null default 'ivory';
  alter table public.cards add column if not exists updated_at timestamptz not null default now();

  -- gathering_members
  alter table public.gathering_members add column if not exists consent_shared boolean not null default false;
  alter table public.gathering_members add column if not exists consent_contact boolean not null default false;
  alter table public.gathering_members add column if not exists consent_allergy boolean not null default false;
  alter table public.gathering_members add column if not exists consent_version text;
  alter table public.gathering_members add column if not exists policy_version text;
  alter table public.gathering_members add column if not exists consented_at timestamptz;
  alter table public.gathering_members add column if not exists contact_consented_at timestamptz;
  alter table public.gathering_members add column if not exists allergy_consented_at timestamptz;
  alter table public.gathering_members add column if not exists revoked_at timestamptz;

  -- v2.4: 알레르기 동의 분리 · 19세 자기확인
  alter table public.gathering_members add column if not exists allergy_collect_consent boolean not null default false;
  alter table public.gathering_members add column if not exists allergy_share_consent boolean not null default false;
  alter table public.gathering_members add column if not exists allergy_collect_consented_at timestamptz;
  alter table public.gathering_members add column if not exists allergy_share_consented_at timestamptz;
  alter table public.gathering_members add column if not exists adult_confirmed boolean not null default false;
  alter table public.gathering_members add column if not exists adult_confirmed_at timestamptz;
  alter table public.gathering_members add column if not exists adult_policy_version text;

  -- tastecard_events
  alter table public.tastecard_events add column if not exists subject_key text not null default '';
end $$;

-- v1 행 백필: 접근할 수 없는 임의 owner 를 부여해 "아무나 수정" 상태를 끊습니다.
update public.gatherings set owner_id = gen_random_uuid() where owner_id is null;
update public.cards set owner_id = gen_random_uuid() where owner_id is null;

alter table public.gatherings alter column owner_id set not null;
alter table public.cards alter column owner_id set not null;

-- 2-a. 초대 토큰을 gathering_invites 로 옮기고 gatherings 컬럼을 없앱니다.
do $$
begin
  if exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'gatherings' and column_name = 'invite_token'
  ) then
    execute $sql$
      insert into public.gathering_invites (gathering_id, invite_token, created_at)
      select g.id,
             coalesce(nullif(g.invite_token, ''), replace(gen_random_uuid()::text, '-', '')),
             coalesce(g.created_at, now())
        from public.gatherings g
      on conflict (gathering_id) do nothing
    $sql$;
    execute 'alter table public.gatherings drop column if exists invite_token';
  end if;

  -- 토큰이 없는 모임(새로 만든 v1 호환 행)도 채웁니다.
  insert into public.gathering_invites (gathering_id, invite_token)
  select g.id, replace(gen_random_uuid()::text, '-', '')
    from public.gatherings g
   where not exists (select 1 from public.gathering_invites i where i.gathering_id = g.id)
  on conflict (gathering_id) do nothing;
end $$;

-- 2-b. v2.2 의 card_private 를 card_contact / card_allergy 로 옮기고 제거합니다.
do $$
declare
  v_has_private boolean;
  v_has_contact_col boolean;
  v_has_allergies_col boolean;
  v_has_none_col boolean;
begin
  select exists (
    select 1 from information_schema.tables
     where table_schema = 'public' and table_name = 'card_private'
  ) into v_has_private;

  if v_has_private then
    execute $sql$
      insert into public.card_contact (card_id, gathering_id, owner_id, contact, updated_at)
      select p.card_id, p.gathering_id, p.owner_id, coalesce(p.contact, ''), coalesce(p.updated_at, now())
        from public.card_private p
      on conflict (card_id) do nothing
    $sql$;
    execute $sql$
      insert into public.card_allergy (card_id, gathering_id, owner_id, allergies, allergy_none, updated_at)
      select p.card_id, p.gathering_id, p.owner_id,
             coalesce(p.allergies, '{}'::text[]), coalesce(p.allergy_none, false), coalesce(p.updated_at, now())
        from public.card_private p
      on conflict (card_id) do nothing
    $sql$;
    execute 'drop table if exists public.card_private';
  end if;

  -- v1/v2 초기 스키마: cards 에 직접 있던 contact/allergies/allergy_none
  select exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'cards' and column_name = 'contact'
  ) into v_has_contact_col;
  select exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'cards' and column_name = 'allergies'
  ) into v_has_allergies_col;
  select exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'cards' and column_name = 'allergy_none'
  ) into v_has_none_col;

  if v_has_contact_col or v_has_allergies_col or v_has_none_col then
    execute $sql$
      insert into public.card_contact (card_id, gathering_id, owner_id, contact, updated_at)
      select c.id, c.gathering_id, c.owner_id,
             coalesce(to_jsonb(c)->>'contact', ''), coalesce((to_jsonb(c)->>'updated_at')::timestamptz, now())
        from public.cards c
       where coalesce(to_jsonb(c)->>'contact', '') <> ''
      on conflict (card_id) do nothing
    $sql$;
    execute $sql$
      insert into public.card_allergy (card_id, gathering_id, owner_id, allergies, allergy_none, updated_at)
      select c.id, c.gathering_id, c.owner_id,
             coalesce(
               (select array_agg(v) from jsonb_array_elements_text(coalesce(to_jsonb(c)->'allergies', '[]'::jsonb)) as v),
               '{}'::text[]
             ),
             coalesce((to_jsonb(c)->>'allergy_none')::boolean, false),
             coalesce((to_jsonb(c)->>'updated_at')::timestamptz, now())
        from public.cards c
       where jsonb_array_length(coalesce(to_jsonb(c)->'allergies', '[]'::jsonb)) > 0
          or coalesce((to_jsonb(c)->>'allergy_none')::boolean, false)
      on conflict (card_id) do nothing
    $sql$;
    if v_has_contact_col then execute 'update public.cards set contact = '''' where contact <> '''' '; end if;
    if v_has_allergies_col then execute 'update public.cards set allergies = ''{}''::text[] where coalesce(array_length(allergies, 1), 0) > 0'; end if;
    if v_has_none_col then execute 'update public.cards set allergy_none = false where allergy_none'; end if;
  end if;

  execute 'alter table if exists public.cards drop column if exists contact';
  execute 'alter table if exists public.cards drop column if exists allergies';
  execute 'alter table if exists public.cards drop column if exists allergy_none';
end $$;

-- 2-c. 동의 중복 저장 해소 — SSOT 는 gathering_members.
do $$
begin
  if exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'cards' and column_name = 'consent_shared'
  ) then
    -- 불일치를 기록합니다(개인정보 감사).
    execute $sql$
      insert into public.tastecard_consent_migrations (gathering_id, user_id, member_value, card_value, resolved)
      select c.gathering_id, c.owner_id, m.consent_shared, c.consent_shared,
             case
               when m.consent_version is null and c.consent_version is not null then c.consent_shared
               else m.consent_shared
             end
        from public.cards c
        join public.gathering_members m
          on m.gathering_id = c.gathering_id and m.user_id = c.owner_id
       where m.consent_shared is distinct from c.consent_shared
    $sql$;

    -- 멤버에 동의 기록이 아예 없고 카드에만 있으면 카드의 동의를 멤버로 옮깁니다.
    execute $sql$
      update public.gathering_members m
         set consent_shared = c.consent_shared,
             consent_version = c.consent_version,
             policy_version = coalesce(m.policy_version, c.consent_version),
             consented_at = c.consented_at
        from public.cards c
       where m.gathering_id = c.gathering_id
         and m.user_id = c.owner_id
         and m.consent_version is null
         and c.consent_version is not null
    $sql$;

    -- 충돌(양쪽에 기록이 있는데 다름)은 더 제한적인 멤버 값(false)을 유지합니다.
    -- 충돌(양쪽에 기록이 있는데 다름)은 개인정보 보호를 위해 false 로 내립니다.
    execute $sql$
      update public.gathering_members m
         set consent_shared = false,
             consented_at = null
        from public.cards c
       where m.gathering_id = c.gathering_id
         and m.user_id = c.owner_id
         and m.consent_version is not null
         and c.consent_version is not null
         and m.consent_shared = true
         and c.consent_shared = false
    $sql$;

    execute 'alter table public.cards drop column if exists consent_shared';
    execute 'alter table public.cards drop column if exists consent_version';
    execute 'alter table public.cards drop column if exists consented_at';
  end if;
end $$;

-- v2 의 "자동 동의" 값은 신뢰하지 않습니다 — 동의 문구가 바뀌었으므로 재동의가 필요합니다.
update public.gathering_members set consent_shared = false where consent_version is null;

-- 2-d. 멤버가 없는 카드는 카드 소유자를 멤버로 보강합니다.
--      (v1 카드는 임의 owner 라 로그인할 수 없지만, 카드가 고아가 되지 않게 합니다.)
insert into public.gathering_members (gathering_id, user_id, role, consent_shared)
select c.gathering_id, c.owner_id, 'guest', false
  from public.cards c
 where not exists (
   select 1 from public.gathering_members m
    where m.gathering_id = c.gathering_id and m.user_id = c.owner_id
 )
on conflict (gathering_id, user_id) do nothing;

-- v1 제약/인덱스 정리
alter table public.cards drop constraint if exists cards_gathering_client_key;
drop index if exists public.cards_gathering_client_idx;

-- 2-e. 제약
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'cards_gathering_owner_key' and conrelid = 'public.cards'::regclass
  ) then
    alter table public.cards add constraint cards_gathering_owner_key unique (gathering_id, owner_id);
  end if;

  -- 복합 FK 의 대상이 되는 유니크 키
  if not exists (
    select 1 from pg_constraint
    where conname = 'cards_id_gathering_owner_key' and conrelid = 'public.cards'::regclass
  ) then
    alter table public.cards add constraint cards_id_gathering_owner_key unique (id, gathering_id, owner_id);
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

  -- P0-5: 카드는 반드시 그 모임방의 멤버여야 합니다. 멤버가 사라지면 카드도 사라집니다.
  if not exists (
    select 1 from pg_constraint
    where conname = 'cards_membership_fkey' and conrelid = 'public.cards'::regclass
  ) then
    alter table public.cards
      add constraint cards_membership_fkey
      foreign key (gathering_id, owner_id)
      references public.gathering_members (gathering_id, user_id)
      on delete cascade;
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'card_contact_card_fkey' and conrelid = 'public.card_contact'::regclass
  ) then
    alter table public.card_contact
      add constraint card_contact_card_fkey
      foreign key (card_id, gathering_id, owner_id)
      references public.cards (id, gathering_id, owner_id)
      on delete cascade;
  end if;

  if not exists (
    select 1 from pg_constraint
    where conname = 'card_allergy_card_fkey' and conrelid = 'public.card_allergy'::regclass
  ) then
    alter table public.card_allergy
      add constraint card_allergy_card_fkey
      foreign key (card_id, gathering_id, owner_id)
      references public.cards (id, gathering_id, owner_id)
      on delete cascade;
  end if;
end $$;

create index if not exists cards_gathering_created_idx on public.cards (gathering_id, created_at);
create index if not exists gatherings_slug_idx on public.gatherings (slug);
create index if not exists gatherings_owner_idx on public.gatherings (owner_id, created_at desc);
create index if not exists gatherings_expires_idx on public.gatherings (expires_at);
create index if not exists gathering_members_user_idx on public.gathering_members (user_id);
create index if not exists gathering_bans_user_idx on public.gathering_bans (user_id);
create index if not exists card_contact_gathering_idx on public.card_contact (gathering_id);
create index if not exists card_allergy_gathering_idx on public.card_allergy (gathering_id);
create index if not exists tastecard_events_key_idx on public.tastecard_events (subject_key, action, at desc);
create index if not exists tastecard_events_user_idx on public.tastecard_events (user_id, action, at desc);
create index if not exists tastecard_join_attempts_user_idx on public.tastecard_join_attempts (user_id, at desc);
create index if not exists tastecard_join_attempts_slug_idx on public.tastecard_join_attempts (slug, at desc);
create index if not exists tastecard_consent_events_user_idx on public.tastecard_consent_events (user_id, at desc);

-- ------------------------------------------------------------
-- 2-f. v2.3 → v2.4 마이그레이션
--    · v2.3 의 알레르기 공유 동의(consent_allergy=true)는 이미 "모임 안에서 보이는"
--      동의였으므로 수집·이용과 모임 내 공유 둘 다로 옮깁니다(보수적으로 넓히지 않음).
--    · 19세 자기확인은 기존 행에 소급하지 않습니다(false 유지 — Beta 이전 데이터는 테스트뿐).
-- ------------------------------------------------------------
update public.gathering_members
   set allergy_collect_consent = true,
       allergy_share_consent = true,
       allergy_collect_consented_at = coalesce(allergy_collect_consented_at, allergy_consented_at, now()),
       allergy_share_consented_at = coalesce(allergy_share_consented_at, allergy_consented_at, now())
 where coalesce(consent_allergy, false) = true
   and coalesce(allergy_collect_consent, false) = false
   and coalesce(allergy_share_consent, false) = false;

-- 수집 동의가 없는 행은 공유 동의도 가질 수 없습니다(서버 규칙과 같은 상태로 맞춥니다).
update public.gathering_members
   set allergy_share_consent = false,
       consent_allergy = false
 where coalesce(allergy_collect_consent, false) = false
   and (coalesce(allergy_share_consent, false) = true or coalesce(consent_allergy, false) = true);

-- 호환용 미러: consent_allergy = 수집 AND 공유.
create or replace function public.tastecard_sync_allergy_consent()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  if coalesce(new.allergy_share_consent, false) and not coalesce(new.allergy_collect_consent, false) then
    raise exception '알레르기 수집·이용 동의 없이 모임 내 공유 동의만 켤 수 없습니다'
      using errcode = '22023', hint = 'allergy_consent_invalid';
  end if;
  new.consent_allergy := coalesce(new.allergy_collect_consent, false) and coalesce(new.allergy_share_consent, false);
  new.allergy_consented_at := case when coalesce(new.allergy_share_consent, false) then coalesce(new.allergy_share_consented_at, now()) else null end;
  new.allergy_collect_consented_at := case when coalesce(new.allergy_collect_consent, false) then coalesce(new.allergy_collect_consented_at, now()) else null end;
  return new;
end;
$$;

drop trigger if exists tastecard_sync_allergy_consent_trg on public.gathering_members;
create trigger tastecard_sync_allergy_consent_trg
  before insert or update of allergy_collect_consent, allergy_share_consent, allergy_collect_consented_at, allergy_share_consented_at
  on public.gathering_members
  for each row execute function public.tastecard_sync_allergy_consent();

-- 기존 행의 미러도 한 번 맞춥니다(트리거 생성 전 상태 정리).
update public.gathering_members
   set consent_allergy = coalesce(allergy_collect_consent, false) and coalesce(allergy_share_consent, false)
 where coalesce(consent_allergy, false) is distinct from (coalesce(allergy_collect_consent, false) and coalesce(allergy_share_consent, false));

-- ------------------------------------------------------------
-- 3. 공통 헬퍼 — 입력 정제 / 동의 / 쓰기 가능 여부 / Rate Limit
--    내부 전용 함수는 아래 6번 권한 절에서 외부 실행을 막습니다.
-- ------------------------------------------------------------

-- 동의·처리방침 문구 버전. 문구를 바꾸면 이 값을 올려 재동의를 받으세요.
create or replace function public.tastecard_consent_version()
returns text
language sql
immutable
set search_path = public, pg_temp
as $$ select '2026-12-v2.4'::text $$;

-- 19세 자기확인 문구 버전. 문구를 바꾸면 이 값을 올려 다시 확인받으세요.
create or replace function public.tastecard_adult_policy_version()
returns text
language sql
immutable
set search_path = public, pg_temp
as $$ select '2026-12-v2.4'::text $$;

/**
 * 삭제 코드 해시 — 서버는 코드 원문을 저장하지 않습니다.
 *   · salt 는 행마다 다른 값이고, 사용자는 대소문자·하이픈을 달리 적어도 됩니다.
 *   · SHA-256 은 PostgreSQL 11+ 내장 함수입니다(pgcrypto 없이도 동작).
 */
create or replace function public.tastecard_code_hash(p_code text, p_salt text)
returns text
language sql
immutable
set search_path = public, pg_temp
as $$
  select encode(
           sha256(convert_to(coalesce(p_salt, '') || ':' || replace(lower(btrim(coalesce(p_code, ''))), '-', ''), 'UTF8')),
           'hex'
         );
$$;

/**
 * 삭제 코드 생성 — gen_random_uuid() 는 PostgreSQL 내부의 암호학적 난수입니다.
 * 24자리 hex(96비트)를 4자씩 묶어 사람이 옮겨 적기 쉽게 만듭니다.
 * 이 함수는 내부 전용이며, 반환값은 RPC 응답으로 한 번만 나갑니다.
 */
create or replace function public.tastecard_new_deletion_code()
returns text
language plpgsql
volatile
set search_path = public, pg_temp
as $$
declare
  v_hex text;
begin
  v_hex := substr(replace(gen_random_uuid()::text || replace(gen_random_uuid()::text, '-', ''), '-', ''), 1, 24);
  return substr(v_hex, 1, 4) || '-' || substr(v_hex, 5, 4) || '-' || substr(v_hex, 9, 4) || '-' ||
         substr(v_hex, 13, 4) || '-' || substr(v_hex, 17, 4) || '-' || substr(v_hex, 21, 4);
end;
$$;

/** pg_cron·운영 작업 로그 — 개인정보가 아닌 건수·상태만 남깁니다. */
create or replace function public.tastecard_log_cron(
  p_job text,
  p_status text,
  p_dry_run boolean,
  p_deleted int,
  p_error text default ''
)
returns void
language sql
security definer
set search_path = public, pg_temp
as $$
  insert into public.tastecard_cron_runs (job, status, dry_run, deleted_count, error_message)
  values (
    left(coalesce(p_job, 'unknown'), 40),
    left(coalesce(p_status, 'ok'), 20),
    coalesce(p_dry_run, false),
    coalesce(p_deleted, 0),
    left(coalesce(p_error, ''), 300)
  );
$$;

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

/** '술을 마시지 않아요' 상태에서도 남겨 둘 수 있는 값만 추립니다. */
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
 * Rate Limit — 주어진 키(user 또는 slug)의 동시 요청을 직렬화합니다.
 * count 와 insert 사이에 다른 요청이 끼어들면 제한을 넘길 수 있으므로,
 * (key, action) 해시로 advisory 트랜잭션 잠금을 먼저 잡습니다.
 */
create or replace function public.tastecard_rate_check_key(
  p_key text,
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
  v_uid uuid := auth.uid();
begin
  perform pg_advisory_xact_lock(hashtextextended(p_key || ':' || p_action, 0));

  select count(*) into v_count
    from public.tastecard_events
   where subject_key = p_key and action = p_action and at > now() - p_window;

  if v_count >= p_limit then
    raise exception '요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.'
      using errcode = 'P0001', hint = 'rate_limited';
  end if;

  insert into public.tastecard_events (user_id, subject_key, action)
  values (v_uid, p_key, p_action);

  delete from public.tastecard_events where at < now() - interval '30 days';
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
begin
  perform public.tastecard_rate_check_key('user:' || p_user::text, p_action, p_limit, p_window);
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

create or replace function public.tastecard_is_member(p_gathering uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
    select 1 from public.gathering_members m
     where m.gathering_id = p_gathering and m.user_id = auth.uid()
  );
$$;

/**
 * RLS 정책용 — 이 카드를 호출자가 볼 수 있는가?
 *   · 내 카드이면 항상 true
 *   · 같은 모임방 멤버이면서 주인이 '기본 명함 공유'에 동의했으면 true
 * (기본 공유를 철회하면 다른 사람에게는 카드 자체가 사라집니다.)
 */
create or replace function public.tastecard_can_read_card(p_gathering uuid, p_owner uuid)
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
        -- 만료·종료된 모임은 주인 외에는 읽을 수 없습니다(정리 작업 전이라도).
        and exists (
          select 1 from public.gatherings gg
           where gg.id = p_gathering
             and gg.status = 'active'
             and gg.expires_at > now()
        )
        and coalesce(
          (select o.consent_shared from public.gathering_members o
            where o.gathering_id = p_gathering and o.user_id = p_owner),
          false
        )
      )
    );
$$;

/**
 * RLS 정책용 — 이 카드 주인의 '연락처'를 호출자가 읽을 수 있는가?
 *   · 내 카드이면 항상 true
 *   · 같은 모임방 멤버이면서 주인이 연락처 공유에 동의했으면 true
 * (알레르기는 별도 함수 — 한쪽 동의로 다른 쪽이 새지 않게 분리)
 */
create or replace function public.tastecard_can_read_contact(p_gathering uuid, p_owner uuid)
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
        -- 만료·종료된 모임은 주인 외에는 읽을 수 없습니다(정리 작업 전이라도).
        and exists (
          select 1 from public.gatherings gg
           where gg.id = p_gathering
             and gg.status = 'active'
             and gg.expires_at > now()
        )
        and coalesce(
          (select o.consent_contact from public.gathering_members o
            where o.gathering_id = p_gathering and o.user_id = p_owner),
          false
        )
      )
    );
$$;

create or replace function public.tastecard_can_read_allergy(p_gathering uuid, p_owner uuid)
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
        -- 만료·종료된 모임은 주인 외에는 읽을 수 없습니다(정리 작업 전이라도).
        and exists (
          select 1 from public.gatherings gg
           where gg.id = p_gathering
             and gg.status = 'active'
             and gg.expires_at > now()
        )
        -- v2.4: 수집 동의와 모임 내 공유 동의가 모두 있어야 다른 사람이 볼 수 있습니다.
        and coalesce(
          (select (o.allergy_collect_consent and o.allergy_share_consent) from public.gathering_members o
            where o.gathering_id = p_gathering and o.user_id = p_owner),
          false
        )
      )
    );
$$;

/** 모임이 쓰기 가능한가? (종료·만료 정책을 한 곳에) */
create or replace function public.tastecard_gathering_writable(p_status text, p_expires timestamptz)
returns boolean
language sql
immutable
set search_path = public, pg_temp
as $$
  select coalesce(p_status, '') = 'active' and coalesce(p_expires, 'epoch'::timestamptz) > now();
$$;

/** 동의 변경 감사 기록 — 내부 전용. */
create or replace function public.tastecard_log_consent(
  p_gathering uuid,
  p_user uuid,
  p_action text,
  p_field text,
  p_from boolean,
  p_to boolean,
  p_policy text
)
returns void
language sql
security definer
set search_path = public, pg_temp
as $$
  insert into public.tastecard_consent_events
    (gathering_id, user_id, action, field, from_value, to_value, policy_version)
  values (p_gathering, p_user, p_action, coalesce(p_field, ''), p_from, p_to, p_policy);
$$;

-- 공개 정책 정보(처리방침 버전·보존기간·문의처). 개인정보를 담지 않습니다.
--   · 문의처는 config.js 의 PRIVACY.contact 와 함께 운영 전에 채우세요.
create or replace function public.tastecard_policy()
returns jsonb
language sql
immutable
set search_path = public, pg_temp
as $$
  select jsonb_build_object(
    'version', '2026-12-v2.4',
    'adult_policy_version', '2026-12-v2.4',
    'retention_days', 30,
    'grace_days', 7,
    'operator_contact', '',
    'legal_review_pending', true,
    'anon_cleanup_days', 90,
    'deletion_code_enabled', true,
    'updated_at', '2026-12-17T00:00:00Z'
  );
$$;

-- ------------------------------------------------------------
-- 4. Row Level Security
--    · SELECT 만 허용. 쓰기 정책은 만들지 않습니다(전부 RPC).
--    · 보이는 범위 = 내가 멤버인 모임방 / 그 모임방의 카드.
--    · 연락처·알레르기는 각각의 동의에 따라 다른 테이블에서 걸러집니다.
-- ------------------------------------------------------------
alter table public.gatherings                enable row level security;
alter table public.cards                     enable row level security;
alter table public.card_contact              enable row level security;
alter table public.card_allergy              enable row level security;
alter table public.gathering_members         enable row level security;
alter table public.gathering_bans            enable row level security;
alter table public.gathering_invites         enable row level security;
alter table public.tastecard_events          enable row level security;
alter table public.tastecard_join_attempts   enable row level security;
alter table public.tastecard_consent_events  enable row level security;
alter table public.tastecard_consent_migrations enable row level security;
alter table public.card_deletion_codes enable row level security;
alter table public.tastecard_delete_attempts enable row level security;
alter table public.tastecard_cron_runs enable row level security;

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
drop policy if exists "owner or shared cards for members" on public.cards;
create policy "owner or shared cards for members"
  on public.cards for select
  to authenticated
  using (public.tastecard_can_read_card(cards.gathering_id, cards.owner_id));

drop policy if exists "owner or consented members can read card private" on public.card_contact;
drop policy if exists "owner or contact-consented members can read contact" on public.card_contact;
create policy "owner or contact-consented members can read contact"
  on public.card_contact for select
  to authenticated
  using (public.tastecard_can_read_contact(card_contact.gathering_id, card_contact.owner_id));

drop policy if exists "owner or allergy-consented members can read allergy" on public.card_allergy;
create policy "owner or allergy-consented members can read allergy"
  on public.card_allergy for select
  to authenticated
  using (public.tastecard_can_read_allergy(card_allergy.gathering_id, card_allergy.owner_id));

drop policy if exists "members can read their own membership" on public.gathering_members;
drop policy if exists "members and hosts can read membership" on public.gathering_members;
create policy "members and hosts can read membership"
  on public.gathering_members for select
  to authenticated
  using (
    user_id = auth.uid()
    or public.tastecard_is_host(gathering_members.gathering_id)
  );

-- 차단 목록 — 방장만 읽습니다. 해제는 RPC 로만.
drop policy if exists "hosts can read bans" on public.gathering_bans;
drop policy if exists "hosts can delete bans" on public.gathering_bans;
create policy "hosts can read bans"
  on public.gathering_bans for select
  to authenticated
  using (public.tastecard_is_host(gathering_bans.gathering_id));

-- 초대 토큰 — 방장만 읽습니다. 일반 참석자·비멤버는 0행.
drop policy if exists "hosts can read invite token" on public.gathering_invites;
create policy "hosts can read invite token"
  on public.gathering_invites for select
  to authenticated
  using (public.tastecard_is_host(gathering_invites.gathering_id));

-- 권한: 읽기만 부여. anon 에게는 아무 테이블 권한도 주지 않습니다.
revoke all on public.gatherings        from anon, authenticated;
revoke all on public.cards             from anon, authenticated;
revoke all on public.card_contact      from anon, authenticated;
revoke all on public.card_allergy      from anon, authenticated;
revoke all on public.gathering_members from anon, authenticated;
revoke all on public.gathering_bans    from anon, authenticated;
revoke all on public.gathering_invites from anon, authenticated;
revoke all on public.tastecard_events  from anon, authenticated;
revoke all on public.tastecard_join_attempts from anon, authenticated;
revoke all on public.tastecard_consent_events from anon, authenticated;
revoke all on public.tastecard_consent_migrations from anon, authenticated;
revoke all on public.card_deletion_codes from anon, authenticated;
revoke all on public.tastecard_delete_attempts from anon, authenticated;
revoke all on public.tastecard_cron_runs from anon, authenticated;
revoke all on sequence public.tastecard_cron_runs_id_seq from anon, authenticated;
revoke all on sequence public.tastecard_events_id_seq from anon, authenticated;
revoke all on sequence public.tastecard_consent_events_id_seq from anon, authenticated;
revoke all on sequence public.tastecard_consent_migrations_id_seq from anon, authenticated;

grant usage on schema public to authenticated;
grant select on public.gatherings        to authenticated;
grant select on public.cards             to authenticated;
grant select on public.card_contact      to authenticated;
grant select on public.card_allergy      to authenticated;
grant select on public.gathering_members to authenticated;
grant select on public.gathering_bans    to authenticated;
grant select on public.gathering_invites to authenticated;

-- 조회용 뷰 — 카드 + 동의한 범위의 민감정보.
-- security_invoker 이므로 아래 테이블의 RLS 가 그대로 적용됩니다.
--   · contact/allergy 는 RLS 로 행 자체가 안 보이면 빈 값이 됩니다.
--   · allergy_state: 'listed' | 'none' | 'unset' | 'private'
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
  coalesce(ct.contact, '') as contact,
  coalesce(ca.allergies, '{}'::text[]) as allergies,
  coalesce(ca.allergy_none, false) as allergy_none,
  (ct.card_id is not null) as contact_shared,
  (ca.card_id is not null) as allergy_shared,
  case
    -- 행이 없을 때: 주인에게는 '미입력', 다른 사람에게는 '비공개'로 구분합니다.
    when ca.card_id is null then case when c.owner_id = auth.uid() then 'unset' else 'private' end
    when coalesce(ca.allergy_none, false) then 'none'
    when coalesce(array_length(ca.allergies, 1), 0) > 0 then 'listed'
    else 'unset'
  end as allergy_state,
  (select m.consent_shared from public.gathering_members m
    where m.gathering_id = c.gathering_id and m.user_id = c.owner_id) as owner_consent_shared,
  (select m.consent_contact from public.gathering_members m
    where m.gathering_id = c.gathering_id and m.user_id = c.owner_id) as owner_consent_contact,
  (select (m.allergy_collect_consent and m.allergy_share_consent) from public.gathering_members m
    where m.gathering_id = c.gathering_id and m.user_id = c.owner_id) as owner_consent_allergy,
  (select m.allergy_collect_consent from public.gathering_members m
    where m.gathering_id = c.gathering_id and m.user_id = c.owner_id) as owner_consent_allergy_collect,
  (select m.allergy_share_consent from public.gathering_members m
    where m.gathering_id = c.gathering_id and m.user_id = c.owner_id) as owner_consent_allergy_share,
  c.role,
  c.theme,
  c.created_at,
  c.updated_at
from public.cards c
left join public.card_contact ct on ct.card_id = c.id
left join public.card_allergy ca on ca.card_id = c.id;

revoke all on public.cards_view from public, anon, authenticated;
grant select on public.cards_view to authenticated;

-- ------------------------------------------------------------
-- 5. RPC
-- ------------------------------------------------------------

-- 5-1. 모임방 만들기 (방장 등록 + 초대 토큰 발급)
--      v2.3: 토큰은 gathering_invites 에만 저장하고 방장에게만 돌려줍니다.
create or replace function public.tastecard_create_gathering(
  p_title text,
  p_default_region text default '',
  p_max_members int default 30,
  p_adult_confirmed boolean default false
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
  v_adult_policy text := public.tastecard_adult_policy_version();
  g public.gatherings;
  i int;
begin
  -- v2.4: 90일 익명 계정 정리와 동시에 실행되어도 살아 있는 계정을 지우지 않습니다.
  --   정리 작업은 auth.users 행에 FOR UPDATE, 여기서는 FOR SHARE 를 잡습니다.
  if not exists (select 1 from auth.users u where u.id = v_uid for share) then
    raise exception '익명 세션이 만료되었습니다. 페이지를 새로고침해 주세요.'
      using errcode = '28000', hint = 'session_expired';
  end if;

  -- v2.4: Beta 모임 개설은 19세 이상 자기확인이 필요합니다(신분증·생년월일 수집 없음).
  if not coalesce(p_adult_confirmed, false) then
    raise exception '만 19세 이상 자기확인이 필요합니다.'
      using errcode = '22023', hint = 'adult_required';
  end if;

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
      insert into public.gatherings (slug, title, default_region, owner_id, max_members)
      values (v_slug, v_title, v_region, v_uid, v_limit)
      returning * into g;
      exit;
    exception when unique_violation then
      if i = 6 then
        raise exception '모임방 주소를 만들지 못했습니다. 다시 시도해 주세요.' using errcode = 'P0001';
      end if;
    end;
  end loop;

  insert into public.gathering_invites (gathering_id, invite_token)
  values (g.id, v_token);

  insert into public.gathering_members (
    gathering_id, user_id, role, consent_shared,
    adult_confirmed, adult_confirmed_at, adult_policy_version
  ) values (g.id, v_uid, 'host', false, true, now(), v_adult_policy)
  on conflict (gathering_id, user_id) do update
    set role = 'host',
        adult_confirmed = true,
        adult_confirmed_at = coalesce(public.gathering_members.adult_confirmed_at, now()),
        adult_policy_version = v_adult_policy;

  return jsonb_build_object(
    'id', g.id,
    'slug', g.slug,
    'title', g.title,
    'default_region', g.default_region,
    'owner_id', g.owner_id,
    'invite_token', v_token,
    'status', g.status,
    'max_members', g.max_members,
    'expires_at', g.expires_at,
    'created_at', g.created_at,
    'role', 'host',
    'consent_shared', false,
    'consent_contact', false,
    'consent_allergy', false,
    'allergy_collect_consent', false,
    'allergy_share_consent', false,
    'adult_confirmed', true,
    'adult_policy_version', v_adult_policy,
    'policy_version', public.tastecard_consent_version()
  );
end;
$$;

-- 5-2. 입장 시도 기록 — 별도 트랜잭션으로 먼저 커밋됩니다.
--      실패한 초대 요청도 이 기록으로 제한 횟수에 포함됩니다.
create or replace function public.tastecard_begin_join_attempt(p_slug text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_slug text := lower(btrim(coalesce(p_slug, '')));
  v_attempt public.tastecard_join_attempts;
begin
  -- 사용자별: 10분에 10회 (성공·실패 모두)
  perform public.tastecard_rate_check_key('user:' || v_uid::text, 'join_attempt', 10, interval '10 minutes');
  -- 모임별: 10분에 40회 (초대 토큰 대입 공격 완화)
  if v_slug <> '' then
    perform public.tastecard_rate_check_key('slug:' || v_slug, 'join_attempt', 40, interval '10 minutes');
  end if;

  insert into public.tastecard_join_attempts (user_id, slug)
  values (v_uid, v_slug)
  returning * into v_attempt;

  delete from public.tastecard_join_attempts where at < now() - interval '2 days';

  return jsonb_build_object(
    'attempt_id', v_attempt.id,
    'expires_at', now() + interval '5 minutes'
  );
end;
$$;

-- 5-3. 초대 토큰으로 입장 (멤버 등록)
--    · 이미 멤버면 토큰 없이 재동의/조회가 가능합니다.
--    · 신규 입장은 tastecard_begin_join_attempt 로 만든 attempt 가 필요합니다.
--    · 잘못된 토큰은 모임 행 잠금을 잡기 전에 거부합니다(잠금 점유 방지).
--    · 잠금을 잡은 뒤 토큰·차단·정원·상태를 다시 검증합니다.
create or replace function public.tastecard_join_gathering(
  p_slug text,
  p_invite_token text,
  p_consent boolean default false,
  p_contact_consent boolean default null,
  p_allergy_consent boolean default null,
  p_attempt_id uuid default null,
  p_allergy_collect boolean default null,
  p_adult_confirmed boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_slug text := lower(btrim(coalesce(p_slug, '')));
  v_gathering_id uuid;
  v_status text;
  v_expires timestamptz;
  v_token text;
  v_members int;
  v_role text;
  v_m public.gathering_members;
  v_policy text := public.tastecard_consent_version();
  v_adult_policy text := public.tastecard_adult_policy_version();
  v_card_consent boolean;
  v_contact_consent boolean;
  v_allergy_consent boolean;
  v_allergy_collect boolean;
  v_no_allergy_row int := 0;
  g public.gatherings;
begin
  -- v2.4: 90일 익명 계정 정리와 동시에 실행되어도 살아 있는 계정을 지우지 않습니다.
  if not exists (select 1 from auth.users u where u.id = v_uid for share) then
    raise exception '익명 세션이 만료되었습니다. 페이지를 새로고침해 주세요.'
      using errcode = '28000', hint = 'session_expired';
  end if;

  if v_slug = '' then
    raise exception '초대 링크가 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_link';
  end if;

  -- 잠금 없는 사전 확인: 없는 모임/닫힌 모임/잘못된 토큰은 여기서 끝냅니다.
  select gg.id, gg.status, gg.expires_at, i.invite_token
    into v_gathering_id, v_status, v_expires, v_token
    from public.gatherings gg
    left join public.gathering_invites i on i.gathering_id = gg.id
   where gg.slug = v_slug;

  if v_gathering_id is null then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  select * into v_m
    from public.gathering_members
   where gathering_id = v_gathering_id and user_id = v_uid;

  -- 이미 멤버 — 재동의 경로(잠금 순서: 모임방 → 멤버십).
  if found then
    select * into g from public.gatherings where id = v_gathering_id for update;

    select * into v_m
      from public.gathering_members
     where gathering_id = g.id and user_id = v_uid
       for update;

    -- 잠금을 잡는 사이 강제 퇴장되었을 수 있습니다. 유령 멤버로 통과하지 않게
    -- 신규 입장 검증(차단·토큰·정원)으로 다시 넘깁니다.
    if not found then
      return public.tastecard_join_gathering(
        p_slug, p_invite_token, p_consent, p_contact_consent, p_allergy_consent, p_attempt_id
      );
    end if;

    v_card_consent := coalesce(v_m.consent_shared, false);
    v_contact_consent := coalesce(v_m.consent_contact, false);
    v_allergy_collect := coalesce(v_m.allergy_collect_consent, false);
    v_allergy_consent := coalesce(v_m.allergy_share_consent, false);

    if coalesce(p_consent, false) and v_card_consent is not true then
      if not public.tastecard_gathering_writable(g.status, g.expires_at) then
        raise exception '종료되었거나 만료된 모임방에서는 동의를 새로 받을 수 없습니다.'
          using errcode = 'P0001', hint = 'gathering_closed';
      end if;
      v_card_consent := true;
      perform public.tastecard_log_consent(g.id, v_uid, 'grant', 'shared', false, true, v_policy);
    end if;

    if p_contact_consent is not null then v_contact_consent := coalesce(p_contact_consent, false); end if;
    -- v2.4: 알레르기 수집(collect)과 모임 내 공유(share)를 따로 받습니다.
    if p_allergy_collect is not null then v_allergy_collect := coalesce(p_allergy_collect, false); end if;
    if p_allergy_consent is not null then v_allergy_consent := coalesce(p_allergy_consent, false); end if;
    if v_allergy_consent and not v_allergy_collect then
      raise exception '알레르기 수집·이용 동의 없이 모임 내 공유 동의만 켤 수 없습니다'
        using errcode = '22023', hint = 'allergy_consent_invalid';
    end if;
    if not v_card_consent then
      v_contact_consent := false;
      v_allergy_collect := false;
      v_allergy_consent := false;
    end if;
    if not v_allergy_collect then
      v_allergy_consent := false;
    end if;

    if (v_contact_consent or v_allergy_collect or v_allergy_consent) and not public.tastecard_gathering_writable(g.status, g.expires_at) then
      raise exception '종료되었거나 만료된 모임방에서는 공유 범위를 넓힐 수 없습니다.'
        using errcode = 'P0001', hint = 'gathering_closed';
    end if;

    update public.gathering_members
       set consent_shared = v_card_consent,
           consent_contact = v_contact_consent,
           allergy_collect_consent = v_allergy_collect,
           allergy_share_consent = v_allergy_consent,
           consent_version = case when v_card_consent then coalesce(consent_version, v_policy) else consent_version end,
           policy_version = v_policy,
           consented_at = case
             when v_card_consent and not coalesce(consent_shared, false) then now()
             when v_card_consent then coalesce(consented_at, now())
             else null end,
           contact_consented_at = case
             when v_contact_consent and not coalesce(consent_contact, false) then now()
             when v_contact_consent then coalesce(contact_consented_at, now())
             else null end,
           allergy_collect_consented_at = case
             when v_allergy_collect and not coalesce(allergy_collect_consent, false) then now()
             when v_allergy_collect then coalesce(allergy_collect_consented_at, now())
             else null end,
           allergy_share_consented_at = case
             when v_allergy_consent and not coalesce(allergy_share_consent, false) then now()
             when v_allergy_consent then coalesce(allergy_share_consented_at, now())
             else null end,
           adult_confirmed = case when coalesce(p_adult_confirmed, false) then true else adult_confirmed end,
           adult_confirmed_at = case when coalesce(p_adult_confirmed, false) then coalesce(adult_confirmed_at, now()) else adult_confirmed_at end,
           adult_policy_version = case when coalesce(p_adult_confirmed, false) then v_adult_policy else adult_policy_version end
     where gathering_id = g.id and user_id = v_uid;

    -- 수집 동의를 철회한 경우 서버의 알레르기 데이터를 삭제합니다(카드 본문은 남깁니다).
    if not v_allergy_collect then
      delete from public.card_allergy ca
       using public.cards c
       where ca.card_id = c.id
         and c.gathering_id = g.id
         and c.owner_id = v_uid;
      get diagnostics v_no_allergy_row = row_count;
    end if;

    if coalesce(v_m.allergy_collect_consent, false) is distinct from v_allergy_collect then
      perform public.tastecard_log_consent(g.id, v_uid,
        case when v_allergy_collect then 'grant' else 'revoke' end, 'allergy_collect',
        v_m.allergy_collect_consent, v_allergy_collect, v_policy);
    end if;
    if coalesce(v_m.allergy_share_consent, false) is distinct from v_allergy_consent then
      perform public.tastecard_log_consent(g.id, v_uid,
        case when v_allergy_consent then 'grant' else 'revoke' end, 'allergy_share',
        v_m.allergy_share_consent, v_allergy_consent, v_policy);
    end if;

    return jsonb_build_object(
      'id', g.id, 'slug', g.slug, 'title', g.title,
      'default_region', g.default_region, 'owner_id', g.owner_id,
      'status', g.status, 'max_members', g.max_members,
      'expires_at', g.expires_at, 'created_at', g.created_at,
      'role', v_m.role,
      'consent_shared', v_card_consent,
      'consent_contact', v_contact_consent,
      'consent_allergy', (v_allergy_collect and v_allergy_consent),
      'allergy_collect_consent', v_allergy_collect,
      'allergy_share_consent', v_allergy_consent,
      'allergy_deleted', v_no_allergy_row,
      'adult_confirmed', (coalesce(v_m.adult_confirmed, false) or coalesce(p_adult_confirmed, false)),
      'adult_policy_version', v_adult_policy,
      'policy_version', v_policy
    );
  end if;

  -- 신규 입장 — 상태·차단·토큰을 잠금 전에 확인합니다.
  if v_status is distinct from 'active' then
    raise exception '이미 종료된 모임입니다' using errcode = 'P0001', hint = 'gathering_closed';
  end if;
  if v_expires <= now() then
    raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
  end if;
  if exists (
    select 1 from public.gathering_bans b
     where b.gathering_id = v_gathering_id and b.user_id = v_uid
  ) then
    raise exception '해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다'
      using errcode = '42501', hint = 'member_banned';
  end if;
  if p_invite_token is null or btrim(p_invite_token) = '' or btrim(p_invite_token) is distinct from v_token then
    raise exception '초대 코드가 올바르지 않습니다.' using errcode = '42501', hint = 'invalid_token';
  end if;

  -- 시도 기록 소비 — 앱을 거치지 않은 직접 호출도 기록 없이는 통과하지 못합니다.
  if p_attempt_id is null then
    raise exception '입장 요청을 먼저 등록해야 합니다. 페이지를 새로고침해 주세요.'
      using errcode = '42501', hint = 'join_attempt_required';
  end if;
  update public.tastecard_join_attempts
     set used_at = now(), result = 'consumed'
   where id = p_attempt_id
     and user_id = v_uid
     and slug = v_slug
     and used_at is null
     and at > now() - interval '5 minutes';
  if not found then
    raise exception '입장 요청이 만료되었습니다. 다시 시도해 주세요.'
      using errcode = '42501', hint = 'invalid_attempt';
  end if;

  -- 잠금 획득 — 이후 토큰·차단·정원·상태를 다시 검증합니다.
  select * into g from public.gatherings where id = v_gathering_id for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if not public.tastecard_gathering_writable(g.status, g.expires_at) then
    if g.status is distinct from 'active' then
      raise exception '이미 종료된 모임입니다' using errcode = 'P0001', hint = 'gathering_closed';
    end if;
    raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
  end if;

  select i.invite_token into v_token
    from public.gathering_invites i where i.gathering_id = g.id;
  if btrim(p_invite_token) is distinct from v_token then
    raise exception '초대 코드가 올바르지 않습니다.' using errcode = '42501', hint = 'invalid_token';
  end if;

  if exists (
    select 1 from public.gathering_bans b
     where b.gathering_id = g.id and b.user_id = v_uid
  ) then
    raise exception '해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다'
      using errcode = '42501', hint = 'member_banned';
  end if;

  select count(*) into v_members from public.gathering_members where gathering_id = g.id;
  if v_members >= g.max_members then
    raise exception '모임방 정원(%명)이 가득 찼습니다.', g.max_members using errcode = 'P0001', hint = 'gathering_full';
  end if;

  -- v2.4: 신규 참여는 19세 이상 자기확인이 필요합니다(신분증·생년월일 수집 없음).
  if not coalesce(p_adult_confirmed, false) then
    raise exception '만 19세 이상 자기확인이 필요합니다.'
      using errcode = '22023', hint = 'adult_required';
  end if;

  perform public.tastecard_rate_check(v_uid, 'join_gathering', 20, interval '1 hour');

  v_card_consent := coalesce(p_consent, false);
  v_contact_consent := v_card_consent and coalesce(p_contact_consent, false);
  v_allergy_collect := v_card_consent and coalesce(p_allergy_collect, p_allergy_consent, false);
  v_allergy_consent := v_card_consent and v_allergy_collect and coalesce(p_allergy_consent, false);

  insert into public.gathering_members (
    gathering_id, user_id, role,
    consent_shared, consent_contact,
    allergy_collect_consent, allergy_share_consent,
    consent_version, policy_version, consented_at,
    contact_consented_at,
    allergy_collect_consented_at, allergy_share_consented_at,
    adult_confirmed, adult_confirmed_at, adult_policy_version
  ) values (
    g.id, v_uid, 'guest',
    v_card_consent, v_contact_consent,
    v_allergy_collect, v_allergy_consent,
    case when v_card_consent then v_policy else null end,
    v_policy,
    case when v_card_consent then now() else null end,
    case when v_contact_consent then now() else null end,
    case when v_allergy_collect then now() else null end,
    case when v_allergy_consent then now() else null end,
    true, now(), v_adult_policy
  )
  on conflict (gathering_id, user_id) do nothing;

  perform public.tastecard_log_consent(g.id, v_uid, 'join', 'shared', null, v_card_consent, v_policy);
  if v_contact_consent then
    perform public.tastecard_log_consent(g.id, v_uid, 'join', 'contact', null, true, v_policy);
  end if;
  if v_allergy_collect then
    perform public.tastecard_log_consent(g.id, v_uid, 'join', 'allergy_collect', null, true, v_policy);
  end if;
  if v_allergy_consent then
    perform public.tastecard_log_consent(g.id, v_uid, 'join', 'allergy_share', null, true, v_policy);
  end if;

  return jsonb_build_object(
    'id', g.id, 'slug', g.slug, 'title', g.title,
    'default_region', g.default_region, 'owner_id', g.owner_id,
    'status', g.status, 'max_members', g.max_members,
    'expires_at', g.expires_at, 'created_at', g.created_at,
    'role', 'guest',
    'consent_shared', v_card_consent,
    'consent_contact', v_contact_consent,
    'consent_allergy', (v_allergy_collect and v_allergy_consent),
    'allergy_collect_consent', v_allergy_collect,
    'allergy_share_consent', v_allergy_consent,
    'adult_confirmed', true,
    'adult_policy_version', v_adult_policy,
    'policy_version', v_policy
  );
end;
$$;

-- 5-4. 공유 범위 설정 — 카드/연락처/알레르기를 따로 켜고 끕니다.
--    · 잠금 순서: 모임방 → 멤버십.
--    · 종료/만료 뒤에는 '철회'만 가능합니다(공유 범위를 넓힐 수 없음).
create or replace function public.tastecard_set_consent(
  p_gathering uuid,
  p_card boolean default null,
  p_contact boolean default null,
  p_allergy boolean default null,
  p_allergy_collect boolean default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  m public.gathering_members;
  v_card boolean;
  v_contact boolean;
  v_allergy boolean;
  v_allergy_collect boolean;
  v_no_allergy_row int := 0;
  v_policy text := public.tastecard_consent_version();
  v_writable boolean;
begin
  select * into g from public.gatherings where id = p_gathering for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  select * into m
    from public.gathering_members
   where gathering_id = g.id and user_id = v_uid
     for update;
  if not found then
    raise exception '모임방에 참여한 사람만 동의를 관리할 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  v_card := coalesce(p_card, m.consent_shared);
  v_contact := coalesce(p_contact, m.consent_contact);
  v_allergy_collect := coalesce(p_allergy_collect, m.allergy_collect_consent, false);
  v_allergy := coalesce(p_allergy, m.allergy_share_consent, false);
  if v_allergy and not v_allergy_collect then
    raise exception '알레르기 수집·이용 동의 없이 모임 내 공유 동의만 켤 수 없습니다'
      using errcode = '22023', hint = 'allergy_consent_invalid';
  end if;
  if not v_card then
    v_contact := false;
  end if;
  -- 카드 공유만 끄는 경우에는 알레르기 '수집' 동의를 유지합니다(데이터 보존).
  -- 데이터를 지우는 것은 수집 동의를 직접 철회했을 때뿐입니다.
  if not v_allergy_collect or not v_card then
    v_allergy := false;
  end if;

  v_writable := public.tastecard_gathering_writable(g.status, g.expires_at);
  if not v_writable and (
       (v_card and not coalesce(m.consent_shared, false))
    or (v_contact and not coalesce(m.consent_contact, false))
    or (v_allergy_collect and not coalesce(m.allergy_collect_consent, false))
    or (v_allergy and not coalesce(m.allergy_share_consent, false))
  ) then
    raise exception '종료되었거나 만료된 모임방에서는 공유 범위를 넓힐 수 없습니다.'
      using errcode = 'P0001', hint = 'gathering_closed';
  end if;

  update public.gathering_members
     set consent_shared = v_card,
         consent_contact = v_contact,
         allergy_collect_consent = v_allergy_collect,
         allergy_share_consent = v_allergy,
         consent_version = case when v_card then coalesce(consent_version, v_policy) else consent_version end,
         policy_version = v_policy,
         consented_at = case
           when v_card and not coalesce(consent_shared, false) then now()
           when v_card then coalesce(consented_at, now())
           else null end,
         contact_consented_at = case
           when v_contact and not coalesce(consent_contact, false) then now()
           when v_contact then coalesce(contact_consented_at, now())
           else null end,
         allergy_collect_consented_at = case
           when v_allergy_collect and not coalesce(allergy_collect_consent, false) then now()
           when v_allergy_collect then coalesce(allergy_collect_consented_at, now())
           else null end,
         allergy_share_consented_at = case
           when v_allergy and not coalesce(allergy_share_consent, false) then now()
           when v_allergy then coalesce(allergy_share_consented_at, now())
           else null end,
         revoked_at = case when not v_card and coalesce(consent_shared, false) then now() else revoked_at end
   where gathering_id = g.id and user_id = v_uid;

  -- 수집 동의를 철회하면 서버의 알레르기 데이터를 삭제합니다(삭제권 행사).
  if not v_allergy_collect then
    delete from public.card_allergy ca
     using public.cards c
     where ca.card_id = c.id
       and c.gathering_id = g.id
       and c.owner_id = v_uid;
    get diagnostics v_no_allergy_row = row_count;
  end if;

  if coalesce(m.consent_shared, false) is distinct from v_card then
    perform public.tastecard_log_consent(g.id, v_uid, case when v_card then 'grant' else 'revoke' end, 'shared', m.consent_shared, v_card, v_policy);
  end if;
  if coalesce(m.consent_contact, false) is distinct from v_contact then
    perform public.tastecard_log_consent(g.id, v_uid, case when v_contact then 'grant' else 'revoke' end, 'contact', m.consent_contact, v_contact, v_policy);
  end if;
  if coalesce(m.allergy_collect_consent, false) is distinct from v_allergy_collect then
    perform public.tastecard_log_consent(g.id, v_uid, case when v_allergy_collect then 'grant' else 'revoke' end, 'allergy_collect', m.allergy_collect_consent, v_allergy_collect, v_policy);
  end if;
  if coalesce(m.allergy_share_consent, false) is distinct from v_allergy then
    perform public.tastecard_log_consent(g.id, v_uid, case when v_allergy then 'grant' else 'revoke' end, 'allergy_share', m.allergy_share_consent, v_allergy, v_policy);
  end if;

  return jsonb_build_object(
    'gathering_id', g.id,
    'consent_shared', v_card,
    'consent_contact', v_contact,
    'consent_allergy', (v_allergy_collect and v_allergy),
    'allergy_collect_consent', v_allergy_collect,
    'allergy_share_consent', v_allergy,
    'allergy_deleted', v_no_allergy_row,
    'policy_version', v_policy,
    'revoked_at', case when v_card then null else now() end
  );
end;
$$;

-- 5-5. 내 카드 저장
--    · 기본 명함 공유 동의는 서버가 강제합니다(방장도 자동 동의 없음).
--    · 연락처/알레르기 동의는 선택이며, 인자를 주지 않으면 기존 값을 유지합니다.
create or replace function public.tastecard_save_card(
  p_gathering uuid,
  p_payload jsonb,
  p_consent boolean default false,
  p_contact_consent boolean default null,
  p_allergy_consent boolean default null,
  p_allergy_collect boolean default null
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
  v_card_consent boolean;
  v_contact_consent boolean;
  v_allergy_consent boolean;
  v_allergy_collect boolean;
  v_allergy_deleted int := 0;
  v_policy text := public.tastecard_consent_version();
  v_code text := null;
  v_salt text;
  v_code_rows int := 0;
  g public.gatherings;
  m public.gathering_members;
  r public.cards;
begin
  if p_payload is null or jsonb_typeof(p_payload) <> 'object' then
    raise exception '저장할 내용이 없습니다.' using errcode = '22023', hint = 'empty_payload';
  end if;

  if octet_length(p_payload::text) > 8192 then
    raise exception '저장할 내용이 너무 큽니다. (8KB 이하)' using errcode = '54000', hint = 'payload_too_large';
  end if;

  -- 잠금 순서 1: 모임방
  select * into g from public.gatherings where id = p_gathering for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  -- 잠금 순서 2: 멤버십 (동의 철회와 직렬화)
  select * into m
    from public.gathering_members
   where gathering_id = g.id and user_id = v_uid
     for update;
  if not found then
    raise exception '모임방에 참여한 사람만 카드를 남길 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  -- 종료/만료가 먼저입니다(닫힌 모임에는 동의를 받지 않습니다).
  if g.status <> 'active' then
    raise exception '종료된 모임방입니다. 카드를 수정할 수 없습니다.' using errcode = 'P0001', hint = 'gathering_closed';
  end if;
  if g.expires_at <= now() then
    raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
  end if;

  v_card_consent := coalesce(m.consent_shared, false);
  if v_card_consent is not true then
    if not coalesce(p_consent, false) then
      raise exception '개인정보 모임방 내 공유 동의가 필요합니다'
        using errcode = '42501', hint = 'consent_required';
    end if;
    v_card_consent := true;
  end if;

  v_contact_consent := coalesce(p_contact_consent, m.consent_contact, false);
  -- v2.4: 수집 동의와 모임 내 공유 동의를 따로 계산합니다.
  --   · 예전 호출(p_allergy_consent 만 주는 경우)은 그 값을 수집 동의의 기본값으로도 씁니다.
  v_allergy_collect := coalesce(p_allergy_collect, p_allergy_consent, m.allergy_collect_consent, false);
  v_allergy_consent := coalesce(p_allergy_consent, m.allergy_share_consent, false);
  if v_allergy_consent and not v_allergy_collect then
    raise exception '알레르기 수집·이용 동의 없이 모임 내 공유 동의만 켤 수 없습니다'
      using errcode = '22023', hint = 'allergy_consent_invalid';
  end if;
  if not v_card_consent then
    v_contact_consent := false;
    v_allergy_collect := false;
    v_allergy_consent := false;
  end if;
  if not v_allergy_collect then
    v_allergy_consent := false;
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
    role, theme, updated_at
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
    role              = excluded.role,
    theme             = excluded.theme,
    updated_at        = now()
  returning * into r;

  -- 동의의 단일 출처는 gathering_members. 카드 저장과 동시에 갱신합니다.
  update public.gathering_members
     set consent_shared = v_card_consent,
         consent_contact = v_contact_consent,
         allergy_collect_consent = v_allergy_collect,
         allergy_share_consent = v_allergy_consent,
         consent_version = coalesce(consent_version, v_policy),
         policy_version = v_policy,
         consented_at = case when coalesce(consented_at, null) is null then now() else consented_at end,
         contact_consented_at = case
           when v_contact_consent and coalesce(contact_consented_at, null) is null then now()
           when v_contact_consent then contact_consented_at
           else null end,
         allergy_collect_consented_at = case
           when v_allergy_collect and coalesce(allergy_collect_consented_at, null) is null then now()
           when v_allergy_collect then allergy_collect_consented_at
           else null end,
         allergy_share_consented_at = case
           when v_allergy_consent and coalesce(allergy_share_consented_at, null) is null then now()
           when v_allergy_consent then allergy_share_consented_at
           else null end
   where gathering_id = g.id and user_id = v_uid;

  if coalesce(m.consent_shared, false) is distinct from v_card_consent then
    perform public.tastecard_log_consent(g.id, v_uid, 'save', 'shared', m.consent_shared, v_card_consent, v_policy);
  end if;
  if coalesce(m.consent_contact, false) is distinct from v_contact_consent then
    perform public.tastecard_log_consent(g.id, v_uid, 'save', 'contact', m.consent_contact, v_contact_consent, v_policy);
  end if;
  if coalesce(m.allergy_collect_consent, false) is distinct from v_allergy_collect then
    perform public.tastecard_log_consent(g.id, v_uid, 'save', 'allergy_collect', m.allergy_collect_consent, v_allergy_collect, v_policy);
  end if;
  if coalesce(m.allergy_share_consent, false) is distinct from v_allergy_consent then
    perform public.tastecard_log_consent(g.id, v_uid, 'save', 'allergy_share', m.allergy_share_consent, v_allergy_consent, v_policy);
  end if;

  -- 민감정보는 각각의 테이블에만 저장합니다(RLS 로 보호).
  insert into public.card_contact (card_id, gathering_id, owner_id, contact, updated_at)
  values (r.id, g.id, v_uid, v_contact, now())
  on conflict (card_id) do update set contact = excluded.contact, updated_at = now();

  if v_allergy_collect then
    insert into public.card_allergy (card_id, gathering_id, owner_id, allergies, allergy_none, updated_at)
    values (r.id, g.id, v_uid, v_allergies, v_allergy_none, now())
    on conflict (card_id) do update set
      allergies = excluded.allergies,
      allergy_none = excluded.allergy_none,
      updated_at = now();
  else
    -- v2.4: 수집 동의가 없으면 알레르기(그리고 "없음" 플래그)를 저장하지 않습니다.
    delete from public.card_allergy where card_id = r.id;
    get diagnostics v_allergy_deleted = row_count;
    v_allergies := '{}'::text[];
    v_allergy_none := false;
  end if;

  -- v2.4: 카드가 처음 만들어질 때 삭제 코드를 한 번만 돌려줍니다.
  --   서버는 코드 원문을 저장하지 않고 salt + SHA-256 해시만 남깁니다.
  if not exists (select 1 from public.card_deletion_codes dc where dc.card_id = r.id) then
    v_salt := replace(gen_random_uuid()::text, '-', '');
    v_code := public.tastecard_new_deletion_code();
    begin
      insert into public.card_deletion_codes (card_id, gathering_id, owner_id, code_hash, salt)
      values (r.id, g.id, v_uid, public.tastecard_code_hash(v_code, v_salt), v_salt)
      on conflict (card_id) do nothing;
      get diagnostics v_code_rows = row_count;
    exception when unique_violation then
      v_code_rows := 0;
    end;
    -- 동시 저장 경쟁에서 다른 요청이 먼저 코드를 만들었으면 새 코드는 버립니다.
    if v_code_rows = 0 then
      v_code := null;
    end if;
  end if;

  return to_jsonb(r) || jsonb_build_object(
    'contact', v_contact,
    'allergies', to_jsonb(v_allergies),
    'allergy_none', v_allergy_none,
    'consent_shared', v_card_consent,
    'consent_contact', v_contact_consent,
    'consent_allergy', (v_allergy_collect and v_allergy_consent),
    'allergy_collect_consent', v_allergy_collect,
    'allergy_share_consent', v_allergy_consent,
    'allergy_deleted', v_allergy_deleted,
    'deletion_code', v_code,
    'policy_version', v_policy
  );
end;
$$;

-- 5-6. 카드 삭제 (본인 카드만) — 종료·만료 뒤에도 가능(삭제권)
create or replace function public.tastecard_delete_card(p_id uuid)
returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_gathering uuid;
  v_count int;
begin
  select gathering_id into v_gathering
    from public.cards where id = p_id and owner_id = v_uid;
  if v_gathering is null then
    return false;
  end if;

  perform 1 from public.gatherings where id = v_gathering for update;

  delete from public.cards where id = p_id and owner_id = v_uid;
  get diagnostics v_count = row_count;
  return v_count > 0;
end;
$$;

-- 5-6-a. 삭제 코드 시도 기록 — 별도 트랜잭션으로 먼저 커밋됩니다.
--    · 코드 대입이 틀려도 이 기록은 남으므로 실패한 시도도 제한에 포함됩니다.
--    · 익명 세션이 없어도(anon) 호출할 수 있습니다.
create or replace function public.tastecard_begin_delete_attempt(p_slug text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
  v_slug text := lower(btrim(coalesce(p_slug, '')));
  v_attempt public.tastecard_delete_attempts;
begin
  if v_slug = '' then
    raise exception '모임 주소를 입력해 주세요.' using errcode = '22023', hint = 'invalid_link';
  end if;

  -- 모임 주소 단위: 1시간에 10회. (코드는 96비트라 이 제한으로 충분히 늦춥니다.)
  perform public.tastecard_rate_check_key('slug:' || v_slug, 'delete_code', 10, interval '1 hour');
  if v_uid is not null then
    perform public.tastecard_rate_check_key('user:' || v_uid::text, 'delete_code', 10, interval '1 hour');
  end if;

  insert into public.tastecard_delete_attempts (user_id, slug)
  values (v_uid, v_slug)
  returning * into v_attempt;

  delete from public.tastecard_delete_attempts where at < now() - interval '2 days';

  return jsonb_build_object(
    'attempt_id', v_attempt.id,
    'expires_at', now() + interval '5 minutes'
  );
end;
$$;

-- 5-6-b. v2.4 삭제 코드로 내 카드 사본 삭제
--    · 익명 세션을 잃어도 (모임 주소 + 삭제 코드)만으로 지울 수 있습니다.
--    · 코드는 조회·수정·참여 권한이 없습니다. 오직 이 모임의 내 카드 사본 삭제만.
--    · 모임 주소 단위 Rate Limit 으로 대입 공격을 늦춥니다(코드는 96비트).
--    · 성공 즉시 코드를 무효화하고, 연락처·알레르기는 카드 삭제와 함께 CASCADE 로 사라집니다.
create or replace function public.tastecard_delete_card_with_code(
  p_slug text,
  p_code text,
  p_attempt_id uuid default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
  v_slug text := lower(btrim(coalesce(p_slug, '')));
  v_code text := replace(lower(btrim(coalesce(p_code, ''))), '-', '');
  g public.gatherings;
  dc public.card_deletion_codes;
  v_hit public.card_deletion_codes;
  v_target_hash text;
  v_deleted_cards int := 0;
  v_sensitive int := 0;
  v_part int := 0;
begin
  if v_slug = '' then
    raise exception '모임 주소를 입력해 주세요.' using errcode = '22023', hint = 'invalid_link';
  end if;
  if v_code !~ '^[0-9a-f]{24}$' then
    raise exception '삭제 코드가 올바르지 않습니다.' using errcode = '22023', hint = 'code_invalid';
  end if;

  -- 시도 기록 소비 — begin_delete_attempt 를 거치지 않은 직접 호출은 통과하지 못합니다.
  --   (기록은 별도 트랜잭션이라 코드가 틀려도 제한 횟수에 포함됩니다.)
  if p_attempt_id is null then
    raise exception '삭제 요청을 먼저 등록해야 합니다. 페이지를 새로고침해 주세요.'
      using errcode = '22023', hint = 'delete_attempt_required';
  end if;
  update public.tastecard_delete_attempts
     set used_at = now(), result = 'consumed'
   where id = p_attempt_id
     and user_id is not distinct from v_uid
     and slug = v_slug
     and used_at is null
     and at > now() - interval '5 minutes';
  if not found then
    raise exception '삭제 요청이 만료되었습니다. 다시 시도해 주세요.'
      using errcode = '22023', hint = 'invalid_attempt';
  end if;

  select * into g from public.gatherings where slug = v_slug;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  -- 이 모임의 코드 후보들과 비교합니다(행마다 salt 가 다릅니다).
  for dc in select * from public.card_deletion_codes where gathering_id = g.id loop
    v_target_hash := public.tastecard_code_hash(v_code, dc.salt);
    if v_target_hash = dc.code_hash then
      v_hit := dc;
      exit;
    end if;
  end loop;

  if v_hit.card_id is null then
    raise exception '삭제 코드가 올바르지 않습니다.' using errcode = '22023', hint = 'code_invalid';
  end if;

  -- 잠금 순서: 모임방 → 카드.
  select * into g from public.gatherings where id = g.id for update;

  delete from public.card_contact where gathering_id = g.id and owner_id = v_hit.owner_id;
  get diagnostics v_part = row_count;
  v_sensitive := v_sensitive + v_part;
  delete from public.card_allergy where gathering_id = g.id and owner_id = v_hit.owner_id;
  get diagnostics v_part = row_count;
  v_sensitive := v_sensitive + v_part;

  delete from public.cards where id = v_hit.card_id and gathering_id = g.id and owner_id = v_hit.owner_id;
  get diagnostics v_deleted_cards = row_count;

  if v_deleted_cards = 0 then
    -- 이미 지워진 카드 — 코드도 같이 정리합니다.
    delete from public.card_deletion_codes where card_id = v_hit.card_id;
    raise exception '이미 삭제된 명함입니다.' using errcode = 'P0002', hint = 'card_not_found';
  end if;

  -- 코드 즉시 무효화
  delete from public.card_deletion_codes where card_id = v_hit.card_id;

  -- 멤버 자리는 유지하되(재참여 가능), 동의는 철회 상태로 되돌립니다.
  update public.gathering_members
     set consent_shared = false,
         consent_contact = false,
         allergy_collect_consent = false,
         allergy_share_consent = false,
         contact_consented_at = null,
         revoked_at = now()
   where gathering_id = g.id and user_id = v_hit.owner_id;

  perform public.tastecard_log_consent(g.id, v_hit.owner_id, 'delete', 'deletion_code', true, false, public.tastecard_consent_version());

  return jsonb_build_object(
    'deleted', true,
    'gathering_id', g.id,
    'slug', g.slug,
    'cards_deleted', v_deleted_cards,
    'sensitive_deleted', v_sensitive,
    'code_invalidated', true
  );
end;
$$;

-- 5-6-c. v2.4 삭제 코드 재발급 — 코드를 잊어버리기 전에 미리 바꿀 수 있습니다.
--    · 본인(익명 세션 유지 중)만, 자기 카드에 대해서만.
--    · 새 코드도 응답으로 한 번만 나가고 서버에는 해시만 남습니다.
create or replace function public.tastecard_rotate_deletion_code(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  v_card public.cards;
  v_code text;
  v_salt text;
begin
  select * into v_card from public.cards where gathering_id = p_gathering and owner_id = v_uid;
  if not found then
    raise exception '모임방에 저장된 내 카드가 없습니다.' using errcode = 'P0002', hint = 'card_not_found';
  end if;

  perform 1 from public.gatherings where id = p_gathering for update;
  perform public.tastecard_rate_check(v_uid, 'rotate_deletion_code', 5, interval '1 hour');

  v_salt := replace(gen_random_uuid()::text, '-', '');
  v_code := public.tastecard_new_deletion_code();

  insert into public.card_deletion_codes (card_id, gathering_id, owner_id, code_hash, salt)
  values (v_card.id, v_card.gathering_id, v_uid, public.tastecard_code_hash(v_code, v_salt), v_salt)
  on conflict (card_id) do update set
    code_hash = excluded.code_hash,
    salt = excluded.salt,
    rotated_at = now();

  return jsonb_build_object('gathering_id', p_gathering, 'deletion_code', v_code, 'rotated_at', now());
end;
$$;

-- 5-7. 공유 동의 철회 — 기존 호출 호환. 모든 범위를 끕니다.
create or replace function public.tastecard_revoke_consent(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_out jsonb;
begin
  v_out := public.tastecard_set_consent(p_gathering, false, false, false, false);
  return jsonb_build_object(
    'gathering_id', p_gathering,
    'consent_shared', false,
    'consent_contact', false,
    'consent_allergy', false,
    'allergy_collect_consent', false,
    'allergy_share_consent', false,
    'revoked_at', now(),
    'detail', v_out
  );
end;
$$;

-- 5-8. 초대받은 사람이 입장 전에 보는 모임 정보 — 멤버가 되지 않습니다.
--      · 초대 토큰이 맞아야만 제목·정원·참여 인원을 돌려줍니다.
--      · 로그인 전(anon)에도 열리지만, 토큰 대입을 막기 위해 슬러그 단위로 제한합니다.
create or replace function public.tastecard_preview_gathering(p_slug text, p_invite_token text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_slug text := lower(btrim(coalesce(p_slug, '')));
  v_uid uuid := auth.uid();
  g public.gatherings;
  v_token text;
  v_count int := 0;
begin
  if v_slug = '' then
    raise exception '초대 링크가 올바르지 않습니다.' using errcode = '42501', hint = 'invalid_link';
  end if;

  select * into g from public.gatherings where slug = v_slug;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;

  -- 토큰이 확인된 뒤에만 제한합니다(잘못된 토큰으로 제한을 소진하지 못하게).
  perform public.tastecard_rate_check_key('slug:' || v_slug, 'preview_gathering', 120, interval '10 minutes');

  -- 로그인한 익명 사용자가 강제 퇴장된 사람이면 입장 폼을 주지 않습니다.
  if v_uid is not null and exists (
    select 1 from public.gathering_bans b
     where b.gathering_id = g.id and b.user_id = v_uid
  ) then
    raise exception '해당 모임방에서 내보내진 사용자는 재입장할 수 없습니다'
      using errcode = '42501', hint = 'member_banned';
  end if;

  select invite_token into v_token
    from public.gathering_invites where gathering_id = g.id;
  if v_token is null or p_invite_token is null or v_token <> btrim(p_invite_token) then
    raise exception '초대 코드가 올바르지 않습니다. 링크를 다시 확인해 주세요.'
      using errcode = '42501', hint = 'invalid_token';
  end if;

  select count(*)::int into v_count
    from public.gathering_members where gathering_id = g.id;

  return jsonb_build_object(
    'id', g.id, 'slug', g.slug, 'title', g.title,
    'default_region', g.default_region, 'owner_id', g.owner_id,
    'status', g.status, 'max_members', g.max_members,
    'expires_at', g.expires_at, 'created_at', g.created_at,
    'member_count', v_count,
    'needs_join', true
  );
end;
$$;

-- 5-9. 방장: 초대 토큰 조회 / 재발급
create or replace function public.tastecard_get_invite_token(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  v_token text;
begin
  select * into g from public.gatherings where id = p_gathering;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if g.owner_id <> v_uid then
    raise exception '방장만 초대 링크를 볼 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;

  select invite_token into v_token from public.gathering_invites where gathering_id = g.id;
  return jsonb_build_object('id', g.id, 'slug', g.slug, 'invite_token', v_token);
end;
$$;

create or replace function public.tastecard_rotate_invite_token(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  v_token text;
begin
  select * into g from public.gatherings where id = p_gathering for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if g.owner_id <> v_uid then
    raise exception '방장만 초대 링크를 재발급할 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;
  if not public.tastecard_gathering_writable(g.status, g.expires_at) then
    raise exception '종료되었거나 만료된 모임방은 초대 링크를 재발급할 수 없습니다.'
      using errcode = 'P0001', hint = 'gathering_closed';
  end if;

  v_token := replace(gen_random_uuid()::text, '-', '');
  insert into public.gathering_invites (gathering_id, invite_token, created_at, rotated_at)
  values (g.id, v_token, now(), now())
  on conflict (gathering_id) do update
    set invite_token = excluded.invite_token, rotated_at = now();

  update public.gatherings set updated_at = now() where id = g.id;

  return jsonb_build_object(
    'id', g.id,
    'slug', g.slug,
    'invite_token', v_token,
    'updated_at', now()
  );
end;
$$;

-- 5-9. 방장: 참석자 내보내기 = 영구 차단 + 초대 토큰 재발급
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
  v_token text;
begin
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

  -- 1) 차단 등록
  insert into public.gathering_bans (gathering_id, user_id, banned_at, banned_by)
  values (g.id, p_target_user, now(), v_uid)
  on conflict (gathering_id, user_id) do nothing;

  -- 2) 카드·민감정보 삭제 (멤버 삭제 cascade 와 별개로 명시)
  delete from public.cards where gathering_id = g.id and owner_id = p_target_user;
  get diagnostics v_count = row_count;
  delete from public.card_contact where gathering_id = g.id and owner_id = p_target_user;
  delete from public.card_allergy where gathering_id = g.id and owner_id = p_target_user;

  -- 3) 멤버 제거
  delete from public.gathering_members where gathering_id = g.id and user_id = p_target_user;

  -- 4) v2.3: 초대 토큰도 재발급 — 기존 링크 무효화
  v_token := replace(gen_random_uuid()::text, '-', '');
  insert into public.gathering_invites (gathering_id, invite_token, created_at, rotated_at)
  values (g.id, v_token, now(), now())
  on conflict (gathering_id) do update
    set invite_token = excluded.invite_token, rotated_at = now();

  update public.gatherings set updated_at = now() where id = g.id;

  return jsonb_build_object(
    'gathering_id', g.id,
    'removed_user', p_target_user,
    'cards_deleted', v_count,
    'banned', true,
    'invite_token', v_token,
    'token_rotated', true
  );
end;
$$;

-- 방장: 차단 해제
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

-- 본인: 모임 탈퇴 (내 카드도 삭제). 자발적 탈퇴는 차단하지 않습니다.
create or replace function public.tastecard_leave_gathering(p_gathering uuid)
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
  if g.owner_id = v_uid then
    raise exception '방장은 모임을 나갈 수 없습니다. 모임을 종료하거나 삭제해 주세요.' using errcode = '42501', hint = 'host_cannot_leave';
  end if;
  if not exists (
    select 1 from public.gathering_members m
     where m.gathering_id = g.id and m.user_id = v_uid
  ) then
    raise exception '모임방에 참여한 사람만 나갈 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  delete from public.cards where gathering_id = g.id and owner_id = v_uid;
  get diagnostics v_count = row_count;
  delete from public.gathering_members where gathering_id = g.id and user_id = v_uid;

  return jsonb_build_object('gathering_id', g.id, 'left', true, 'cards_deleted', v_count);
end;
$$;

-- 5-10. 모임방 종료 (방장) — 종료 시 민감정보 즉시 삭제
create or replace function public.tastecard_close_gathering(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  v_contacts int := 0;
  v_allergies int := 0;
begin
  select * into g from public.gatherings where id = p_gathering for update;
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

  -- P0-8: 종료와 함께 민감정보를 서버에서 삭제합니다.
  delete from public.card_contact where gathering_id = g.id;
  get diagnostics v_contacts = row_count;
  delete from public.card_allergy where gathering_id = g.id;
  get diagnostics v_allergies = row_count;

  update public.gathering_members
     set consent_contact = false,
         allergy_collect_consent = false,
         allergy_share_consent = false,
         contact_consented_at = null,
         allergy_collect_consented_at = null,
         allergy_share_consented_at = null
   where gathering_id = g.id;

  perform public.tastecard_log_consent(g.id, v_uid, 'close', 'sensitive_purge', true, false, public.tastecard_consent_version());

  return jsonb_build_object(
    'id', g.id, 'slug', g.slug, 'status', g.status, 'updated_at', g.updated_at,
    'sensitive_deleted', v_contacts + v_allergies
  );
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
  g public.gatherings;
  v_count int;
begin
  select * into g from public.gatherings where id = p_gathering for update;
  if not found then
    return false;
  end if;
  if g.owner_id <> v_uid then
    raise exception '방장만 모임방을 삭제할 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;

  delete from public.gatherings where id = p_gathering;
  get diagnostics v_count = row_count;
  return v_count > 0;
end;
$$;

-- 5-11. 운영 정리 — service_role / pg_cron 전용
--    · 만료된 모임의 민감정보를 먼저 지우고,
--    · 만료 7일 뒤 모임 자체를 삭제합니다.
create or replace function public.tastecard_purge_expired_sensitive()
returns integer
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_count int := 0;
  v_part int := 0;
begin
  delete from public.card_contact ct
   using public.gatherings g
   where ct.gathering_id = g.id and g.expires_at <= now();
  get diagnostics v_part = row_count;
  v_count := v_count + v_part;

  delete from public.card_allergy ca
   using public.gatherings g
   where ca.gathering_id = g.id and g.expires_at <= now();
  get diagnostics v_part = row_count;
  v_count := v_count + v_part;

  update public.gathering_members m
     set consent_contact = false,
         allergy_collect_consent = false,
         allergy_share_consent = false,
         contact_consented_at = null,
         allergy_collect_consented_at = null,
         allergy_share_consented_at = null
    from public.gatherings g
   where m.gathering_id = g.id and g.expires_at <= now();

  return v_count;
end;
$$;

create or replace function public.tastecard_cleanup_expired()
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_gone int;
  v_sensitive int;
  v_codes int := 0;
  v_events int;
  v_attempts int;
  v_consents int;
begin
  v_sensitive := public.tastecard_purge_expired_sensitive();

  -- 유예(만료 + 7일)가 지난 모임의 삭제 코드도 명시적으로 정리합니다(카드·모임 CASCADE와 별개로 건수 기록).
  delete from public.card_deletion_codes dc
   using public.gatherings g
   where dc.gathering_id = g.id and g.expires_at < now() - interval '7 days';
  get diagnostics v_codes = row_count;

  with gone as (
    delete from public.gatherings
     where expires_at < now() - interval '7 days'
     returning 1
  )
  select count(*)::int into v_gone from gone;

  delete from public.tastecard_events where at < now() - interval '30 days';
  get diagnostics v_events = row_count;

  delete from public.tastecard_join_attempts where at < now() - interval '2 days';
  get diagnostics v_attempts = row_count;

  delete from public.tastecard_consent_events where at < now() - interval '1 year';
  get diagnostics v_consents = row_count;

  return jsonb_build_object(
    'gatherings_deleted', v_gone,
    'sensitive_deleted', v_sensitive,
    'deletion_codes_deleted', v_codes,
    'events_deleted', v_events,
    'attempts_deleted', v_attempts,
    'consent_events_deleted', v_consents,
    'ran_at', now()
  );
end;
$$;

/**
 * 오래된 익명 Auth 계정 정리 — 활성 모임 소유권·멤버십을 잃지 않도록
 * "모임을 소유하지도, 어떤 모임의 멤버도 아니고, 카드도 없는" 90일 지난 익명 계정만 지웁니다.
 * service_role 전용. p_dry_run=true 면 삭제 대상 수만 돌려줍니다.
 *
 * v2.4 안전장치
 *   · 후보 행에 FOR UPDATE SKIP LOCKED 를 잡습니다. 모임 개설·입장 RPC 는 같은
 *     auth.users 행에 FOR SHARE 를 먼저 잡으므로, 동시에 진행 중인 사용자는 후보에서 빠집니다.
 *   · 최근 24시간 안에 이벤트·입장 시도가 있던 계정도 제외합니다(활동 중인 사용자 보호).
 *   · 삭제 직전에 같은 조건을 한 번 더 확인합니다(단일 문장, 최신 스냅샷).
 *   · 운영 로그(tastecard_cron_runs)에는 건수·상태만 남기고 개인정보는 남기지 않습니다.
 */
create or replace function public.tastecard_cleanup_orphan_anon_users(p_dry_run boolean default true)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_ids uuid[];
  v_count int := 0;
  v_deleted int := 0;
  v_has_anonymous boolean;
  v_dry boolean := coalesce(p_dry_run, true);
begin
  select exists (
    select 1 from information_schema.columns
     where table_schema = 'auth' and table_name = 'users' and column_name = 'is_anonymous'
  ) into v_has_anonymous;

  if not v_has_anonymous then
    perform public.tastecard_log_cron('anon_cleanup', 'skipped', v_dry, 0, 'auth.users.is_anonymous 없음');
    return jsonb_build_object('supported', false, 'reason', 'auth.users.is_anonymous 없음', 'deleted', 0);
  end if;

  select coalesce(array_agg(c.id), '{}'::uuid[]) into v_ids
    from (
      select u.id
        from auth.users u
       where u.is_anonymous = true
         and u.created_at < now() - interval '90 days'
         and not exists (select 1 from public.gatherings g where g.owner_id = u.id)
         and not exists (select 1 from public.gathering_members m where m.user_id = u.id)
         and not exists (select 1 from public.cards c where c.owner_id = u.id)
         and not exists (select 1 from public.tastecard_events e where e.user_id = u.id and e.at > now() - interval '1 day')
         and not exists (select 1 from public.tastecard_join_attempts a where a.user_id = u.id and a.at > now() - interval '1 day')
       for update of u skip locked
    ) c;

  v_count := coalesce(array_length(v_ids, 1), 0);

  if v_dry then
    perform public.tastecard_log_cron('anon_cleanup', 'dry_run', true, v_count, '');
    return jsonb_build_object('supported', true, 'dry_run', true, 'candidates', v_count, 'deleted', 0);
  end if;

  delete from auth.users u
   where u.id = any(v_ids)
     and u.is_anonymous = true
     and u.created_at < now() - interval '90 days'
     and not exists (select 1 from public.gatherings g where g.owner_id = u.id)
     and not exists (select 1 from public.gathering_members m where m.user_id = u.id)
     and not exists (select 1 from public.cards c where c.owner_id = u.id);
  get diagnostics v_deleted = row_count;

  perform public.tastecard_log_cron('anon_cleanup', 'ok', false, v_deleted, '');

  return jsonb_build_object(
    'supported', true, 'dry_run', false,
    'candidates', v_count, 'deleted', v_deleted,
    'skipped_concurrent', greatest(v_count - v_deleted, 0)
  );
exception when others then
  perform public.tastecard_log_cron('anon_cleanup', 'error', v_dry, 0, sqlerrm);
  return jsonb_build_object('supported', true, 'dry_run', v_dry, 'deleted', 0, 'error', sqlerrm);
end;
$$;

-- v2.4: pg_cron 이 부르는 얇은 래퍼 — 실패해도 로그를 남기고, 상세는 tastecard_cron_runs 에만 남깁니다.
create or replace function public.tastecard_cron_purge_sensitive()
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_count int := 0;
begin
  v_count := public.tastecard_purge_expired_sensitive();
  perform public.tastecard_log_cron('sensitive_purge', 'ok', false, v_count, '');
  return jsonb_build_object('ok', true, 'sensitive_deleted', v_count, 'ran_at', now());
exception when others then
  perform public.tastecard_log_cron('sensitive_purge', 'error', false, 0, sqlerrm);
  return jsonb_build_object('ok', false, 'error', sqlerrm, 'ran_at', now());
end;
$$;

create or replace function public.tastecard_cron_cleanup_expired()
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_out jsonb;
begin
  v_out := public.tastecard_cleanup_expired();
  perform public.tastecard_log_cron(
    'expired_cleanup', 'ok', false,
    coalesce((v_out->>'gatherings_deleted')::int, 0) + coalesce((v_out->>'sensitive_deleted')::int, 0),
    ''
  );
  return v_out;
exception when others then
  perform public.tastecard_log_cron('expired_cleanup', 'error', false, 0, sqlerrm);
  return jsonb_build_object('ok', false, 'error', sqlerrm, 'ran_at', now());
end;
$$;

-- 5-12. 권한 감사 — service_role 전용
create or replace function public.tastecard_audit_function_privileges()
returns table (
  signature text,
  public_can_execute boolean,
  anon_can_execute boolean,
  authenticated_can_execute boolean,
  service_role_can_execute boolean
)
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select
    p.oid::regprocedure::text as signature,
    has_function_privilege('public', p.oid, 'EXECUTE') as public_can_execute,
    has_function_privilege('anon', p.oid, 'EXECUTE') as anon_can_execute,
    has_function_privilege('authenticated', p.oid, 'EXECUTE') as authenticated_can_execute,
    has_function_privilege('service_role', p.oid, 'EXECUTE') as service_role_can_execute
  from pg_proc p
  join pg_namespace n on n.oid = p.pronamespace
  where n.nspname = 'public'
    and p.proname like 'tastecard\_%'
  order by 1;
$$;

-- ------------------------------------------------------------
-- 6. 함수 권한 — 함수별 명시 관리 (P0-1)
--    public 스키마 전체를 일괄 회수하지 않습니다.
-- ------------------------------------------------------------

-- 6-a. 내부 전용: PUBLIC/anon/authenticated 모두 실행 불가
do $$
declare
  f record;
begin
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p
      join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public'
       and p.proname in (
         'tastecard_clean_text', 'tastecard_clean_array', 'tastecard_only_non_alcohol',
         'tastecard_require_uid', 'tastecard_rate_check', 'tastecard_rate_check_key',
         'tastecard_log_consent', 'tastecard_consent_version',
         'tastecard_gathering_writable',
         'tastecard_adult_policy_version', 'tastecard_code_hash',
         'tastecard_new_deletion_code', 'tastecard_log_cron'
       )
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
  end loop;
end $$;

-- 6-b. RLS 헬퍼: authenticated 만 (anon 은 테이블 권한이 없어 호출할 일이 없음)
do $$
declare
  f record;
begin
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p
      join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public'
       and p.proname in (
         'tastecard_is_host', 'tastecard_is_member', 'tastecard_can_read_card',
         'tastecard_can_read_contact', 'tastecard_can_read_allergy'
       )
  loop
    execute format('revoke all on function %s from public, anon', f.sig);
    execute format('grant execute on function %s to authenticated', f.sig);
  end loop;
end $$;

-- 6-c. 공개 RPC: authenticated 전용 (앱은 익명 Auth 세션이지만 role 은 authenticated)
do $$
declare
  f record;
begin
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p
      join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public'
       and p.proname in (
         'tastecard_create_gathering',
         'tastecard_begin_join_attempt',
         'tastecard_preview_gathering',
         'tastecard_join_gathering',
         'tastecard_save_card',
         'tastecard_set_consent',
         'tastecard_revoke_consent',
         'tastecard_delete_card',
         'tastecard_get_invite_token',
         'tastecard_rotate_invite_token',
         'tastecard_kick_member',
         'tastecard_unban_member',
         'tastecard_leave_gathering',
         'tastecard_close_gathering',
         'tastecard_delete_gathering',
         'tastecard_delete_card_with_code',
         'tastecard_begin_delete_attempt',
         'tastecard_rotate_deletion_code'
       )
  loop
    execute format('revoke all on function %s from public, anon', f.sig);
    execute format('grant execute on function %s to authenticated', f.sig);
  end loop;
end $$;

-- 6-d. 처리방침 정보: 로그인 전 화면에서도 읽을 수 있어야 합니다.
revoke all on function public.tastecard_policy() from public;
grant execute on function public.tastecard_policy() to anon, authenticated;

-- 6-d-2. 초대 미리보기: 로그인 전에도 토큰이 맞으면 모임 정보만 읽습니다(멤버가 되지 않음).
revoke all on function public.tastecard_preview_gathering(text, text) from public, anon, authenticated;
grant execute on function public.tastecard_preview_gathering(text, text) to anon, authenticated;

-- 6-d-3. v2.4 삭제 코드: 익명 세션을 잃은 사람도 지울 수 있어야 하므로 anon 에게도 엽니다.
--   · 코드는 96비트 무작위이고 slug 단위로 시간당 10회로 제한됩니다.
--   · 성공해도 응답은 건수·플래그뿐입니다(카드 내용 반환 없음).
revoke all on function public.tastecard_delete_card_with_code(text, text, uuid) from public, anon, authenticated;
grant execute on function public.tastecard_delete_card_with_code(text, text, uuid) to anon, authenticated, service_role;
revoke all on function public.tastecard_begin_delete_attempt(text) from public, anon, authenticated;
grant execute on function public.tastecard_begin_delete_attempt(text) to anon, authenticated, service_role;

-- 6-e. 운영 전용: service_role
do $$
declare
  f record;
begin
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p
      join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public'
       and p.proname in (
         'tastecard_cleanup_expired',
         'tastecard_purge_expired_sensitive',
         'tastecard_cleanup_orphan_anon_users',
         'tastecard_cron_purge_sensitive',
         'tastecard_cron_cleanup_expired',
         'tastecard_audit_function_privileges'
       )
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
    execute format('grant execute on function %s to service_role', f.sig);
  end loop;
end $$;

-- 6-f. 새로 만드는 TasteCard 함수의 기본 권한을 닫습니다.
--      · PostgreSQL 의 "함수는 PUBLIC 에 EXECUTE" 기본값은 ALTER DEFAULT PRIVILEGES
--        의 REVOKE 만으로는 pg_default_acl 에 확실히 반영되지 않는 경우가 있어
--        (Supabase/PGlite 포함), DDL 이벤트 트리거로 한 번 더 닫습니다.
--      · 대상은 public 스키마의 tastecard_* 함수로 한정합니다.
--        Supabase 내부 함수·확장(extension) 함수에는 영향을 주지 않습니다.
--      · 앞으로 public 스키마에 tastecard_* 함수를 새로 만들면 PUBLIC/anon/authenticated
--        실행 권한이 자동으로 붙지 않습니다. 공개할 함수는 GRANT EXECUTE 를 명시하세요.
--      · 위 6-a~6-e 의 명시적 GRANT 는 이 트리거 이후에 실행되므로 그대로 유지됩니다.
create or replace function public.tastecard_protect_new_functions()
returns event_trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  o record;
begin
  for o in
    select * from pg_event_trigger_ddl_commands()
     where object_type = 'function'
       and schema_name = 'public'
       and object_identity like 'public.tastecard\_%'
  loop
    begin
      execute format('revoke all on function %s from public, anon, authenticated', o.object_identity);
    exception when others then
      null;
    end;
  end loop;
end;
$$;

revoke all on function public.tastecard_protect_new_functions() from public, anon, authenticated;

do $$
begin
  begin
    drop event trigger if exists tastecard_protect_new_functions_trg;
    create event trigger tastecard_protect_new_functions_trg
      on ddl_command_end
      when tag in ('CREATE FUNCTION', 'ALTER FUNCTION')
      execute function public.tastecard_protect_new_functions();
    raise notice '새 함수는 기본적으로 PUBLIC/anon/authenticated 실행 권한이 없습니다(이벤트 트리거).';
  exception when others then
    raise notice '함수 기본 권한 이벤트 트리거를 만들지 못했습니다: % (새 함수는 GRANT 를 직접 확인하세요)', sqlerrm;
  end;
end $$;

-- ------------------------------------------------------------
-- 7. Realtime (카드 변경 구독 — RLS 가 적용됩니다)
--     cards 에는 민감정보가 없습니다. card_contact/card_allergy 는
--     발행하지 않으므로 Realtime payload 로 민감정보가 새지 않습니다.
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
-- 8. pg_cron — 만료 정리·민감정보 삭제·익명 계정 정리
--     이 함수들은 service_role 전용입니다. 스케줄러는 DB 관리자(postgres)로 등록합니다.
--     Supabase cron 은 UTC 로 동작합니다. 아래 주석에 KST 를 함께 적었습니다.
--
--     등록 예시(tastecard-seoul 에 실제 등록된 값과 같음):
--       · tastecard-purge-sensitive   '7 * * * *'      — 매시 7분 UTC (KST 매시 :07)
--         만료된 모임의 연락처·알레르기를 지웁니다. 매일 → 매시로 줄여
--         만료 후 민감정보 최대 노출 시간을 24시간에서 1시간으로 줄였습니다.
--       · tastecard-cleanup           '17 19 * * *'    — UTC 19:17 = KST 04:17
--         유예(7일)가 지난 모임 삭제 + 운영 로그·이벤트 정리.
--       · tastecard-anon-cleanup      '27 19 * * 0'    — UTC 일요일 19:27 = KST 월요일 04:27
--         90일 지난 고아 익명 계정 정리(주 1회). 최대 지연 7일 + 실행 시각 오차.
--
--     모든 잡은 tastecard_cron_runs 에 job/run_at/status/dry_run/deleted_count/error_message 만 남깁니다.
--     개인정보는 남기지 않습니다.
--
--     익명 계정 정리는 처음에 dry-run 으로 등록해 후보 수를 확인한 뒤 실제 삭제로 바꾸세요.
--       select public.tastecard_cleanup_orphan_anon_users(true);   -- dry-run (기본값)
--       select public.tastecard_cleanup_orphan_anon_users(false);  -- 실제 삭제
-- ------------------------------------------------------------
-- create extension if not exists pg_cron;
-- select cron.schedule(
--   'tastecard-purge-sensitive',
--   '7 * * * *',
--   $$ select public.tastecard_cron_purge_sensitive() $$
-- );
-- select cron.schedule(
--   'tastecard-cleanup',
--   '17 19 * * *',
--   $$ select public.tastecard_cron_cleanup_expired() $$
-- );
-- select cron.schedule(
--   'tastecard-anon-cleanup',
--   '27 19 * * 0',
--   $$ select public.tastecard_cleanup_orphan_anon_users(false) $$
-- );
-- -- 첫 실행 전 확인용 dry-run 잡(필요하면 잠시만 등록):
-- select cron.schedule(
--   'tastecard-anon-cleanup-dryrun',
--   '27 19 * * 0',
--   $$ select public.tastecard_cleanup_orphan_anon_users(true) $$
-- );

-- ------------------------------------------------------------
-- 9. 스키마 버전 기록
-- ------------------------------------------------------------
create table if not exists public.tastecard_schema_versions (
  version     text primary key,
  applied_at  timestamptz not null default now(),
  notes       text not null default ''
);

insert into public.tastecard_schema_versions (version, notes)
values ('2.3', 'P0/P1 보안·개인정보·운영 안정성 고도화')
on conflict (version) do nothing;

insert into public.tastecard_schema_versions (version, notes)
values ('2.4', '3단계 — 알레르기 동의 분리 · 19세 자기확인 · 삭제 코드 · 90일 익명 계정 정리 · pg_cron 운영 로그')
on conflict (version) do nothing;

revoke all on public.tastecard_schema_versions from anon, authenticated;
