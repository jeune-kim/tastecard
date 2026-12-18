/* ============================================================
   TasteCard v3.0 — Phase 1 스키마 (schema_v3.sql)

   상태: **Phase 1 구현.** v3 전용 Supabase 프로젝트에 실행합니다.
         (v2.4 운영 프로젝트에는 절대 실행하지 않습니다.)

   대상: v3 전용 Supabase 프로젝트 (예: tastecard-seoul-v3 · ap-northeast-2)
         v2.4 베이스라인(supabase_schema.sql)이 같은 프로젝트에 먼저 적용되어 있어야
         합니다 — 모임 멤버 검증(public.gathering_members·gatherings)을 읽기 전용으로
         참조하고, v2.4 의 함수 권한 자동 차단 트리거를 그대로 이용합니다.

   원칙 (v3/README.md 2장 확정 정책)
   1. v2.4 테이블은 **읽기만** 합니다(모임·멤버십 검증). 변경·삭제 없음.
   2. v3 테이블은 **추가만** 합니다. v2.4 스키마 파일은 손대지 않습니다.
   3. 모든 함수 이름은 `tastecard_v3_` 접두 — v2.4 의 자동 권한 차단 트리거
      (public.tastecard\_% 에만 적용)와 권한 감사가 그대로 걸리게 하기 위함입니다.
   4. 모든 쓰기는 RPC(SECURITY DEFINER)로만. 테이블에는 SELECT 정책만 둡니다.
   5. 민감정보(연락처·알레르기)는 `profile_sensitive` 에 격리하고 **소유자만** SELECT.
      상대에게는 `tastecard_v3_get_shared_profile()` 이 권한 확인 뒤 필드 단위로 잘라 반환합니다.
   6. 잠금 순서: auth.users(FOR SHARE) → profile_cards → follows/follow_permissions
      → personal_notes/contact_groups (v2.4 관행 유지, 교착 방지)

   Phase 1 범위 (브리프)
   · 이메일 6자리 OTP 인증 — Supabase Auth 가 담당(스키마 아님). v3 는
     "정식 계정인가"를 auth.users.is_anonymous 로만 판정하고, 앱이 쓰는 상태 RPC
     `tastecard_v3_account_state()` 를 제공합니다.
   · 익명 → 정식 연결 — user_id 가 유지되므로 소유권 이전 SQL 이 필요 없습니다.
     대신 연결 전/후 상태를 알려 주고, 기기 로컬 명함의 1회 가져오기
     `tastecard_v3_import_local_card()` 를 제공합니다(서버 명함이 있으면 덮어쓰지 않음).
   · 계정 복구 코드 — 고엔트로피(96비트) 코드, salt+SHA-256 해시만 저장, 1회용,
     재발급 시 이전 코드 즉시 무효, 시도 제한, **기본 비활성(v3_settings)**.
     복구 티켓은 세션을 만들지 않습니다(인증 우회 없음) — 운영자 확인용 단서입니다.
   · 고유 핸들 — 3~24자 `[a-z0-9_]`, 중복 불가, 자동 제안, 예약어 차단.
   · 개인 명함(My Card) — 서버 저장 + 버전(낙관적 동시성). v2.4 의 "개인 원본/모임 사본
     분리"와 일관: 프로필은 원본, 모임 카드는 v2.4 테이블 그대로(자동 동기화 없음).
   · 이름·핸들 검색 — 최소 필드만, 핸들은 기본 검색 가능 / 이름은 `searchable=true` 일 때만,
     차단 양방향 제외, rate limit.

   변경 이력
   - 2026-12-17  Phase 0 스텁 (픽희).
   - 2026-12-18  Phase 1 구현 (픽희) — 테이블 14 · RPC 20 · RLS · 권한 · 감사.
                 짚희 Stage 1 계약(v3-api-contract.md)과 대조해 DTO·오류 코드를 맞춤.
   ============================================================ */

-- ============================================================
-- 0. 실행 전 확인 (수동 체크리스트)
-- ============================================================
-- [ ] 대상 프로젝트가 v3 전용인가? (v2.4 운영 프로젝트가 아닌가)
-- [ ] v2.4 베이스라인(supabase_schema.sql)이 같은 프로젝트에 이미 적용되었는가?
-- [ ] Supabase Auth: Anonymous sign-ins = ON, Email = ON(OTP)
-- [ ] Manual Linking = ON (익명 → 정식 identity 연결, updateUser({email}) 사용 시)
-- [ ] 실행 후 Project Settings → API → Reload schema cache
-- [ ] migrations/v3.0/verify.sql 로 확인

-- ============================================================
-- 1. 확장 · 공통 헬퍼
-- ============================================================
-- gen_random_uuid()·sha256() 는 Supabase(PGlite 포함)에 기본 제공됩니다.
-- 별도 스키마에 설치해야 하는 환경이면 SQL Editor 에서 미리 설치하세요.
do $$
begin
  begin
    create extension if not exists pgcrypto;
  exception when others then
    raise notice 'pgcrypto 확장을 만들지 못했습니다(이미 제공되면 무시): %', sqlerrm;
  end;
end $$;

-- ------------------------------------------------------------
-- 1-1. 호출자 확인
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_require_uid()
returns uuid
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
begin
  if v_uid is null then
    raise exception '세션이 필요합니다. 페이지를 새로고침해 주세요.'
      using errcode = '28000', hint = 'auth_required';
  end if;
  return v_uid;
end;
$$;

/**
 * v3 쓰기의 유일한 관문 — 정식(연결된) 계정인지 확인합니다.
 * ⚠️ JWT 의 is_anonymous 클레임은 연결 직후 몇 초간 true 로 남습니다.
 *    그래서 클레임이 아니라 auth.users.is_anonymous **컬럼**을 봅니다.
 */
create or replace function public.tastecard_v3_require_permanent()
returns uuid
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
  v_anon boolean;
begin
  if v_uid is null then
    raise exception '세션이 필요합니다. 페이지를 새로고침해 주세요.'
      using errcode = '28000', hint = 'auth_required';
  end if;
  select u.is_anonymous into v_anon from auth.users u where u.id = v_uid;
  if v_anon is null then
    raise exception '계정을 찾을 수 없습니다.' using errcode = '28000', hint = 'auth_required';
  end if;
  if v_anon then
    raise exception '계정 연결(이메일 인증)이 필요합니다.'
      using errcode = '42501', hint = 'identity_required';
  end if;
  return v_uid;
end;
$$;

-- ------------------------------------------------------------
-- 1-2. 문자열·배열 정제 (v2.4 와 같은 규칙, v3 접두)
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_clean_text(p_value text, p_max int default 50)
returns text
language plpgsql
immutable
set search_path = public, pg_temp
as $$
declare
  v text;
begin
  v := coalesce(p_value, '');
  v := regexp_replace(v, '[[:cntrl:]]', '', 'g');
  v := regexp_replace(v, '<[^>]*>', '', 'g');
  v := btrim(regexp_replace(v, '[[:space:]]+', ' ', 'g'));
  if char_length(v) > p_max then
    raise exception '항목은 %자까지 입력할 수 있습니다.', p_max
      using errcode = '22023', hint = 'invalid_input';
  end if;
  return v;
end;
$$;

create or replace function public.tastecard_v3_clean_array(
  p_values jsonb,
  p_max_items int default 20,
  p_max_len int default 50,
  p_field text default 'items'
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
    raise exception '% 항목이 너무 많습니다. (최대 %개)', p_field, p_max_items
      using errcode = '22023', hint = 'invalid_input';
  end if;
  for v_item in select * from jsonb_array_elements(p_values) loop
    if jsonb_typeof(v_item) <> 'string' then
      continue;
    end if;
    v_text := public.tastecard_v3_clean_text(v_item #>> '{}', p_max_len);
    if v_text = '' then
      continue;
    end if;
    if not (v_text = any(v_out)) then
      v_out := array_append(v_out, v_text);
    end if;
    if array_length(v_out, 1) > p_max_items then
      raise exception '% 항목이 너무 많습니다. (최대 %개)', p_field, p_max_items
        using errcode = '22023', hint = 'invalid_input';
    end if;
  end loop;
  return v_out;
end;
$$;

-- ------------------------------------------------------------
-- 1-3. 핸들 정규화·검증 (3~24자 [a-z0-9_])
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_normalize_handle(p_handle text)
returns text
language sql
immutable
set search_path = public, pg_temp
as $$
  select lower(btrim(coalesce(p_handle, '')));
$$;

create or replace function public.tastecard_v3_valid_handle(p_handle text)
returns boolean
language sql
immutable
set search_path = public, pg_temp
as $$
  select coalesce(p_handle, '') ~ '^[a-z0-9_]{3,24}$';
$$;

/** 서비스·운영·혼동을 막기 위한 예약어. 소문자 비교. */
create or replace function public.tastecard_v3_reserved_handles()
returns text[]
language sql
immutable
set search_path = public, pg_temp
as $$
  select array[
    'admin','administrator','root','system','support','help','official','tastecard','pickle',
    'api','app','www','mail','email','me','my','user','users','guest','anonymous','anon',
    'follow','following','followers','search','settings','account','accounts','profile',
    'gathering','gatherings','group','groups','note','notes','block','blocks','test','preview',
    'operator','staff','team','cs','privacy','legal'
  ]::text[];
$$;

-- ------------------------------------------------------------
-- 1-4. Rate limit · 감사 이벤트 (개인정보 0건)
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_rate_check(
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
  -- 같은 키의 동시 요청을 직렬화해 제한을 넘기지 못하게 합니다(v2.4 방식).
  perform pg_advisory_xact_lock(hashtextextended('v3rl:' || p_key || ':' || p_action, 0));

  select count(*) into v_count
    from public.network_events e
   where e.kind = 'rate' and e.subject_key = p_key and e.action = p_action
     and e.at > now() - p_window;

  if v_count >= p_limit then
    raise exception '요청이 너무 잦습니다. 잠시 후 다시 시도해 주세요.'
      using errcode = 'P0001', hint = 'rate_limited';
  end if;

  insert into public.network_events (kind, actor, action, subject_key)
  values ('rate', v_uid, left(p_action, 40), left(coalesce(p_key, ''), 80));

  delete from public.network_events where kind = 'rate' and at < now() - interval '30 days';
end;
$$;

/**
 * 최근 창의 시도 횟수만 셉니다. 실패를 돌려주는 RPC 는 예외를 던지면 시도 기록이
 * 롤백되므로(v2.4 begin_delete_attempt 와 같은 이유), "세고 → 기록 → 정상 반환" 순서로 씁니다.
 */
create or replace function public.tastecard_v3_rate_count(
  p_key text,
  p_action text,
  p_window interval
)
returns int
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_count int;
begin
  select count(*) into v_count
    from public.network_events e
   where e.kind = 'rate' and e.subject_key = p_key and e.action = p_action
     and e.at > now() - p_window;
  return v_count;
end;
$$;

/** 시도 기록 — 정상 반환되는 RPC 가 커밋되도록 별도 insert. */
create or replace function public.tastecard_v3_rate_note(p_key text, p_action text)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  insert into public.network_events (kind, actor, action, subject_key)
  values ('rate', auth.uid(), left(p_action, 40), left(coalesce(p_key, ''), 80));
end;
$$;

create or replace function public.tastecard_v3_log_event(
  p_action text,
  p_actor uuid,
  p_target uuid,
  p_meta jsonb default '{}'::jsonb
)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  insert into public.network_events (kind, actor, target, action, meta)
  values (
    'audit',
    p_actor,
    p_target,
    left(coalesce(p_action, 'unknown'), 40),
    -- 소개 문구·연락처 같은 개인정보는 절대 넣지 않습니다(호출부 책임 + 여기서도 키를 제한).
    coalesce(p_meta, '{}'::jsonb) - 'intro' - 'contact' - 'allergies' - 'note' - 'greeting'
  );
end;
$$;

-- ------------------------------------------------------------
-- 1-5. 복구 코드 생성·해시 (v2.4 삭제 코드와 같은 방식)
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_code_hash(p_code text, p_salt text)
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

/** 96비트 난수 6묶음(xxxx-xxxx-xxxx-xxxx-xxxx-xxxx). gen_random_uuid 는 암호학적 난수. */
create or replace function public.tastecard_v3_new_code()
returns text
language plpgsql
volatile
set search_path = public, pg_temp
as $$
declare
  v_hex text;
begin
  v_hex := substr(replace(gen_random_uuid()::text || replace(gen_random_uuid()::text, '-', '')
                          || replace(gen_random_uuid()::text, '-', ''), '-', ''), 1, 24);
  return substr(v_hex, 1, 4) || '-' || substr(v_hex, 5, 4) || '-' || substr(v_hex, 9, 4) || '-' ||
         substr(v_hex, 13, 4) || '-' || substr(v_hex, 17, 4) || '-' || substr(v_hex, 21, 4);
end;
$$;

/** 32바이트 난수 hex — salt·복구 티켓에 씁니다. */
create or replace function public.tastecard_v3_new_token()
returns text
language sql
volatile
set search_path = public, pg_temp
as $$
  select replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
$$;

-- ------------------------------------------------------------
-- 1-6. 계정 행 잠금 (정리 작업과의 경쟁 방지)
-- ------------------------------------------------------------
/**
 * v3 쓰기 RPC 첫 줄에서 호출합니다. auth.users 행에 FOR SHARE 를 잡아,
 * 90일 익명 정리(FOR UPDATE SKIP LOCKED)가 “쓰는 중인 사용자”를 지우지 못하게 합니다.
 * v2.4 개설·참여 RPC 와 같은 방식(잠금 순서: auth.users → 나머지).
 */
create or replace function public.tastecard_v3_touch_user(p_uid uuid)
returns void
language plpgsql
volatile
security definer
set search_path = public, pg_temp
as $$
begin
  perform 1 from auth.users u where u.id = p_uid for share;
  if not found then
    raise exception '계정을 찾을 수 없습니다.' using errcode = '28000', hint = 'auth_required';
  end if;
end;
$$;

-- ------------------------------------------------------------
-- 1-7. 운영 설정 (복구 기능 기본 비활성 등)
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_setting(p_key text)
returns text
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_value text;
begin
  select s.value into v_value from public.v3_settings s where s.key = p_key;
  return v_value;
end;
$$;

create or replace function public.tastecard_v3_recovery_enabled()
returns boolean
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
begin
  return coalesce(public.tastecard_v3_setting('recovery_enabled') = 'on', false);
end;
$$;

-- ============================================================
-- 2. 테이블 14개
-- ============================================================

-- 2-1. profile_cards — 공개 가능한 취향 명함(원본). 팔로워에게 공개.
create table if not exists public.profile_cards (
  user_id    uuid primary key references auth.users(id) on delete cascade,
  handle     text,
  name_ko    text not null default '',
  name_en    text not null default '',
  likes      text[] not null default '{}',
  avoids     text[] not null default '{}',
  notes      text[] not null default '{}',
  "into"     text[] not null default '{}',
  regions    text[] not null default '{}',
  drink_preferences text[] not null default '{}',
  no_alcohol boolean not null default false,
  role       text not null default '',
  theme      text not null default 'ivory',
  version    int  not null default 1,
  visibility text not null default 'followers' check (visibility in ('followers')),
  searchable boolean not null default false,
  adult_confirmed boolean not null default false,
  adult_confirmed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint profile_cards_handle_shape check (handle is null or handle ~ '^[a-z0-9_]{3,24}$'),
  constraint profile_cards_name_len check (char_length(name_ko) <= 30 and char_length(name_en) <= 40)
);

-- 핸들은 소문자 유일. 아직 정하지 않은 사용자(null)는 여러 명 있어도 됩니다.
create unique index if not exists profile_cards_handle_key
  on public.profile_cards (handle) where handle is not null;
create index if not exists profile_cards_name_idx
  on public.profile_cards (lower(name_ko), lower(name_en));

-- 2-2. profile_sensitive — 연락처·알레르기(소유자만). 상대는 RPC 경유.
create table if not exists public.profile_sensitive (
  user_id        uuid primary key references auth.users(id) on delete cascade,
  contact        text not null default '',
  allergies      text[] not null default '{}',
  allergy_status text not null default 'unknown'
                 check (allergy_status in ('listed','none','unknown')),
  allergy_collect_consent boolean not null default false,
  allergy_collect_consented_at timestamptz,
  allergy_share_policy text not null default 'per_recipient'
                 check (allergy_share_policy in ('per_recipient')),
  updated_at     timestamptz not null default now(),
  constraint profile_sensitive_listed_needs_items
    check (allergy_status <> 'listed' or cardinality(allergies) > 0),
  constraint profile_sensitive_none_has_no_items
    check (allergy_status <> 'none' or cardinality(allergies) = 0),
  constraint profile_sensitive_unknown_has_no_items
    check (allergy_status <> 'unknown' or cardinality(allergies) = 0),
  -- 수집 동의 없이는 알레르기 값을 저장하지 않습니다(v2.4 2단계 동의 유지).
  constraint profile_sensitive_needs_collect_consent
    check (allergy_collect_consent or (cardinality(allergies) = 0 and allergy_status = 'unknown')),
  constraint profile_sensitive_contact_len check (char_length(contact) <= 80)
);

-- 2-3. follows — 단방향 관계(요청→승인).
create table if not exists public.follows (
  follower_id uuid not null references auth.users(id) on delete cascade,
  followee_id uuid not null references auth.users(id) on delete cascade,
  source_gathering_id uuid references public.gatherings(id) on delete set null,
  created_at  timestamptz not null default now(),
  primary key (follower_id, followee_id),
  constraint follows_no_self check (follower_id <> followee_id)
);
create index if not exists follows_followee_idx on public.follows (followee_id, created_at desc);

-- 2-4. follow_permissions — 상대별 공개 범위(권한의 단일 출처).
create table if not exists public.follow_permissions (
  follower_id uuid not null,
  followee_id uuid not null,
  contact_shared boolean not null default false,
  allergy_shared boolean not null default false,
  updated_at timestamptz not null default now(),
  primary key (follower_id, followee_id),
  foreign key (follower_id, followee_id)
    references public.follows(follower_id, followee_id) on delete cascade
);

-- 2-5. follow_requests — 요청 상태 머신.
create table if not exists public.follow_requests (
  id uuid primary key default gen_random_uuid(),
  requester_id uuid not null references auth.users(id) on delete cascade,
  target_id    uuid not null references auth.users(id) on delete cascade,
  status text not null default 'pending'
         check (status in ('pending','accepted','rejected','cancelled','expired')),
  source_gathering_id uuid references public.gatherings(id) on delete set null,
  -- 요청자가 요청 단계에서만 여는 임시 공개 범위(승인 뒤 영구 권한이 되지 않음).
  disclosure_contact boolean not null default false,
  disclosure_allergy boolean not null default false,
  created_at timestamptz not null default now(),
  responded_at timestamptz,
  expires_at timestamptz,
  constraint follow_requests_no_self check (requester_id <> target_id)
);
create unique index if not exists follow_requests_one_pending
  on public.follow_requests (requester_id, target_id) where status = 'pending';
create index if not exists follow_requests_target_idx
  on public.follow_requests (target_id, status, created_at desc);
create index if not exists follow_requests_requester_idx
  on public.follow_requests (requester_id, status, created_at desc);

-- 2-6. follow_request_intros — 요청에만 쓰는 소개(정책 변경 시 DELETE 한 줄).
create table if not exists public.follow_request_intros (
  request_id uuid primary key references public.follow_requests(id) on delete cascade,
  company text not null default '', title text not null default '',
  school text not null default '', met_context text not null default '',
  intro text not null default '', greeting text not null default '',
  created_at timestamptz not null default now()
);

-- 2-7. personal_notes — 내가 쓴 개인 메모(소유자만).
create table if not exists public.personal_notes (
  owner_id uuid not null references auth.users(id) on delete cascade,
  followee_id uuid not null references auth.users(id) on delete cascade,
  note text not null default '' check (char_length(note) <= 1000),
  updated_at timestamptz not null default now(),
  primary key (owner_id, followee_id)
);

-- 2-8·2-9. 그룹(소유자만).
create table if not exists public.contact_groups (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 30),
  sort int not null default 0,
  created_at timestamptz not null default now()
);
create table if not exists public.contact_group_members (
  group_id uuid not null references public.contact_groups(id) on delete cascade,
  followee_id uuid not null references auth.users(id) on delete cascade,
  owner_id uuid not null references auth.users(id) on delete cascade,
  added_at timestamptz not null default now(),
  primary key (group_id, followee_id)
);
create index if not exists contact_group_members_owner_idx
  on public.contact_group_members (owner_id, followee_id);

-- 2-10. blocks — 차단(모임 기능과 독립).
create table if not exists public.blocks (
  blocker_id uuid not null references auth.users(id) on delete cascade,
  blocked_id uuid not null references auth.users(id) on delete cascade,
  reason text not null default '',
  created_at timestamptz not null default now(),
  primary key (blocker_id, blocked_id),
  constraint blocks_no_self check (blocker_id <> blocked_id)
);

-- 2-11. network_events — 감사·rate limit (개인정보 0건).
create table if not exists public.network_events (
  id bigserial primary key,
  kind text not null default 'audit' check (kind in ('audit','rate')),
  actor  uuid,
  target uuid,
  action text not null,
  subject_key text not null default '',
  meta jsonb not null default '{}'::jsonb,
  at timestamptz not null default now()
);
create index if not exists network_events_actor_idx on public.network_events (actor, at desc);
create index if not exists network_events_target_idx on public.network_events (target, at desc);
create index if not exists network_events_rate_idx on public.network_events (kind, subject_key, action, at);

-- 2-12. account_recovery_codes — 계정 복구 코드(해시만). 사용자당 1개(재발급 = 교체).
create table if not exists public.account_recovery_codes (
  user_id     uuid primary key references auth.users(id) on delete cascade,
  code_hash   text not null,
  salt        text not null,
  fail_count  int not null default 0,
  last_failed_at timestamptz,
  rotated_at  timestamptz not null default now(),
  used_at     timestamptz,
  created_at  timestamptz not null default now()
);

-- 2-13. recovery_tickets — 복구 코드 확인 뒤 발급되는 1회용 티켓(세션을 만들지 않음).
create table if not exists public.recovery_tickets (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  ticket_hash text not null,
  salt text not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  used_at timestamptz
);
create index if not exists recovery_tickets_user_idx on public.recovery_tickets (user_id, created_at desc);

-- 2-14. v3_settings — 운영 스위치(복구 기능 기본 OFF). service_role·SQL Editor 전용.
create table if not exists public.v3_settings (
  key text primary key,
  value text not null,
  updated_at timestamptz not null default now()
);
insert into public.v3_settings (key, value)
values ('recovery_enabled', 'off'), ('schema_version', '3.0-phase1')
on conflict (key) do nothing;

-- ============================================================
-- 3. 내부 헬퍼 — 공개 프로필 조각 만들기
-- ============================================================
create or replace function public.tastecard_v3_card_json(p uuid, p_full boolean default true)
returns jsonb
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select jsonb_build_object(
    'userId', c.user_id,
    'handle', c.handle,
    'version', c.version,
    'updatedAt', c.updated_at,
    'card', case when p_full then jsonb_build_object(
      'nameKo', c.name_ko, 'nameEn', c.name_en,
      'likes', to_jsonb(c.likes), 'avoids', to_jsonb(c.avoids),
      'notes', to_jsonb(c.notes), 'into', to_jsonb(c."into"),
      'regions', to_jsonb(c.regions), 'drinkPrefs', to_jsonb(c.drink_preferences),
      'noAlcohol', c.no_alcohol, 'role', c.role, 'theme', c.theme
    ) else jsonb_build_object(
      'nameKo', c.name_ko, 'nameEn', c.name_en,
      'noAlcohol', c.no_alcohol, 'theme', c.theme
    ) end,
    'displayName', jsonb_build_object('ko', c.name_ko, 'en', c.name_en)
  )
  from public.profile_cards c
  where c.user_id = p;
$$;

/** 두 사용자 사이 관계(차단은 별도 판정). */
create or replace function public.tastecard_v3_relationship(p_me uuid, p_other uuid)
returns text
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select case
    when p_me = p_other then 'self'
    when exists (select 1 from public.follows f where f.follower_id = p_me and f.followee_id = p_other)
     and exists (select 1 from public.follows f where f.follower_id = p_other and f.followee_id = p_me) then 'mutual'
    when exists (select 1 from public.follows f where f.follower_id = p_me and f.followee_id = p_other) then 'following'
    when exists (select 1 from public.follows f where f.follower_id = p_other and f.followee_id = p_me) then 'follower'
    when exists (select 1 from public.follow_requests r where r.requester_id = p_me and r.target_id = p_other and r.status = 'pending') then 'pending_out'
    when exists (select 1 from public.follow_requests r where r.requester_id = p_other and r.target_id = p_me and r.status = 'pending') then 'pending_in'
    else 'none'
  end;
$$;

create or replace function public.tastecard_v3_blocked(p_a uuid, p_b uuid)
returns boolean
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
begin
  -- RLS 정책이 이 함수를 호출하므로 authenticated 실행 권한이 필요합니다.
  -- 대신 호출자는 당사자일 때만 답을 얻습니다(남의 차단 관계 조회 차단).
  if v_uid is not null and p_a is distinct from v_uid and p_b is distinct from v_uid then
    return false;
  end if;
  return exists (
    select 1 from public.blocks b
     where (b.blocker_id = p_a and b.blocked_id = p_b)
        or (b.blocker_id = p_b and b.blocked_id = p_a)
  );
end;
$$;

/** 이름 정규화(검색용): 소문자 + 공백 제거. */
create or replace function public.tastecard_v3_norm(p_text text)
returns text
language sql
immutable
set search_path = public, pg_temp
as $$
  select lower(regexp_replace(coalesce(p_text, ''), '[[:space:]]+', '', 'g'));
$$;

-- ============================================================
-- 4. RPC — 계정 상태 · 연결 준비
-- ============================================================
/**
 * 앱이 부팅할 때 쓰는 상태 조회. 익명이어도 호출할 수 있습니다(읽기 전용).
 *   isPermanent=false 이면 v3 쓰기 RPC 는 identity_required 로 거부됩니다.
 */
create or replace function public.tastecard_v3_account_state()
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_uid();
  v_anon boolean;
  v_email text;
  v_profile public.profile_cards;
  v_sens public.profile_sensitive;
begin
  select u.is_anonymous, u.email into v_anon, v_email from auth.users u where u.id = v_uid;
  select * into v_profile from public.profile_cards c where c.user_id = v_uid;
  select * into v_sens from public.profile_sensitive s where s.user_id = v_uid;

  return jsonb_build_object(
    'userId', v_uid,
    'isAnonymous', coalesce(v_anon, true),
    'isPermanent', coalesce(v_anon, true) = false,
    'emailLinked', v_email is not null and v_email <> '',
    'hasProfile', v_profile.user_id is not null,
    'handle', v_profile.handle,
    'adultConfirmed', coalesce(v_profile.adult_confirmed, false),
    'hasSensitive', v_sens.user_id is not null,
    'recoveryEnabled', public.tastecard_v3_recovery_enabled(),
    'hasRecoveryCode', exists (select 1 from public.account_recovery_codes r where r.user_id = v_uid),
    'schemaVersion', public.tastecard_v3_setting('schema_version')
  );
end;
$$;

/**
 * 기기 로컬 명함(localStorage) 1회 가져오기 — v2.4 "개인 원본/모임 사본" 원칙 유지.
 * · 서버 프로필이 이미 있으면 **덮어쓰지 않고** profile_exists + serverCard 를 돌려줍니다.
 * · 연락처·알레르기는 절대 여기로 받지 않습니다(별도 동의 RPC 전용).
 */
create or replace function public.tastecard_v3_import_local_card(
  p_card jsonb,
  p_adult_confirmed boolean default false,
  p_handle text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_out jsonb;
begin
  if exists (select 1 from public.profile_cards c where c.user_id = v_uid) then
    return jsonb_build_object(
      'ok', false, 'hint', 'profile_exists',
      'serverCard', public.tastecard_v3_card_json(v_uid, true)
    );
  end if;
  v_out := public.tastecard_v3_save_profile_card(p_card, 0, p_adult_confirmed, p_handle);
  return v_out || jsonb_build_object('imported', true);
end;
$$;

-- ============================================================
-- 5. RPC — 개인 명함(My Card) 저장·조회
-- ============================================================
/**
 * 개인 명함 UPSERT. 낙관적 동시성(version).
 *   p_expected_version = 0 이면 신규 생성, 그 외에는 현재 version 과 같아야 합니다.
 *   불일치 → {ok:false, hint:'version_conflict', serverCard} (앱이 새로고침 안내)
 *   신규 생성 시 19세 자기확인(p_adult_confirmed) 필수(확정 정책 ⑪).
 *   민감정보(연락처·알레르기) 키는 **무시**합니다 — set_profile_sensitive 로만 저장됩니다.
 */
create or replace function public.tastecard_v3_save_profile_card(
  p_card jsonb,
  p_expected_version int default 0,
  p_adult_confirmed boolean default false,
  p_handle text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_row public.profile_cards;
  v_cur int;
  v_name_ko text;
  v_name_en text;
  v_handle text;
  v_version int;
begin
  perform public.tastecard_v3_touch_user(auth.uid());
  if p_card is null or jsonb_typeof(p_card) <> 'object' then
    raise exception '명함 데이터가 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if octet_length(p_card::text) > 8192 then
    raise exception '입력한 내용이 너무 큽니다. 항목을 조금 줄여 주세요.'
      using errcode = '22023', hint = 'payload_too_large';
  end if;

  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:save_profile', 60, interval '1 hour');

  v_name_ko := public.tastecard_v3_clean_text(p_card ->> 'nameKo', 30);
  v_name_en := public.tastecard_v3_clean_text(p_card ->> 'nameEn', 40);
  if v_name_ko = '' and v_name_en = '' then
    raise exception '이름을 입력해 주세요.' using errcode = '22023', hint = 'name_required';
  end if;

  select * into v_row from public.profile_cards c where c.user_id = v_uid for update;

  if v_row.user_id is null then
    if coalesce(p_expected_version, 0) <> 0 then
      return jsonb_build_object('ok', false, 'hint', 'version_conflict', 'serverCard', null);
    end if;
    if p_adult_confirmed is not true then
      raise exception '만 19세 이상 자기확인이 필요합니다.' using errcode = '22023', hint = 'adult_required';
    end if;
    v_handle := null;
    if p_handle is not null and btrim(p_handle) <> '' then
      v_handle := public.tastecard_v3_normalize_handle(p_handle);
      perform public.tastecard_v3_assert_handle(v_handle, v_uid);
    end if;

    insert into public.profile_cards (
      user_id, handle, name_ko, name_en, likes, avoids, notes, "into", regions,
      drink_preferences, no_alcohol, role, theme, version, adult_confirmed, adult_confirmed_at
    ) values (
      v_uid, v_handle, v_name_ko, v_name_en,
      public.tastecard_v3_clean_array(p_card -> 'likes', 20, 50, '좋아하는 음식'),
      public.tastecard_v3_clean_array(p_card -> 'avoids', 20, 50, '못 먹는 음식'),
      public.tastecard_v3_clean_array(p_card -> 'notes', 20, 50, '기타'),
      public.tastecard_v3_clean_array(p_card -> 'into', 20, 50, '요즘 빠진 것'),
      public.tastecard_v3_clean_array(p_card -> 'regions', 20, 40, '지역'),
      public.tastecard_v3_clean_array(p_card -> 'drinkPrefs', 20, 40, '술 취향'),
      coalesce((p_card ->> 'noAlcohol')::boolean, false),
      public.tastecard_v3_clean_text(p_card ->> 'role', 60),
      case when p_card ->> 'theme' in ('ivory','obsidian') then p_card ->> 'theme' else 'ivory' end,
      1, true, now()
    );
    perform public.tastecard_v3_log_event('profile_created', v_uid, v_uid, '{}'::jsonb);
    return public.tastecard_v3_card_json(v_uid, true) || jsonb_build_object('ok', true, 'created', true);
  end if;

  v_cur := v_row.version;
  if coalesce(p_expected_version, 0) <> v_cur then
    return jsonb_build_object('ok', false, 'hint', 'version_conflict',
                              'serverVersion', v_cur,
                              'serverCard', public.tastecard_v3_card_json(v_uid, true));
  end if;

  update public.profile_cards c set
    name_ko = v_name_ko,
    name_en = v_name_en,
    likes = public.tastecard_v3_clean_array(p_card -> 'likes', 20, 50, '좋아하는 음식'),
    avoids = public.tastecard_v3_clean_array(p_card -> 'avoids', 20, 50, '못 먹는 음식'),
    notes = public.tastecard_v3_clean_array(p_card -> 'notes', 20, 50, '기타'),
    "into" = public.tastecard_v3_clean_array(p_card -> 'into', 20, 50, '요즘 빠진 것'),
    regions = public.tastecard_v3_clean_array(p_card -> 'regions', 20, 40, '지역'),
    drink_preferences = public.tastecard_v3_clean_array(p_card -> 'drinkPrefs', 20, 40, '술 취향'),
    no_alcohol = coalesce((p_card ->> 'noAlcohol')::boolean, false),
    role = public.tastecard_v3_clean_text(p_card ->> 'role', 60),
    theme = case when p_card ->> 'theme' in ('ivory','obsidian') then p_card ->> 'theme' else c.theme end,
    version = c.version + 1,
    updated_at = now()
  where c.user_id = v_uid
  returning c.version into v_version;

  perform public.tastecard_v3_log_event('profile_updated', v_uid, v_uid,
                                        jsonb_build_object('version', v_version));
  return public.tastecard_v3_card_json(v_uid, true) || jsonb_build_object('ok', true, 'created', false);
end;
$$;

/** 핸들 검증 + 중복·예약어 확인(내부). 위반 시 예외. */
create or replace function public.tastecard_v3_assert_handle(p_handle text, p_uid uuid)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  if not public.tastecard_v3_valid_handle(p_handle) then
    raise exception 'TasteCard ID는 3~24자의 영문 소문자·숫자·밑줄(_)만 쓸 수 있습니다.'
      using errcode = '22023', hint = 'invalid_handle';
  end if;
  if p_handle = any (public.tastecard_v3_reserved_handles()) then
    raise exception '이 TasteCard ID는 사용할 수 없습니다.' using errcode = '22023', hint = 'handle_reserved';
  end if;
  if exists (select 1 from public.profile_cards c
              where c.handle = p_handle and (p_uid is null or c.user_id <> p_uid)) then
    raise exception '이미 사용 중인 TasteCard ID입니다.' using errcode = '23505', hint = 'handle_taken';
  end if;
end;
$$;

create or replace function public.tastecard_v3_set_handle(p_handle text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_handle text := public.tastecard_v3_normalize_handle(p_handle);
  v_old text;
begin
  perform public.tastecard_v3_touch_user(auth.uid());
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:set_handle', 10, interval '1 day');

  select c.handle into v_old from public.profile_cards c where c.user_id = v_uid for update;
  if not found then
    raise exception '먼저 내 명함을 만들어 주세요.' using errcode = 'P0001', hint = 'profile_required';
  end if;
  if v_old is not distinct from v_handle then
    return jsonb_build_object('ok', true, 'handle', v_handle, 'changed', false);
  end if;

  perform public.tastecard_v3_assert_handle(v_handle, v_uid);

  begin
    update public.profile_cards set handle = v_handle, updated_at = now() where user_id = v_uid;
  exception when unique_violation then
    raise exception '이미 사용 중인 TasteCard ID입니다.' using errcode = '23505', hint = 'handle_taken';
  end;

  perform public.tastecard_v3_log_event('handle_set', v_uid, v_uid, '{}'::jsonb);
  return jsonb_build_object('ok', true, 'handle', v_handle, 'changed', true, 'previous', v_old);
end;
$$;

/** 사용 가능 여부만 확인(중복 조회 채널이므로 rate limit). */
create or replace function public.tastecard_v3_handle_available(p_handle text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_handle text := public.tastecard_v3_normalize_handle(p_handle);
begin
  if not public.tastecard_v3_valid_handle(v_handle) then
    return jsonb_build_object('available', false, 'hint', 'invalid_handle', 'handle', v_handle);
  end if;
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:handle_available', 120, interval '1 hour');
  if v_handle = any (public.tastecard_v3_reserved_handles()) then
    return jsonb_build_object('available', false, 'hint', 'handle_reserved', 'handle', v_handle);
  end if;
  return jsonb_build_object(
    'available', not exists (select 1 from public.profile_cards c where c.handle = v_handle),
    'handle', v_handle
  );
end;
$$;

/**
 * 핸들 자동 제안 — 씨앗 문자열(이름·이메일 앞부분 등)에서 [a-z0-9_] 만 남기고
 * 3~24자로 다듬은 뒤, 이미 쓰이면 숫자를 붙여 3개까지 제안합니다.
 * 한글은 남길 수 없으므로(정책상 영문만) 기본어 + 숫자로 제안합니다.
 */
create or replace function public.tastecard_v3_suggest_handle(p_seed text default '')
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_base text;
  v_try text;
  v_out text[] := '{}';
  i int := 0;
  n int;
begin
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:suggest_handle', 60, interval '1 hour');

  v_base := lower(coalesce(p_seed, ''));
  v_base := regexp_replace(v_base, '[^a-z0-9_]+', '_', 'g');
  v_base := regexp_replace(v_base, '_+', '_', 'g');
  v_base := btrim(v_base, '_');
  if char_length(v_base) < 3 then
    v_base := 'taster';
  end if;
  v_base := substr(v_base, 1, 18);
  if char_length(v_base) < 3 then
    v_base := 'taster';
  end if;

  while i < 5 and coalesce(array_length(v_out, 1), 0) < 3 loop
    i := i + 1;
    if i = 1 then
      v_try := v_base;
    else
      v_try := substr(v_base, 1, 18) || lpad((floor(random() * 9000) + 1000)::int::text, 4, '0');
    end if;
    v_try := substr(v_try, 1, 24);
    if not public.tastecard_v3_valid_handle(v_try) then
      continue;
    end if;
    if v_try = any (public.tastecard_v3_reserved_handles()) then
      continue;
    end if;
    if exists (select 1 from public.profile_cards c where c.handle = v_try) then
      continue;
    end if;
    if not (v_try = any (v_out)) then
      v_out := array_append(v_out, v_try);
    end if;
  end loop;

  -- 5번 모두 실패하면 결정적 fallback(난수 접미어)으로 채웁니다.
  n := 1;
  while coalesce(array_length(v_out, 1), 0) < 3 and n < 10 loop
    v_try := 'taster' || substr(public.tastecard_v3_new_token(), 1, 6);
    if not exists (select 1 from public.profile_cards c where c.handle = v_try) then
      v_out := array_append(v_out, v_try);
    end if;
    n := n + 1;
  end loop;

  return jsonb_build_object('suggestions', to_jsonb(v_out));
end;
$$;

/**
 * 내 명함 조회 — 본인 프로필 + 민감정보(본인만) + 핸들.
 * 프로필이 없으면 {ok:true, exists:false} 로 답해 UI 가 생성 화면을 그립니다.
 */
create or replace function public.tastecard_v3_get_my_profile()
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_uid();
  v_profile public.profile_cards;
  v_sens public.profile_sensitive;
  v_rec public.account_recovery_codes;
begin
  select * into v_profile from public.profile_cards c where c.user_id = v_uid;
  if v_profile.user_id is null then
    return jsonb_build_object('ok', true, 'exists', false, 'userId', v_uid);
  end if;
  select * into v_sens from public.profile_sensitive s where s.user_id = v_uid;
  select * into v_rec from public.account_recovery_codes r where r.user_id = v_uid;

  return jsonb_build_object(
    'ok', true, 'exists', true,
    'userId', v_uid,
    'handle', v_profile.handle,
    'version', v_profile.version,
    'updatedAt', v_profile.updated_at,
    'searchable', v_profile.searchable,
    'adultConfirmed', v_profile.adult_confirmed,
    'card', jsonb_build_object(
      'nameKo', v_profile.name_ko, 'nameEn', v_profile.name_en,
      'likes', to_jsonb(v_profile.likes), 'avoids', to_jsonb(v_profile.avoids),
      'notes', to_jsonb(v_profile.notes), 'into', to_jsonb(v_profile."into"),
      'regions', to_jsonb(v_profile.regions), 'drinkPrefs', to_jsonb(v_profile.drink_preferences),
      'noAlcohol', v_profile.no_alcohol, 'role', v_profile.role, 'theme', v_profile.theme
    ),
    'sensitive', jsonb_build_object(
      'contact', coalesce(v_sens.contact, ''),
      'allergies', to_jsonb(coalesce(v_sens.allergies, '{}'::text[])),
      'allergyStatus', coalesce(v_sens.allergy_status, 'unknown'),
      'allergyCollectConsent', coalesce(v_sens.allergy_collect_consent, false)
    ),
    'recovery', jsonb_build_object(
      'enabled', public.tastecard_v3_recovery_enabled(),
      'hasCode', v_rec.user_id is not null and v_rec.used_at is null,
      'issuedAt', v_rec.rotated_at
    )
  );
end;
$$;

/**
 * 민감정보 저장·철회 — v2.4 의 2단계 알레르기 동의(수집/공유)를 그대로 따릅니다.
 *   · p_allergy_collect_consent=false → 저장된 알레르기 **삭제** + 모든 알레르기 공개 철회
 *   · p_contact='' → 연락처 삭제 + 모든 연락처 공개 철회
 *   · 재동의해도 이전 공개 범위는 자동 복원하지 않습니다(상대별 재설정).
 */
create or replace function public.tastecard_v3_set_profile_sensitive(
  p_contact text default '',
  p_allergies jsonb default '[]'::jsonb,
  p_allergy_status text default 'unknown',
  p_allergy_collect_consent boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_contact text;
  v_allergies text[];
  v_status text := lower(coalesce(p_allergy_status, 'unknown'));
  v_consent boolean := coalesce(p_allergy_collect_consent, false);
  v_revoked int := 0;
begin
  perform public.tastecard_v3_touch_user(auth.uid());
  if not exists (select 1 from public.profile_cards c where c.user_id = v_uid) then
    raise exception '먼저 내 명함을 만들어 주세요.' using errcode = 'P0001', hint = 'profile_required';
  end if;
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:set_sensitive', 60, interval '1 hour');

  if v_status not in ('listed','none','unknown') then
    raise exception '알레르기 상태 값이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;

  v_contact := public.tastecard_v3_clean_text(p_contact, 80);

  if not v_consent then
    v_allergies := '{}';
    v_status := 'unknown';
  else
    v_allergies := public.tastecard_v3_clean_array(p_allergies, 20, 40, '알레르기');
    if v_status = 'listed' and coalesce(array_length(v_allergies, 1), 0) = 0 then
      raise exception '알레르기 항목을 입력하거나 ''없음''을 선택해 주세요.'
        using errcode = '22023', hint = 'allergy_status_invalid';
    end if;
    if v_status = 'none' then
      v_allergies := '{}';
    end if;
    if v_status = 'unknown' then
      v_allergies := '{}';
    end if;
  end if;

  insert into public.profile_sensitive (
    user_id, contact, allergies, allergy_status, allergy_collect_consent, allergy_collect_consented_at, updated_at
  ) values (
    v_uid, v_contact, v_allergies, v_status, v_consent,
    case when v_consent then now() else null end, now()
  )
  on conflict (user_id) do update set
    contact = excluded.contact,
    allergies = excluded.allergies,
    allergy_status = excluded.allergy_status,
    allergy_collect_consent = excluded.allergy_collect_consent,
    allergy_collect_consented_at = case
      when excluded.allergy_collect_consent then coalesce(public.profile_sensitive.allergy_collect_consented_at, now())
      else null end,
    updated_at = now();

  -- 철회는 즉시 접근 회수로 이어집니다(행은 남기고 권한만 끕니다).
  if v_contact = '' then
    update public.follow_permissions p set contact_shared = false, updated_at = now()
     where p.followee_id = v_uid and p.contact_shared;
    get diagnostics v_revoked = row_count;
  end if;
  if not v_consent or v_status not in ('listed','none') then
    update public.follow_permissions p set allergy_shared = false, updated_at = now()
     where p.followee_id = v_uid and p.allergy_shared;
    -- 요청 단계 임시 공개(내가 요청자일 때)도 함께 회수합니다.
    update public.follow_requests r set disclosure_allergy = false
     where r.requester_id = v_uid and r.status = 'pending' and r.disclosure_allergy;
  end if;
  if v_contact = '' then
    update public.follow_requests r set disclosure_contact = false
     where r.requester_id = v_uid and r.status = 'pending' and r.disclosure_contact;
  end if;

  perform public.tastecard_v3_log_event(
    case when v_consent then 'sensitive_saved' else 'sensitive_withdrawn' end,
    v_uid, v_uid,
    jsonb_build_object('contact', v_contact <> '', 'allergyStatus', v_status, 'contactGrantsRevoked', v_revoked)
  );

  return jsonb_build_object(
    'ok', true,
    'contact', v_contact,
    'allergies', to_jsonb(v_allergies),
    'allergyStatus', v_status,
    'allergyCollectConsent', v_consent
  );
end;
$$;

/** 내 명함 삭제 — v3 데이터(프로필·민감·관계·메모·그룹·차단)를 지웁니다. 되돌릴 수 없음. */
create or replace function public.tastecard_v3_delete_my_profile(p_confirm boolean default false)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
begin
  perform public.tastecard_v3_touch_user(auth.uid());
  if p_confirm is not true then
    raise exception '삭제하려면 확인이 필요합니다.' using errcode = '22023', hint = 'confirm_required';
  end if;
  perform public.tastecard_v3_log_event('account_data_deleted', v_uid, v_uid, '{}'::jsonb);

  delete from public.contact_group_members where owner_id = v_uid;
  delete from public.contact_groups where owner_id = v_uid;
  delete from public.personal_notes where owner_id = v_uid or followee_id = v_uid;
  delete from public.blocks where blocker_id = v_uid or blocked_id = v_uid;
  delete from public.follow_requests where requester_id = v_uid or target_id = v_uid; -- intros CASCADE
  delete from public.follows where follower_id = v_uid or followee_id = v_uid;       -- permissions CASCADE
  delete from public.account_recovery_codes where user_id = v_uid;
  delete from public.recovery_tickets where user_id = v_uid;
  delete from public.profile_sensitive where user_id = v_uid;
  delete from public.profile_cards where user_id = v_uid;

  return jsonb_build_object('ok', true, 'deleted', true);
end;
$$;

-- ============================================================
-- 6. RPC — 상대 프로필(두 가지 뷰) · 검색
-- ============================================================
/**
 * 상대 프로필. 짚희 계약의 두 뷰를 한 엔드포인트로 돌려줍니다.
 *   view='following'      : 취향 카드 + (권한이 있을 때만) contact/allergy + myNote/myGroups
 *   view='request_stage'  : 이름·핸들·요청 소개·출처 모임까지 (취향·민감 키 없음)
 *   view='minimal'        : userId·handle·displayName·relationship 만
 *   차단 관계이면 not_found 로 닫힙니다(존재 자체를 알리지 않음).
 */
create or replace function public.tastecard_v3_get_shared_profile(p_user uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_profile public.profile_cards;
  v_sens public.profile_sensitive;
  v_perm public.follow_permissions;
  v_rel text;
  v_req public.follow_requests;
  v_intro public.follow_request_intros;
  v_gathering jsonb := null;
  v_contact jsonb;
  v_allergy jsonb;
  v_note text := null;
  v_groups jsonb := '[]'::jsonb;
begin
  if p_user is null then
    raise exception '대상을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  if public.tastecard_v3_blocked(v_uid, p_user) then
    -- 짚희 계약(Stage 1·2)의 'blocked' 코드와 맞춥니다. UI 는 이 코드에서 화면을 닫습니다.
    raise exception '열람할 수 없는 상대입니다.' using errcode = '42501', hint = 'blocked';
  end if;

  select * into v_profile from public.profile_cards c where c.user_id = p_user;
  if v_profile.user_id is null then
    raise exception '대상을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;

  v_rel := public.tastecard_v3_relationship(v_uid, p_user);

  if v_rel in ('following','mutual','self') then
    select * into v_sens from public.profile_sensitive s where s.user_id = p_user;
    select * into v_perm from public.follow_permissions p
      where p.follower_id = v_uid and p.followee_id = p_user;
    if v_rel = 'self' then
      -- 내 프로필을 볼 때는 내 정보이므로 항상 보입니다.
      v_perm.contact_shared := true;
      v_perm.allergy_shared := true;
    end if;

    -- 연락처: 권한이 있을 때만 값, 없으면 키 자체를 만들지 않습니다.
    if v_perm.contact_shared and coalesce(v_sens.contact, '') <> '' then
      v_contact := jsonb_build_object('state', 'shared', 'value', v_sens.contact);
    else
      v_contact := jsonb_build_object('state', 'not_shared');
    end if;

    -- 알레르기 3상태: 미공개를 '없음'으로 승격하지 않습니다.
    if v_perm.allergy_shared
       and coalesce(v_sens.allergy_collect_consent, false)
       and v_sens.allergy_status = 'listed' then
      v_allergy := jsonb_build_object('state', 'disclosed', 'items', to_jsonb(v_sens.allergies));
    elsif v_perm.allergy_shared
       and coalesce(v_sens.allergy_collect_consent, false)
       and v_sens.allergy_status = 'none' then
      v_allergy := jsonb_build_object('state', 'explicit_none', 'items', '[]'::jsonb);
    else
      v_allergy := jsonb_build_object('state', 'not_disclosed');
    end if;

    select n.note into v_note from public.personal_notes n
      where n.owner_id = v_uid and n.followee_id = p_user;

    select coalesce(jsonb_agg(jsonb_build_object('id', g.id, 'name', g.name) order by g.sort, g.created_at), '[]'::jsonb)
      into v_groups
      from public.contact_groups g
      join public.contact_group_members m on m.group_id = g.id
     where g.owner_id = v_uid and m.followee_id = p_user;

    return jsonb_build_object(
      'view', 'following',
      'userId', v_profile.user_id,
      'handle', v_profile.handle,
      'displayName', jsonb_build_object('ko', v_profile.name_ko, 'en', v_profile.name_en),
      'relationship', v_rel,
      'updatedAt', v_profile.updated_at,
      'card', jsonb_build_object(
        'nameKo', v_profile.name_ko, 'nameEn', v_profile.name_en,
        'likes', to_jsonb(v_profile.likes), 'avoids', to_jsonb(v_profile.avoids),
        'notes', to_jsonb(v_profile.notes), 'into', to_jsonb(v_profile."into"),
        'regions', to_jsonb(v_profile.regions), 'drinkPrefs', to_jsonb(v_profile.drink_preferences),
        'noAlcohol', v_profile.no_alcohol, 'role', v_profile.role, 'theme', v_profile.theme
      ),
      'contact', v_contact,
      'allergy', v_allergy,
      'myNote', v_note,
      'myGroups', v_groups
    );
  end if;

  if v_rel in ('pending_out','pending_in') then
    select * into v_req from public.follow_requests r
      where r.status = 'pending'
        and ((r.requester_id = v_uid and r.target_id = p_user)
          or (r.requester_id = p_user and r.target_id = v_uid))
      order by r.created_at desc limit 1;
    if v_req.id is not null then
      select * into v_intro from public.follow_request_intros i where i.request_id = v_req.id;
      if v_req.source_gathering_id is not null then
        select jsonb_build_object('id', g.id, 'title', g.title)
          into v_gathering from public.gatherings g where g.id = v_req.source_gathering_id;
      end if;
    end if;

    return jsonb_build_object(
      'view', 'request_stage',
      'userId', v_profile.user_id,
      'handle', v_profile.handle,
      'displayName', jsonb_build_object('ko', v_profile.name_ko, 'en', v_profile.name_en),
      'relationship', v_rel,
      'intro', case when v_intro.request_id is null then null else jsonb_build_object(
        'company', v_intro.company, 'title', v_intro.title, 'school', v_intro.school,
        'metContext', v_intro.met_context, 'intro', v_intro.intro, 'greeting', v_intro.greeting
      ) end,
      'sourceGathering', v_gathering
    );
  end if;

  return jsonb_build_object(
    'view', 'minimal',
    'userId', v_profile.user_id,
    'handle', v_profile.handle,
    'displayName', jsonb_build_object('ko', v_profile.name_ko, 'en', v_profile.name_en),
    'relationship', v_rel
  );
end;
$$;

/**
 * 이름·핸들 검색 — 최소 식별정보만.
 *   p_mode 'handle'(기본): 핸들 일치/앞부분 일치. 핸들은 공유 목적의 식별자라 기본 허용.
 *   p_mode 'name'        : 이름 부분 일치. `searchable = true` 인 프로필만(기본 닫힘).
 *   p_mode 'both'        : 둘 다(이름은 여전히 searchable 필요).
 *   반환: userId·handle·displayName·matchKind·relationship 뿐.
 *         취향·연락처·알레르기·이메일은 **키 자체를 만들지 않습니다**.
 *   차단 양방향 제외 · 자기 자신 제외 · 페이지 20건 · offset 최대 200 · 사용자당 30회/시간.
 */
create or replace function public.tastecard_v3_search_profiles(
  p_query text,
  p_mode text default 'handle',
  p_cursor int default 0,
  p_limit int default 20
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_q text := public.tastecard_v3_clean_text(p_query, 30);
  v_norm text;
  v_mode text := lower(coalesce(p_mode, 'handle'));
  v_cursor int := greatest(coalesce(p_cursor, 0), 0);
  v_limit int := least(greatest(coalesce(p_limit, 20), 1), 20);
  v_items jsonb;
  v_total int;
begin
  if v_mode not in ('handle','name','both') then
    raise exception '검색 방식이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if char_length(v_q) < 2 then
    raise exception '두 글자 이상 입력해 주세요.' using errcode = '22023', hint = 'query_too_short';
  end if;
  if v_cursor > 200 then
    raise exception '검색 결과가 너무 많습니다. 검색어를 좁혀 주세요.' using errcode = '22023', hint = 'cursor_too_far';
  end if;

  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:search', 30, interval '1 hour');

  v_norm := public.tastecard_v3_norm(v_q);

  -- LIKE 특수문자 이슈를 피하려고 문자열 함수로 비교합니다(이스케이프 불필요).
  with base as (
    select c.user_id, c.handle, c.name_ko, c.name_en, c.searchable,
           case
             when c.handle = lower(v_q) then 'handle'
             when left(c.handle, char_length(lower(v_q))) = lower(v_q) then 'handle'
             when v_mode in ('name','both') and c.searchable
                  and (position(v_norm in public.tastecard_v3_norm(c.name_ko)) > 0
                    or position(v_norm in public.tastecard_v3_norm(c.name_en)) > 0) then 'name'
             else null
           end as match_kind
      from public.profile_cards c
     where c.user_id <> v_uid
       and c.handle is not null
       and not public.tastecard_v3_blocked(v_uid, c.user_id)
  ),
  matched as (
    select * from base where match_kind is not null
  )
  select coalesce(jsonb_agg(row_json order by ord), '[]'::jsonb), coalesce(max(total_count), 0)
    into v_items, v_total
    from (
      select jsonb_build_object(
               'userId', m.user_id,
               'handle', m.handle,
               'displayName', jsonb_build_object('ko', m.name_ko, 'en', m.name_en),
               'matchKind', m.match_kind,
               'relationship', public.tastecard_v3_relationship(v_uid, m.user_id)
             ) as row_json,
             count(*) over () as total_count,
             row_number() over (order by (m.match_kind <> 'handle'), m.handle) as ord
        from matched m
       order by (m.match_kind <> 'handle'), m.handle
       offset v_cursor limit v_limit
    ) s;

  return jsonb_build_object(
    'items', v_items,
    'nextCursor', case when v_cursor + v_limit < v_total then v_cursor + v_limit else null end,
    'total', v_total,
    'truncated', v_total > v_cursor + v_limit,
    'mode', v_mode,
    'minQueryLength', 2
  );
end;
$$;

/**
 * v2.4 모임 카드(내 사본) 읽기 — "모임 사본 → 내 명함" 갱신을 **사용자가 고를 때만**.
 * 읽기 전용이며 v2.4 테이블을 변경하지 않습니다(개인 원본/모임 사본 분리 유지).
 */
create or replace function public.tastecard_v3_get_my_gathering_card(p_gathering uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_card public.cards;
begin
  if not exists (select 1 from public.gathering_members m
                  where m.gathering_id = p_gathering and m.user_id = v_uid) then
    raise exception '모임방에 참여한 사람만 볼 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;
  select * into v_card from public.cards c
    where c.gathering_id = p_gathering and c.owner_id = v_uid;
  if v_card.id is null then
    return jsonb_build_object('ok', true, 'exists', false);
  end if;
  return jsonb_build_object(
    'ok', true, 'exists', true,
    'gatheringId', p_gathering,
    'card', jsonb_build_object(
      'nameKo', v_card.name_ko, 'nameEn', v_card.name_en,
      'likes', to_jsonb(v_card.likes), 'avoids', to_jsonb(v_card.avoids),
      'notes', to_jsonb(v_card.notes), 'into', to_jsonb(v_card."into"),
      'regions', to_jsonb(v_card.regions), 'drinkPrefs', to_jsonb(v_card.drink_preferences),
      'noAlcohol', v_card.no_alcohol, 'role', v_card.role, 'theme', v_card.theme
    )
  );
end;
$$;

-- ============================================================
-- 6b. RPC — 팔로우 요청 · 관계 · 상대별 공개 권한 · 차단
--     (짚희 Stage 2 계약: 요청 단계 임시 공개 ≠ 승인 후 지속 권한)
-- ============================================================
/** 상대에게 보여줄 민감정보 조각 — 권한/동의/상태를 모두 통과할 때만 값이 나갑니다. */
create or replace function public.tastecard_v3_project(
  p_user uuid,
  p_contact_allowed boolean,
  p_allergy_allowed boolean
)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_sens public.profile_sensitive;
  v_contact jsonb := jsonb_build_object('state', 'not_shared');
  v_allergy jsonb := jsonb_build_object('state', 'not_disclosed');
begin
  select * into v_sens from public.profile_sensitive s where s.user_id = p_user;

  if coalesce(p_contact_allowed, false) and coalesce(v_sens.contact, '') <> '' then
    v_contact := jsonb_build_object('state', 'shared', 'value', v_sens.contact);
  end if;

  if coalesce(p_allergy_allowed, false) and coalesce(v_sens.allergy_collect_consent, false) then
    if v_sens.allergy_status = 'listed' and coalesce(array_length(v_sens.allergies, 1), 0) > 0 then
      v_allergy := jsonb_build_object('state', 'disclosed', 'items', to_jsonb(v_sens.allergies));
    elsif v_sens.allergy_status = 'none' then
      v_allergy := jsonb_build_object('state', 'explicit_none', 'items', '[]'::jsonb);
    end if;
  end if;

  return jsonb_build_object('contact', v_contact, 'allergy', v_allergy);
end;
$$;

/** 요청 DTO — pending 일 때만 상대 명함·소개·임시 공개가 실립니다(종결 즉시 사라짐). */
create or replace function public.tastecard_v3_request_json(p_request uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_req public.follow_requests;
  v_intro public.follow_request_intros;
  v_gathering jsonb := null;
  v_requester jsonb;
  v_target jsonb;
  v_proj jsonb;
begin
  select * into v_req from public.follow_requests r where r.id = p_request;
  if v_req.id is null then
    return null;
  end if;

  v_requester := jsonb_build_object(
    'userId', v_req.requester_id,
    'handle', (select c.handle from public.profile_cards c where c.user_id = v_req.requester_id),
    'displayName', jsonb_build_object(
      'ko', (select c.name_ko from public.profile_cards c where c.user_id = v_req.requester_id),
      'en', (select c.name_en from public.profile_cards c where c.user_id = v_req.requester_id))
  );
  v_target := jsonb_build_object(
    'userId', v_req.target_id,
    'handle', (select c.handle from public.profile_cards c where c.user_id = v_req.target_id),
    'displayName', jsonb_build_object(
      'ko', (select c.name_ko from public.profile_cards c where c.user_id = v_req.target_id),
      'en', (select c.name_en from public.profile_cards c where c.user_id = v_req.target_id))
  );

  if v_req.status = 'pending' then
    -- 요청자 기본 명함 + 요청자가 고른 임시 공개(요청 단계에서만 유효)
    v_requester := v_requester || (public.tastecard_v3_card_json(v_req.requester_id, true)
                                   - 'userId' - 'handle' - 'displayName');
    v_proj := public.tastecard_v3_project(v_req.requester_id,
                                         v_req.disclosure_contact,
                                         v_req.disclosure_allergy);
    v_requester := v_requester || v_proj;

    select * into v_intro from public.follow_request_intros i where i.request_id = v_req.id;
    if v_req.source_gathering_id is not null then
      select jsonb_build_object('id', g.id, 'title', g.title)
        into v_gathering from public.gatherings g where g.id = v_req.source_gathering_id;
    end if;
  end if;

  return jsonb_build_object(
    'id', v_req.id,
    'status', v_req.status,
    'requester', v_requester,
    'target', v_target,
    'intro', case when v_req.status = 'pending' and v_intro.request_id is not null
                  then jsonb_build_object(
                    'company', v_intro.company, 'title', v_intro.title, 'school', v_intro.school,
                    'metContext', v_intro.met_context, 'intro', v_intro.intro, 'greeting', v_intro.greeting)
                  else null end,
    'sourceGathering', case when v_req.status = 'pending' then v_gathering else null end,
    'createdAt', v_req.created_at,
    'expiresAt', v_req.expires_at,
    'respondedAt', v_req.responded_at
  );
end;
$$;

/** 요청 종결 정리 — 임시 공개 회수 + 소개 삭제(보존 정책 확정 전 닫힌 기본값). */
create or replace function public.tastecard_v3_close_request(p_request uuid, p_status text)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  update public.follow_requests r
     set status = p_status,
         responded_at = now(),
         disclosure_contact = false,
         disclosure_allergy = false
   where r.id = p_request;
  delete from public.follow_request_intros i where i.request_id = p_request;
end;
$$;

/**
 * 팔로우 요청 보내기(단방향).
 * · 요청 단계 임시 공개는 **받은 요청 화면에서만** 쓰이고, 승인 뒤 권한으로 승계되지 않습니다.
 * · 모임을 출처로 달면 **두 사람 모두 그 모임의 활성 멤버**인지 서버가 확인합니다.
 */
create or replace function public.tastecard_v3_send_follow_request(
  p_target uuid,
  p_intro jsonb default '{}'::jsonb,
  p_source_gathering uuid default null,
  p_disclosure_contact boolean default false,
  p_disclosure_allergy boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_sens public.profile_sensitive;
  v_req public.follow_requests;
  v_id uuid;
  v_intro jsonb;
begin
  perform public.tastecard_v3_touch_user(v_uid);

  if p_target is null or p_target = v_uid then
    raise exception '자기 자신에게는 요청할 수 없습니다.' using errcode = '22023', hint = 'self_follow';
  end if;
  if not exists (select 1 from public.profile_cards c where c.user_id = p_target) then
    raise exception '대상을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  if public.tastecard_v3_blocked(v_uid, p_target) then
    raise exception '요청할 수 없는 상대입니다.' using errcode = '42501', hint = 'blocked';
  end if;
  if exists (select 1 from public.follows f where f.follower_id = v_uid and f.followee_id = p_target) then
    raise exception '이미 팔로우 중입니다.' using errcode = 'P0001', hint = 'already_following';
  end if;
  if exists (select 1 from public.follow_requests r
              where r.requester_id = v_uid and r.target_id = p_target and r.status = 'pending') then
    raise exception '이미 요청을 보냈습니다.' using errcode = 'P0001', hint = 'request_exists';
  end if;

  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:send_request', 20, interval '1 day');

  -- 모임 출처: 요청자·대상자 모두 활성 멤버여야 합니다(위조 방지).
  if p_source_gathering is not null then
    if not exists (
      select 1 from public.gathering_members m
        join public.gatherings g on g.id = m.gathering_id
       where m.gathering_id = p_source_gathering
         and m.user_id = v_uid
         and g.status = 'active'
    ) or not exists (
      select 1 from public.gathering_members m where m.gathering_id = p_source_gathering and m.user_id = p_target
    ) then
      raise exception '모임 정보를 확인할 수 없습니다.' using errcode = '42501', hint = 'invalid_source_gathering';
    end if;
  end if;

  -- 소개문 — 300자 제한, 개인정보 없는 메타데이터만.
  if p_intro is not null and jsonb_typeof(p_intro) <> 'object' then
    raise exception '소개 형식이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  v_intro := jsonb_build_object(
    'company', public.tastecard_v3_clean_text(p_intro ->> 'company', 300),
    'title', public.tastecard_v3_clean_text(p_intro ->> 'title', 300),
    'school', public.tastecard_v3_clean_text(p_intro ->> 'school', 300),
    'metContext', public.tastecard_v3_clean_text(coalesce(p_intro ->> 'metContext', p_intro ->> 'met_context'), 300),
    'intro', public.tastecard_v3_clean_text(p_intro ->> 'intro', 300),
    'greeting', public.tastecard_v3_clean_text(p_intro ->> 'greeting', 300)
  );

  -- 임시 공개는 내가 실제로 가진 값에만 켤 수 있습니다(없는 값 공개 요청은 거부).
  select * into v_sens from public.profile_sensitive s where s.user_id = v_uid;
  if coalesce(p_disclosure_contact, false) and coalesce(v_sens.contact, '') = '' then
    raise exception '공개할 연락처가 없습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if coalesce(p_disclosure_allergy, false) then
    if not coalesce(v_sens.allergy_collect_consent, false)
       or v_sens.allergy_status not in ('listed','none') then
      raise exception '공개할 알레르기 정보가 없거나 수집 동의가 없습니다.'
        using errcode = '22023', hint = 'allergy_consent_invalid';
    end if;
  end if;

  insert into public.follow_requests (
    requester_id, target_id, status, source_gathering_id, disclosure_contact, disclosure_allergy
  ) values (
    v_uid, p_target, 'pending', p_source_gathering,
    coalesce(p_disclosure_contact, false), coalesce(p_disclosure_allergy, false)
  ) returning id into v_id;

  if v_intro <> '{}'::jsonb
     and (coalesce(v_intro ->> 'company', '') <> '' or coalesce(v_intro ->> 'title', '') <> ''
       or coalesce(v_intro ->> 'school', '') <> '' or coalesce(v_intro ->> 'metContext', '') <> ''
       or coalesce(v_intro ->> 'intro', '') <> '' or coalesce(v_intro ->> 'greeting', '') <> '') then
    insert into public.follow_request_intros (request_id, company, title, school, met_context, intro, greeting)
    values (v_id, v_intro ->> 'company', v_intro ->> 'title', v_intro ->> 'school',
            v_intro ->> 'metContext', v_intro ->> 'intro', v_intro ->> 'greeting');
  end if;

  perform public.tastecard_v3_log_event('request_sent', v_uid, p_target,
                                        jsonb_build_object('sourceGathering', p_source_gathering is not null));
  return public.tastecard_v3_request_json(v_id) || jsonb_build_object('direction', 'out');
end;
$$;

/** 요청 단계 임시 공개 범위 변경(요청자만, pending 일 때만). */
create or replace function public.tastecard_v3_set_request_disclosure(
  p_request uuid,
  p_contact boolean default false,
  p_allergy boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_req public.follow_requests;
  v_sens public.profile_sensitive;
begin
  select * into v_req from public.follow_requests r where r.id = p_request for update;
  if v_req.id is null or v_req.requester_id <> v_uid then
    raise exception '요청을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if v_req.status <> 'pending' then
    raise exception '이미 종료된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
  end if;

  select * into v_sens from public.profile_sensitive s where s.user_id = v_uid;
  if coalesce(p_contact, false) and coalesce(v_sens.contact, '') = '' then
    raise exception '공개할 연락처가 없습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if coalesce(p_allergy, false) and (not coalesce(v_sens.allergy_collect_consent, false)
                                     or v_sens.allergy_status not in ('listed','none')) then
    raise exception '공개할 알레르기 정보가 없거나 수집 동의가 없습니다.'
      using errcode = '22023', hint = 'allergy_consent_invalid';
  end if;

  update public.follow_requests
     set disclosure_contact = coalesce(p_contact, false),
         disclosure_allergy = coalesce(p_allergy, false)
   where id = p_request;

  return public.tastecard_v3_request_json(p_request) || jsonb_build_object('direction', 'out');
end;
$$;

/**
 * 승인 — 원자 처리: follows 생성 + 상대별 공개 권한(내가 주는 범위) + 상태 accepted + 감사.
 * · 요청자의 임시 공개는 **승계되지 않습니다**(내가 고른 범위만 적용, 기본 둘 다 false).
 * · 거절과 마찬가지로 승인 직후 요청 소개·임시 공개는 사라집니다.
 */
create or replace function public.tastecard_v3_approve_follow_request(
  p_request uuid,
  p_contact boolean default false,
  p_allergy boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_req public.follow_requests;
  v_sens public.profile_sensitive;
begin
  perform public.tastecard_v3_touch_user(v_uid);

  select * into v_req from public.follow_requests r where r.id = p_request for update;
  if v_req.id is null or v_req.target_id <> v_uid then
    raise exception '요청을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if v_req.status <> 'pending' then
    raise exception '이미 처리된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if public.tastecard_v3_blocked(v_uid, v_req.requester_id) then
    raise exception '처리할 수 없는 요청입니다.' using errcode = '42501', hint = 'blocked';
  end if;

  -- 권한 값 검증(없는 값을 공개하도록 승인할 수 없음) — 실패는 닫힘.
  select * into v_sens from public.profile_sensitive s where s.user_id = v_uid;
  if coalesce(p_contact, false) and coalesce(v_sens.contact, '') = '' then
    raise exception '공개할 연락처가 없습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if coalesce(p_allergy, false) and (not coalesce(v_sens.allergy_collect_consent, false)
                                     or v_sens.allergy_status not in ('listed','none')) then
    raise exception '공개할 알레르기 정보가 없거나 수집 동의가 없습니다.'
      using errcode = '22023', hint = 'allergy_consent_invalid';
  end if;

  insert into public.follows (follower_id, followee_id, source_gathering_id)
  values (v_req.requester_id, v_uid, v_req.source_gathering_id)
  on conflict (follower_id, followee_id) do nothing;

  insert into public.follow_permissions (follower_id, followee_id, contact_shared, allergy_shared, updated_at)
  values (v_req.requester_id, v_uid, coalesce(p_contact, false), coalesce(p_allergy, false), now())
  on conflict (follower_id, followee_id) do update
    set contact_shared = excluded.contact_shared,
        allergy_shared = excluded.allergy_shared,
        updated_at = now();

  perform public.tastecard_v3_close_request(p_request, 'accepted');
  perform public.tastecard_v3_log_event('request_accepted', v_uid, v_req.requester_id, '{}'::jsonb);

  return public.tastecard_v3_request_json(p_request) || jsonb_build_object('direction', 'in');
end;
$$;

create or replace function public.tastecard_v3_reject_follow_request(p_request uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_req public.follow_requests;
begin
  select * into v_req from public.follow_requests r where r.id = p_request for update;
  if v_req.id is null or v_req.target_id <> v_uid then
    raise exception '요청을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if v_req.status <> 'pending' then
    raise exception '이미 처리된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  perform public.tastecard_v3_close_request(p_request, 'rejected');
  perform public.tastecard_v3_log_event('request_rejected', v_uid, v_req.requester_id, '{}'::jsonb);
  return public.tastecard_v3_request_json(p_request) || jsonb_build_object('direction', 'in');
end;
$$;

create or replace function public.tastecard_v3_cancel_follow_request(p_request uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_req public.follow_requests;
begin
  select * into v_req from public.follow_requests r where r.id = p_request for update;
  if v_req.id is null or v_req.requester_id <> v_uid then
    raise exception '요청을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if v_req.status <> 'pending' then
    raise exception '이미 처리된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  perform public.tastecard_v3_close_request(p_request, 'cancelled');
  perform public.tastecard_v3_log_event('request_cancelled', v_uid, v_req.target_id, '{}'::jsonb);
  return public.tastecard_v3_request_json(p_request) || jsonb_build_object('direction', 'out');
end;
$$;

/**
 * 받은/보낸 요청 목록. 차단 관계는 양방향 제외.
 * pending 이 아닌 요청은 상대 명함·소개가 실리지 않습니다(임시 접근 즉시 회수).
 */
create or replace function public.tastecard_v3_list_follow_requests(
  p_direction text default 'in',
  p_cursor int default 0,
  p_limit int default 20
)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_dir text := lower(coalesce(p_direction, 'in'));
  v_cursor int := greatest(coalesce(p_cursor, 0), 0);
  v_limit int := least(greatest(coalesce(p_limit, 20), 1), 20);
  v_items jsonb := '[]'::jsonb;
  v_total int := 0;
  v_id uuid;
  v_doc jsonb;
begin
  if v_dir not in ('in','out') then
    raise exception '방향이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if v_cursor > 200 then
    raise exception '목록이 너무 깁니다. 조건을 좁혀 주세요.' using errcode = '22023', hint = 'cursor_too_far';
  end if;

  select count(*) into v_total
    from public.follow_requests r
   where (case when v_dir = 'in' then r.target_id = v_uid else r.requester_id = v_uid end)
     and not public.tastecard_v3_blocked(r.requester_id, r.target_id);

  for v_id in
    select r.id
      from public.follow_requests r
     where (case when v_dir = 'in' then r.target_id = v_uid else r.requester_id = v_uid end)
       and not public.tastecard_v3_blocked(r.requester_id, r.target_id)
     order by r.created_at desc, r.id desc
     offset v_cursor limit v_limit
  loop
    v_doc := public.tastecard_v3_request_json(v_id);
    if v_doc is not null then
      v_items := v_items || jsonb_build_array(v_doc || jsonb_build_object('direction', v_dir));
    end if;
  end loop;

  return jsonb_build_object(
    'items', v_items,
    'nextCursor', case when v_cursor + v_limit < v_total then v_cursor + v_limit else null end,
    'total', v_total,
    'direction', v_dir
  );
end;
$$;

/** 팔로우 취소(내가 상대를) — 즉시 접근 회수(follow_permissions CASCADE). */
create or replace function public.tastecard_v3_unfollow(p_target uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_n int := 0;
begin
  delete from public.follows f where f.follower_id = v_uid and f.followee_id = p_target;
  get diagnostics v_n = row_count;
  perform public.tastecard_v3_log_event('unfollowed', v_uid, p_target, jsonb_build_object('removed', v_n));
  return jsonb_build_object('ok', true, 'removed', v_n > 0);
end;
$$;

/** 팔로워 제거(내 명함 접근 회수) — 그 사람이 나를 팔로우하는 관계만 끊습니다. */
create or replace function public.tastecard_v3_remove_follower(p_follower uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_n int := 0;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  delete from public.follows f where f.follower_id = p_follower and f.followee_id = v_uid;
  get diagnostics v_n = row_count;
  perform public.tastecard_v3_log_event('follower_removed', v_uid, p_follower, jsonb_build_object('removed', v_n));
  return jsonb_build_object('ok', true, 'removed', v_n > 0);
end;
$$;

/**
 * 내 명함을 누구에게 어디까지 보여 줄지(내가 followee 일 때). 기본 둘 다 false.
 * 값이 없는 항목을 켜려 하면 닫힘 처리(예외).
 */
create or replace function public.tastecard_v3_set_follow_permission(
  p_follower uuid,
  p_contact boolean default false,
  p_allergy boolean default false
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_sens public.profile_sensitive;
begin
  if not exists (select 1 from public.follows f where f.follower_id = p_follower and f.followee_id = v_uid) then
    raise exception '팔로우 관계가 없습니다.' using errcode = '42501', hint = 'not_followed';
  end if;
  if public.tastecard_v3_blocked(v_uid, p_follower) then
    raise exception '처리할 수 없는 상대입니다.' using errcode = '42501', hint = 'blocked';
  end if;

  select * into v_sens from public.profile_sensitive s where s.user_id = v_uid;
  if coalesce(p_contact, false) and coalesce(v_sens.contact, '') = '' then
    raise exception '공개할 연락처가 없습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if coalesce(p_allergy, false) and (not coalesce(v_sens.allergy_collect_consent, false)
                                     or v_sens.allergy_status not in ('listed','none')) then
    raise exception '공개할 알레르기 정보가 없거나 수집 동의가 없습니다.'
      using errcode = '22023', hint = 'allergy_consent_invalid';
  end if;

  insert into public.follow_permissions (follower_id, followee_id, contact_shared, allergy_shared, updated_at)
  values (p_follower, v_uid, coalesce(p_contact, false), coalesce(p_allergy, false), now())
  on conflict (follower_id, followee_id) do update
    set contact_shared = excluded.contact_shared,
        allergy_shared = excluded.allergy_shared,
        updated_at = now();

  perform public.tastecard_v3_log_event('permission_set', v_uid, p_follower,
                                        jsonb_build_object('contact', coalesce(p_contact, false),
                                                           'allergy', coalesce(p_allergy, false)));
  return jsonb_build_object('ok', true, 'userId', p_follower,
                            'contact', coalesce(p_contact, false),
                            'allergy', coalesce(p_allergy, false));
end;
$$;

/**
 * 명함첩(Following) — 내가 팔로우하는 사람의 **최신 명함** + 내 메모·그룹 + 권한 요약.
 * · 검색은 공개 명함 필드와 **내 메모·내 그룹 이름**까지만 봅니다(남의 메모·그룹은 절대 아님).
 * · 그룹 필터는 여러 개를 주면 AND(모두 포함)입니다 — 짚희 계약의 제안값.
 */
create or replace function public.tastecard_v3_list_following(
  p_query text default null,
  p_group_ids uuid[] default null,
  p_sort text default 'name',
  p_cursor int default 0,
  p_limit int default 20
)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_q text := public.tastecard_v3_norm(coalesce(p_query, ''));
  v_sort text := lower(coalesce(p_sort, 'name'));
  v_cursor int := greatest(coalesce(p_cursor, 0), 0);
  v_limit int := least(greatest(coalesce(p_limit, 20), 1), 50);
  v_groups uuid[] := coalesce(p_group_ids, '{}'::uuid[]);
  v_items jsonb;
  v_total int := 0;
begin
  if v_sort not in ('name','recent','added') then
    raise exception '정렬 방식이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if v_cursor > 500 then
    raise exception '목록이 너무 깁니다. 조건을 좁혀 주세요.' using errcode = '22023', hint = 'cursor_too_far';
  end if;

  select count(*) into v_total
    from public.follows f
    left join public.profile_cards c on c.user_id = f.followee_id
    left join public.personal_notes n on n.owner_id = v_uid and n.followee_id = f.followee_id
   where f.follower_id = v_uid
     and not public.tastecard_v3_blocked(v_uid, f.followee_id)
     and (cardinality(v_groups) = 0 or (
           select count(distinct m.group_id) from public.contact_group_members m
            where m.owner_id = v_uid and m.followee_id = f.followee_id
              and m.group_id = any (v_groups)
         ) = cardinality(v_groups))
     and (v_q = ''
          or position(v_q in public.tastecard_v3_norm(c.name_ko)) > 0
          or position(v_q in public.tastecard_v3_norm(c.name_en)) > 0
          or position(v_q in public.tastecard_v3_norm(c.handle)) > 0
          or position(v_q in public.tastecard_v3_norm(n.note)) > 0
          or exists (select 1 from public.contact_group_members m2
                       join public.contact_groups g2 on g2.id = m2.group_id
                      where m2.owner_id = v_uid and m2.followee_id = f.followee_id
                        and position(v_q in public.tastecard_v3_norm(g2.name)) > 0));

  select coalesce(jsonb_agg(item order by ord), '[]'::jsonb)
    into v_items
    from (
      select jsonb_build_object(
               'userId', f.followee_id,
               'handle', c.handle,
               'displayName', jsonb_build_object('ko', c.name_ko, 'en', c.name_en),
               'since', f.created_at,
               'updatedAt', c.updated_at,
               'card', jsonb_build_object(
                 'nameKo', c.name_ko, 'nameEn', c.name_en,
                 'likes', to_jsonb((c.likes)[1:3]),
                 'avoids', to_jsonb((c.avoids)[1:2]),
                 'noAlcohol', c.no_alcohol, 'theme', c.theme),
               'permissions', jsonb_build_object(
                 'contact', coalesce(p.contact_shared, false),
                 'allergy', coalesce(p.allergy_shared, false)),
               'note', n.note,
               'groups', coalesce((
                 select jsonb_agg(jsonb_build_object('id', g.id, 'name', g.name) order by g.sort, g.created_at)
                   from public.contact_groups g
                   join public.contact_group_members m3 on m3.group_id = g.id
                  where g.owner_id = v_uid and m3.followee_id = f.followee_id), '[]'::jsonb)
             ) as item,
             row_number() over (
               order by case v_sort
                          when 'recent' then c.updated_at
                          when 'added' then f.created_at
                          else null end desc nulls last,
                        c.name_ko, c.handle
             ) as ord
        from public.follows f
        left join public.profile_cards c on c.user_id = f.followee_id
        left join public.follow_permissions p
               on p.follower_id = f.follower_id and p.followee_id = f.followee_id
        left join public.personal_notes n
               on n.owner_id = v_uid and n.followee_id = f.followee_id
       where f.follower_id = v_uid
         and not public.tastecard_v3_blocked(v_uid, f.followee_id)
         and (cardinality(v_groups) = 0 or (
               select count(distinct m.group_id) from public.contact_group_members m
                where m.owner_id = v_uid and m.followee_id = f.followee_id
                  and m.group_id = any (v_groups)
             ) = cardinality(v_groups))
         and (v_q = ''
              or position(v_q in public.tastecard_v3_norm(c.name_ko)) > 0
              or position(v_q in public.tastecard_v3_norm(c.name_en)) > 0
              or position(v_q in public.tastecard_v3_norm(c.handle)) > 0
              or position(v_q in public.tastecard_v3_norm(n.note)) > 0
              or exists (select 1 from public.contact_group_members m2
                           join public.contact_groups g2 on g2.id = m2.group_id
                          where m2.owner_id = v_uid and m2.followee_id = f.followee_id
                            and position(v_q in public.tastecard_v3_norm(g2.name)) > 0))
       order by case v_sort
                  when 'recent' then c.updated_at
                  when 'added' then f.created_at
                  else null end desc nulls last,
                c.name_ko, c.handle
       offset v_cursor limit v_limit
    ) s;

  return jsonb_build_object(
    'items', v_items,
    'nextCursor', case when v_cursor + v_limit < v_total then v_cursor + v_limit else null end,
    'total', v_total
  );
end;
$$;

/** 상대 한 명에게 열어 준 범위 조회(권한 관리 화면 초기값). */
create or replace function public.tastecard_v3_get_follow_permission(p_follower uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_row public.follow_permissions;
begin
  select * into v_row from public.follow_permissions p
   where p.follower_id = p_follower and p.followee_id = v_uid;
  if v_row.follower_id is null then
    raise exception '팔로우 관계가 없습니다.' using errcode = '42501', hint = 'not_followed';
  end if;
  return jsonb_build_object(
    'userId', p_follower,
    'contact', v_row.contact_shared,
    'allergy', v_row.allergy_shared,
    'updatedAt', v_row.updated_at
  );
end;
$$;

/** 팔로워 목록 — 내가 그 사람에게 열어 준 범위 포함(권한 관리 화면용). */
create or replace function public.tastecard_v3_list_followers(
  p_cursor int default 0,
  p_limit int default 20
)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_cursor int := greatest(coalesce(p_cursor, 0), 0);
  v_limit int := least(greatest(coalesce(p_limit, 20), 1), 20);
  v_items jsonb;
  v_total int := 0;
  v_doc jsonb;
begin
  select count(*) into v_total
    from public.follows f
   where f.followee_id = v_uid and not public.tastecard_v3_blocked(v_uid, f.follower_id);

  select coalesce(jsonb_agg(item order by ord), '[]'::jsonb)
    into v_items
    from (
      select jsonb_build_object(
               'userId', f.follower_id,
               'handle', c.handle,
               'displayName', jsonb_build_object('ko', c.name_ko, 'en', c.name_en),
               'since', f.created_at,
               'permissions', jsonb_build_object(
                 'contact', coalesce(p.contact_shared, false),
                 'allergy', coalesce(p.allergy_shared, false))
             ) as item,
             row_number() over (order by f.created_at desc, f.follower_id) as ord
        from public.follows f
        left join public.profile_cards c on c.user_id = f.follower_id
        left join public.follow_permissions p
               on p.follower_id = f.follower_id and p.followee_id = f.followee_id
       where f.followee_id = v_uid
         and not public.tastecard_v3_blocked(v_uid, f.follower_id)
       order by f.created_at desc, f.follower_id
       offset v_cursor limit v_limit
    ) s;

  return jsonb_build_object(
    'items', v_items,
    'nextCursor', case when v_cursor + v_limit < v_total then v_cursor + v_limit else null end,
    'total', v_total
  );
end;
$$;

/**
 * 차단 — 모임 카드·멤버십은 그대로 두고, 인맥(양방향 팔로우·권한·대기 요청)만 즉시 끊습니다.
 * 차단 해제 전에는 다시 요청할 수 없습니다(요청 RPC 가 blocked 로 거절).
 */
create or replace function public.tastecard_v3_block_user(p_target uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_req record;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  if p_target is null or p_target = v_uid then
    raise exception '자기 자신은 차단할 수 없습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;

  insert into public.blocks (blocker_id, blocked_id) values (v_uid, p_target)
  on conflict (blocker_id, blocked_id) do nothing;

  delete from public.follows f
   where (f.follower_id = v_uid and f.followee_id = p_target)
      or (f.follower_id = p_target and f.followee_id = v_uid);

  for v_req in
    select r.id from public.follow_requests r
     where r.status = 'pending'
       and ((r.requester_id = v_uid and r.target_id = p_target)
         or (r.requester_id = p_target and r.target_id = v_uid))
  loop
    perform public.tastecard_v3_close_request(v_req.id, 'cancelled');
  end loop;

  perform public.tastecard_v3_log_event('blocked', v_uid, p_target, '{}'::jsonb);
  return jsonb_build_object('ok', true, 'blocked', true);
end;
$$;

create or replace function public.tastecard_v3_unblock_user(p_target uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
begin
  delete from public.blocks b where b.blocker_id = v_uid and b.blocked_id = p_target;
  perform public.tastecard_v3_log_event('unblocked', v_uid, p_target, '{}'::jsonb);
  return jsonb_build_object('ok', true, 'blocked', false);
end;
$$;

-- ============================================================
-- 7. RPC — 계정 복구 코드 (기본 비활성 · 인증 우회 없음)
-- ============================================================
/**
 * 복구 코드 발급/재발급. 정식 계정만. 하루 3회.
 * 반환값(코드 원문)은 이 응답에서 한 번만 나가고 서버에는 salt+해시만 남습니다.
 * 재발급하면 이전 코드는 즉시 무효(같은 PK 교체).
 */
create or replace function public.tastecard_v3_issue_recovery_code()
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_code text;
  v_salt text;
begin
  perform public.tastecard_v3_touch_user(auth.uid());
  if not public.tastecard_v3_recovery_enabled() then
    raise exception '계정 복구 코드는 아직 준비 중입니다.' using errcode = 'P0001', hint = 'recovery_disabled';
  end if;
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:recovery_issue', 3, interval '1 day');

  v_code := public.tastecard_v3_new_code();
  v_salt := public.tastecard_v3_new_token();

  insert into public.account_recovery_codes (user_id, code_hash, salt, rotated_at, used_at, fail_count, last_failed_at)
  values (v_uid, public.tastecard_v3_code_hash(v_code, v_salt), v_salt, now(), null, 0, null)
  on conflict (user_id) do update set
    code_hash = excluded.code_hash,
    salt = excluded.salt,
    rotated_at = now(),
    used_at = null,
    fail_count = 0,
    last_failed_at = null;

  perform public.tastecard_v3_log_event('recovery_code_issued', v_uid, v_uid, '{}'::jsonb);
  return jsonb_build_object('ok', true, 'code', v_code, 'issuedAt', now());
end;
$$;

/**
 * 복구 코드 확인 → 1회용 티켓 발급. 세션은 만들지 않습니다(인증 우회 금지).
 *   · 핸들을 찾지 못해도, 코드가 틀려도 같은 오류(recovery_failed)로 답합니다(계정 열거 방지).
 *   · 핸들당 5회/시간 + 전역 100회/시간. 실패 횟수는 코드에 누적되어 10회면 잠깁니다.
 */
create or replace function public.tastecard_v3_begin_recovery(
  p_handle text,
  p_code text
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_handle text := public.tastecard_v3_normalize_handle(p_handle);
  v_user uuid;
  v_rec public.account_recovery_codes;
  v_ticket text;
  v_salt text;
  v_attempts int;
begin
  if not public.tastecard_v3_recovery_enabled() then
    raise exception '계정 복구는 아직 준비 중입니다.' using errcode = 'P0001', hint = 'recovery_disabled';
  end if;

  -- ① 세고(이전 호출이 남긴 기록) ② 기록 ③ 검증 — 실패해도 ②는 커밋됩니다.
  v_attempts := public.tastecard_v3_rate_count('recovery:' || coalesce(v_handle, '?'),
                                               'rl:recovery_begin', interval '1 hour');
  if v_attempts >= 5
     or public.tastecard_v3_rate_count('recovery:global', 'rl:recovery_begin', interval '1 hour') >= 100 then
    return jsonb_build_object('ok', false, 'hint', 'rate_limited', 'retryAfterMs', 3600000);
  end if;
  perform public.tastecard_v3_rate_note('recovery:' || coalesce(v_handle, '?'), 'rl:recovery_begin');
  perform public.tastecard_v3_rate_note('recovery:global', 'rl:recovery_begin');

  if not public.tastecard_v3_valid_handle(v_handle) then
    return jsonb_build_object('ok', false, 'hint', 'recovery_failed');
  end if;

  select c.user_id into v_user from public.profile_cards c where c.handle = v_handle;
  if v_user is null then
    perform public.tastecard_v3_log_event('recovery_unknown_handle', null, null, '{}'::jsonb);
    return jsonb_build_object('ok', false, 'hint', 'recovery_failed');
  end if;

  select * into v_rec from public.account_recovery_codes r where r.user_id = v_user for update;
  if v_rec.user_id is null or v_rec.used_at is not null or v_rec.fail_count >= 10 then
    return jsonb_build_object('ok', false, 'hint', 'recovery_failed');
  end if;

  if public.tastecard_v3_code_hash(p_code, v_rec.salt) <> v_rec.code_hash then
    update public.account_recovery_codes
       set fail_count = fail_count + 1, last_failed_at = now()
     where user_id = v_user;
    perform public.tastecard_v3_log_event('recovery_failed', null, v_user, '{}'::jsonb);
    return jsonb_build_object('ok', false, 'hint', 'recovery_failed');
  end if;

  v_ticket := public.tastecard_v3_new_token();
  v_salt := public.tastecard_v3_new_token();
  insert into public.recovery_tickets (user_id, ticket_hash, salt, expires_at)
  values (v_user, public.tastecard_v3_code_hash(v_ticket, v_salt), v_salt, now() + interval '15 minutes');

  perform public.tastecard_v3_log_event('recovery_ticket_issued', null, v_user, '{}'::jsonb);
  return jsonb_build_object(
    'ok', true,
    'ticket', v_ticket,
    'expiresAt', now() + interval '15 minutes',
    'nextStep', 'operator_verification'
  );
end;
$$;

/**
 * 복구 티켓 사용(1회). 계정의 이메일을 **마스킹해서** 알려 줍니다.
 * 세션·비밀번호를 만들지 않으므로 인증 우회가 아닙니다. 운영자가 서버에서
 * 티켓 사용 기록을 확인한 뒤 Supabase 대시보드/지원 절차로 복구합니다.
 */
create or replace function public.tastecard_v3_redeem_recovery_ticket(p_ticket text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_row public.recovery_tickets;
  v_email text;
  v_masked text;
begin
  if not public.tastecard_v3_recovery_enabled() then
    raise exception '계정 복구는 아직 준비 중입니다.' using errcode = 'P0001', hint = 'recovery_disabled';
  end if;
  if public.tastecard_v3_rate_count('recovery:redeem', 'rl:recovery_redeem', interval '1 hour') >= 60 then
    return jsonb_build_object('ok', false, 'hint', 'rate_limited', 'retryAfterMs', 600000);
  end if;
  perform public.tastecard_v3_rate_note('recovery:redeem', 'rl:recovery_redeem');

  v_row := null;
  for v_row in
    select * from public.recovery_tickets t
     where t.used_at is null and t.expires_at > now()
     order by t.created_at desc
     limit 50
  loop
    if public.tastecard_v3_code_hash(p_ticket, v_row.salt) = v_row.ticket_hash then
      exit;
    end if;
    v_row := null;
  end loop;

  if v_row.id is null then
    return jsonb_build_object('ok', false, 'hint', 'recovery_failed');
  end if;

  update public.recovery_tickets set used_at = now() where id = v_row.id;

  select u.email into v_email from auth.users u where u.id = v_row.user_id;
  if v_email is null or v_email = '' then
    v_masked := null;
  else
    v_masked := substr(split_part(v_email, '@', 1), 1, 1) || '***@'
                || substr(split_part(v_email, '@', 2), 1, 1) || '***';
  end if;

  perform public.tastecard_v3_log_event('recovery_ticket_redeemed', null, v_row.user_id, '{}'::jsonb);
  return jsonb_build_object(
    'ok', true,
    'userId', v_row.user_id,
    'emailMasked', v_masked,
    'usedAt', now()
  );
end;
$$;

-- ============================================================
-- 8. RLS — SELECT 정책만. 쓰기는 RPC(SECURITY DEFINER)만.
-- ============================================================
alter table public.profile_cards          enable row level security;
alter table public.profile_sensitive      enable row level security;
alter table public.follows                enable row level security;
alter table public.follow_permissions     enable row level security;
alter table public.follow_requests        enable row level security;
alter table public.follow_request_intros  enable row level security;
alter table public.personal_notes         enable row level security;
alter table public.contact_groups         enable row level security;
alter table public.contact_group_members  enable row level security;
alter table public.blocks                 enable row level security;
alter table public.network_events         enable row level security;
alter table public.account_recovery_codes enable row level security;
alter table public.recovery_tickets       enable row level security;
alter table public.v3_settings            enable row level security;

-- profile_cards: 본인 또는 내가 팔로우하는 사람(취향 카드는 팔로워에게 공개)
drop policy if exists profile_cards_select on public.profile_cards;
create policy profile_cards_select on public.profile_cards
  for select to authenticated
  using (
    user_id = auth.uid()
    or exists (
      select 1 from public.follows f
       where f.follower_id = auth.uid() and f.followee_id = profile_cards.user_id
         and not public.tastecard_v3_blocked(auth.uid(), profile_cards.user_id)
    )
  );

-- profile_sensitive: **본인만**. 상대용 정책을 만들지 않는 것이 핵심.
drop policy if exists profile_sensitive_select on public.profile_sensitive;
create policy profile_sensitive_select on public.profile_sensitive
  for select to authenticated
  using (user_id = auth.uid());

drop policy if exists follows_select on public.follows;
create policy follows_select on public.follows
  for select to authenticated
  using (follower_id = auth.uid() or followee_id = auth.uid());

drop policy if exists follow_permissions_select on public.follow_permissions;
create policy follow_permissions_select on public.follow_permissions
  for select to authenticated
  using (follower_id = auth.uid() or followee_id = auth.uid());

drop policy if exists follow_requests_select on public.follow_requests;
create policy follow_requests_select on public.follow_requests
  for select to authenticated
  using (requester_id = auth.uid() or target_id = auth.uid());

drop policy if exists follow_request_intros_select on public.follow_request_intros;
create policy follow_request_intros_select on public.follow_request_intros
  for select to authenticated
  using (
    exists (
      select 1 from public.follow_requests r
       where r.id = follow_request_intros.request_id
         and (r.requester_id = auth.uid() or r.target_id = auth.uid())
    )
  );

drop policy if exists personal_notes_select on public.personal_notes;
create policy personal_notes_select on public.personal_notes
  for select to authenticated
  using (owner_id = auth.uid());

drop policy if exists contact_groups_select on public.contact_groups;
create policy contact_groups_select on public.contact_groups
  for select to authenticated
  using (owner_id = auth.uid());

drop policy if exists contact_group_members_select on public.contact_group_members;
create policy contact_group_members_select on public.contact_group_members
  for select to authenticated
  using (owner_id = auth.uid());

drop policy if exists blocks_select on public.blocks;
create policy blocks_select on public.blocks
  for select to authenticated
  using (blocker_id = auth.uid());

-- network_events·account_recovery_codes·recovery_tickets·v3_settings: 정책 없음 = 아무도 못 읽음
--   (service_role·SECURITY DEFINER 만 접근)

-- 테이블 권한: 읽기는 authenticated 만(anon 은 v3 데이터를 볼 수 없음). 쓰기 권한은 주지 않습니다.
revoke all on public.profile_cards, public.profile_sensitive, public.follows,
              public.follow_permissions, public.follow_requests, public.follow_request_intros,
              public.personal_notes, public.contact_groups, public.contact_group_members,
              public.blocks, public.network_events, public.account_recovery_codes,
              public.recovery_tickets, public.v3_settings
  from public, anon, authenticated;

grant select on public.profile_cards, public.follows, public.follow_permissions,
                public.follow_requests, public.follow_request_intros, public.personal_notes,
                public.contact_groups, public.contact_group_members, public.blocks
  to authenticated;
grant select on public.profile_sensitive to authenticated;  -- RLS 로 본인만
grant usage, select on sequence public.network_events_id_seq to service_role;

-- ============================================================
-- 9. 함수 권한 — 공개 RPC 는 authenticated, 내부 헬퍼는 아무도.
--    (`tastecard_v3_` 접두 덕분에 v2.4 이벤트 트리거가 생성 시 자동으로 닫고,
--     아래 GRANT 가 공개할 것만 다시 엽니다.)
-- ============================================================
do $$
declare
  f record;
begin
  -- 9-a. 내부 헬퍼: 전부 차단
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public' and p.proname in (
       'tastecard_v3_require_uid', 'tastecard_v3_require_permanent',
       'tastecard_v3_clean_text', 'tastecard_v3_clean_array',
       'tastecard_v3_normalize_handle', 'tastecard_v3_valid_handle',
       'tastecard_v3_reserved_handles', 'tastecard_v3_rate_check', 'tastecard_v3_log_event',
       'tastecard_v3_code_hash', 'tastecard_v3_new_code', 'tastecard_v3_new_token',
       'tastecard_v3_setting', 'tastecard_v3_recovery_enabled',
       'tastecard_v3_card_json', 'tastecard_v3_relationship',
       'tastecard_v3_norm', 'tastecard_v3_assert_handle', 'tastecard_v3_touch_user',
       'tastecard_v3_project', 'tastecard_v3_request_json', 'tastecard_v3_close_request',
       'tastecard_v3_rate_count', 'tastecard_v3_rate_note',
       'tastecard_v3_has_network_data'
     )
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
  end loop;

  -- 9-a2. RLS 정책이 직접 호출하는 헬퍼 — authenticated 실행이 필요합니다.
  execute 'revoke all on function public.tastecard_v3_blocked(uuid, uuid) from public, anon';
  execute 'grant execute on function public.tastecard_v3_blocked(uuid, uuid) to authenticated';

  -- 9-b. 공개 RPC: authenticated 만
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public' and p.proname in (
       'tastecard_v3_account_state',
       'tastecard_v3_save_profile_card', 'tastecard_v3_import_local_card',
       'tastecard_v3_get_my_profile', 'tastecard_v3_set_profile_sensitive',
       'tastecard_v3_delete_my_profile', 'tastecard_v3_set_handle',
       'tastecard_v3_handle_available', 'tastecard_v3_suggest_handle',
       'tastecard_v3_get_shared_profile', 'tastecard_v3_search_profiles',
       'tastecard_v3_get_my_gathering_card',
       'tastecard_v3_issue_recovery_code',
       'tastecard_v3_send_follow_request', 'tastecard_v3_set_request_disclosure',
       'tastecard_v3_approve_follow_request', 'tastecard_v3_reject_follow_request',
       'tastecard_v3_cancel_follow_request', 'tastecard_v3_list_follow_requests',
       'tastecard_v3_unfollow', 'tastecard_v3_remove_follower',
       'tastecard_v3_set_follow_permission', 'tastecard_v3_get_follow_permission',
       'tastecard_v3_list_followers', 'tastecard_v3_list_following',
       'tastecard_v3_block_user', 'tastecard_v3_unblock_user'
     )
  loop
    execute format('revoke all on function %s from public, anon', f.sig);
    execute format('grant execute on function %s to authenticated', f.sig);
  end loop;

  -- 9-c. 복구 확인·사용: 세션이 없는 사람도 호출해야 하므로 anon 에도 엽니다.
  --      (계정 열거·무차별 대입은 96비트 코드 + 핸들당 5회/시간 + 실패 10회 잠금으로 방어)
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public' and p.proname in (
       'tastecard_v3_begin_recovery', 'tastecard_v3_redeem_recovery_ticket'
     )
  loop
    execute format('revoke all on function %s from public', f.sig);
    execute format('grant execute on function %s to anon, authenticated', f.sig);
  end loop;
end $$;

-- ============================================================
-- 10. 권한 감사 (누락 0건 확인용)
-- ============================================================
create or replace function public.tastecard_v3_audit_function_privileges()
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_internal_leak jsonb;
  v_anon_public jsonb;
  v_missing_grant jsonb;
begin
  -- 10-a. 내부 헬퍼인데 anon/authenticated 가 실행할 수 있는 함수
  select coalesce(jsonb_agg(jsonb_build_object('name', p.proname, 'args', pg_get_function_identity_arguments(p.oid))), '[]'::jsonb)
    into v_internal_leak
    from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public'
     and p.proname in (
       'tastecard_v3_require_uid', 'tastecard_v3_require_permanent',
       'tastecard_v3_clean_text', 'tastecard_v3_clean_array',
       'tastecard_v3_normalize_handle', 'tastecard_v3_valid_handle',
       'tastecard_v3_reserved_handles', 'tastecard_v3_rate_check', 'tastecard_v3_log_event',
       'tastecard_v3_code_hash', 'tastecard_v3_new_code', 'tastecard_v3_new_token',
       'tastecard_v3_setting', 'tastecard_v3_recovery_enabled',
       'tastecard_v3_card_json', 'tastecard_v3_relationship',
       'tastecard_v3_norm', 'tastecard_v3_assert_handle', 'tastecard_v3_touch_user',
       'tastecard_v3_project', 'tastecard_v3_request_json', 'tastecard_v3_close_request',
       'tastecard_v3_rate_count', 'tastecard_v3_rate_note',
       'tastecard_v3_has_network_data'
     )
     and (has_function_privilege('anon', p.oid, 'execute') or has_function_privilege('authenticated', p.oid, 'execute'));

  -- 10-b. anon 이 실행할 수 있는 공개 RPC(복구 2개 외에는 없어야 함)
  select coalesce(jsonb_agg(jsonb_build_object('name', p.proname, 'args', pg_get_function_identity_arguments(p.oid))), '[]'::jsonb)
    into v_anon_public
    from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public'
     and p.proname like 'tastecard_v3\_%'
     and has_function_privilege('anon', p.oid, 'execute');

  -- 10-c. 공개 RPC 인데 authenticated 권한이 빠진 함수
  select coalesce(jsonb_agg(jsonb_build_object('name', p.proname, 'args', pg_get_function_identity_arguments(p.oid))), '[]'::jsonb)
    into v_missing_grant
    from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public'
     and p.proname in (
       'tastecard_v3_account_state',
       'tastecard_v3_save_profile_card', 'tastecard_v3_import_local_card',
       'tastecard_v3_get_my_profile', 'tastecard_v3_set_profile_sensitive',
       'tastecard_v3_delete_my_profile', 'tastecard_v3_set_handle',
       'tastecard_v3_handle_available', 'tastecard_v3_suggest_handle',
       'tastecard_v3_get_shared_profile', 'tastecard_v3_search_profiles',
       'tastecard_v3_get_my_gathering_card', 'tastecard_v3_issue_recovery_code',
       'tastecard_v3_send_follow_request', 'tastecard_v3_set_request_disclosure',
       'tastecard_v3_approve_follow_request', 'tastecard_v3_reject_follow_request',
       'tastecard_v3_cancel_follow_request', 'tastecard_v3_list_follow_requests',
       'tastecard_v3_unfollow', 'tastecard_v3_remove_follower',
       'tastecard_v3_set_follow_permission', 'tastecard_v3_get_follow_permission',
       'tastecard_v3_list_followers', 'tastecard_v3_list_following',
       'tastecard_v3_block_user', 'tastecard_v3_unblock_user'
     )
     and not has_function_privilege('authenticated', p.oid, 'execute');

  return jsonb_build_object(
    'internal_helpers_executable', v_internal_leak,
    'anon_executable_public', v_anon_public,
    'public_rpc_missing_grant', v_missing_grant,
    'ok', jsonb_array_length(v_internal_leak) = 0 and jsonb_array_length(v_missing_grant) = 0
  );
end;
$$;

revoke all on function public.tastecard_v3_audit_function_privileges() from public, anon, authenticated;
grant execute on function public.tastecard_v3_audit_function_privileges() to service_role;

-- ============================================================
-- 11. 90일 익명 계정 정리 보호 (v2.4 함수 확장 — GA 시점에 v2.4 파일에 반영)
-- ============================================================
-- v2.4 프로젝트의 tastecard_cleanup_orphan_anon_users() 에 아래 조건을 AND 로 추가합니다
-- (Phase 0 §5.8). v3 프로젝트에서만 미리 켜 두려면 이 파일 마지막의 "선택 적용" 블록을 씁니다.
--
--   and not exists (select 1 from public.profile_cards p         where p.user_id = u.id)
--   and not exists (select 1 from public.profile_sensitive s     where s.user_id = u.id)
--   and not exists (select 1 from public.follows f               where f.follower_id = u.id or f.followee_id = u.id)
--   and not exists (select 1 from public.follow_requests r       where r.requester_id = u.id or r.target_id = u.id)
--   and not exists (select 1 from public.personal_notes n        where n.owner_id = u.id or n.followee_id = u.id)
--   and not exists (select 1 from public.contact_groups g        where g.owner_id = u.id)
--   and not exists (select 1 from public.contact_group_members m where m.owner_id = u.id)
--   and not exists (select 1 from public.blocks b                where b.blocker_id = u.id or b.blocked_id = u.id)
--
-- 필수 테스트: T1 프로필만 있는 정식 사용자 → 삭제 안 됨 / T2 팔로우만 있는 익명 → 삭제 안 됨
--             T3 v3 행 없는 익명 → 기존대로 삭제 / T4 정리↔프로필 생성 동시 → 살아남음

/** v3 보호 조건만 따로 판정 — 정리 함수·테스트가 함께 씁니다. */
create or replace function public.tastecard_v3_has_network_data(p_user uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (select 1 from public.profile_cards p where p.user_id = p_user)
      or exists (select 1 from public.profile_sensitive s where s.user_id = p_user)
      or exists (select 1 from public.follows f where f.follower_id = p_user or f.followee_id = p_user)
      or exists (select 1 from public.follow_requests r where r.requester_id = p_user or r.target_id = p_user)
      or exists (select 1 from public.personal_notes n where n.owner_id = p_user or n.followee_id = p_user)
      or exists (select 1 from public.contact_groups g where g.owner_id = p_user)
      or exists (select 1 from public.contact_group_members m where m.owner_id = p_user)
      or exists (select 1 from public.blocks b where b.blocker_id = p_user or b.blocked_id = p_user);
$$;

revoke all on function public.tastecard_v3_has_network_data(uuid) from public, anon, authenticated;
grant execute on function public.tastecard_v3_has_network_data(uuid) to service_role;

/**
 * v3 프로젝트용 익명 계정 정리 — v2.4 정리에 **v3 보호 조건**을 더한 같은 동작.
 * GA 시점에는 v2.4 의 `tastecard_cleanup_orphan_anon_users` 본문에 같은 조건을 넣고,
 * 이 함수는 호환용으로 남깁니다(운영은 한쪽만 사용).
 */
create or replace function public.tastecard_v3_cleanup_orphan_anon_users(p_dry_run boolean default true)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_ids uuid[];
  v_count int := 0;
  v_deleted int := 0;
  v_dry boolean := coalesce(p_dry_run, true);
  v_protected int := 0;
begin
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
         and not coalesce(public.tastecard_v3_has_network_data(u.id), false)
       for update of u skip locked
    ) c;

  v_count := coalesce(array_length(v_ids, 1), 0);

  -- 참고: v3 데이터가 있어 보호된 90일 지난 익명 계정 수(운영 확인용)
  select count(*) into v_protected
    from auth.users u
   where u.is_anonymous = true
     and u.created_at < now() - interval '90 days'
     and public.tastecard_v3_has_network_data(u.id);

  if v_dry then
    return jsonb_build_object('supported', true, 'dry_run', true,
                              'candidates', v_count, 'protected_v3', v_protected, 'deleted', 0);
  end if;

  delete from auth.users u
   where u.id = any(v_ids)
     and u.is_anonymous = true
     and u.created_at < now() - interval '90 days'
     and not coalesce(public.tastecard_v3_has_network_data(u.id), false);
  get diagnostics v_deleted = row_count;

  return jsonb_build_object('supported', true, 'dry_run', false,
                            'candidates', v_count, 'protected_v3', v_protected,
                            'deleted', v_deleted,
                            'skipped_concurrent', greatest(v_count - v_deleted, 0));
end;
$$;

revoke all on function public.tastecard_v3_cleanup_orphan_anon_users(boolean) from public, anon, authenticated;
grant execute on function public.tastecard_v3_cleanup_orphan_anon_users(boolean) to service_role;

-- ============================================================
-- 12. 롤백 (자식 → 부모 순서)
-- ============================================================
-- drop function if exists public.tastecard_v3_audit_function_privileges();
-- drop function if exists public.tastecard_v3_has_network_data(uuid);
-- drop table if exists public.recovery_tickets;
-- drop table if exists public.account_recovery_codes;
-- drop table if exists public.network_events;
-- drop table if exists public.blocks;
-- drop table if exists public.contact_group_members;
-- drop table if exists public.contact_groups;
-- drop table if exists public.personal_notes;
-- drop table if exists public.follow_request_intros;
-- drop table if exists public.follow_requests;
-- drop table if exists public.follow_permissions;
-- drop table if exists public.follows;
-- drop table if exists public.profile_sensitive;
-- drop table if exists public.profile_cards;
-- drop table if exists public.v3_settings;
