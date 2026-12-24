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
   · 이름·핸들 검색 — 최소 필드만, 핸들은 기본 검색 가능 / 이름은 2026-12-18 확정 정책대로
     **기본 허용(opt-out)** 이고 본인이 `set_searchable(false)` 로 끌 수 있습니다(기존에 명시적으로
     끈 설정은 유지). 차단 양방향 제외, rate limit.

   변경 이력
   - 2026-12-17  Phase 0 스텁 (픽희).
   - 2026-12-18  Phase 1 구현 (픽희) — 테이블 14 · RPC 20 · RLS · 권한 · 감사.
                 짚희 Stage 1 계약(v3-api-contract.md)과 대조해 DTO·오류 코드를 맞춤.
   - 2026-12-18  Stage 3 (픽희) — Archive(보존 동의·원자 처리·RLS) · Block 강화(단일 트랜잭션) ·
                 개인 메모/그룹 RPC · 모임 목록 · 이름 검색 선택 동의 · 요청 만료/개인정보 정리 ·
                 정책 버전 동의 · 차단 상대 오류 은닉(not_found 로 통일).
   - 2026-12-18  Stage 4A.1 (픽희) — 이름 검색 **opt-out** 전환(명시적 비공개 유지 마이그레이션) ·
                 privateRecords 범위 확장(차단 해제 후·그룹만 있는 기록·그룹 해제) ·
                 요청 상태 필터/집계 · 지연 만료 강화(승인·거절·취소·재요청) ·
                 요청 이력 보관 기간 설정(follow_request_history_days) · 양방향 Archive 삭제·권한 회수 테스트 보강.
   - 2026-12-18  Stage 4A.2 (픽희) — **모임 내 차단 정책 최종 확정**: 차단해도 멤버십·카드 소유·
                 실제 인원수(memberCount)는 유지하되, 차단 당사자(양방향)끼리 모임 안에서도 상대의
                 개별 명함·민감정보(연락처·알레르기)를 볼 수 없게 서버 권한을 강제(11d-2 장 — v2.4 RLS
                 헬퍼 3개를 같은 시그니처로 교체. `supabase_schema.sql` 파일은 손대지 않아 v2.4 단독
                 프로젝트/회귀에는 영향 없음). `list_gatherings.lastActivityAt` 은 차단 상대 카드 갱신을
                 제외. 요청 이력 보관은 **종료 시점부터 90일** 확정(`follow_request_history_days=90`).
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
volatile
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
  -- Stage 5.4.2: 계정 삭제(FOR UPDATE → auth.users 삭제)와 쓰기 경로를 직렬화하기 위해 계정 행에 FOR SHARE 를 잡습니다.
  --   · 계정이 이미 삭제되었으면(행 없음) 기존 JWT 로 어떤 RPC 도 통과하지 못합니다.
  --   · PostgREST 는 STABLE 함수를 읽기 전용 트랜잭션에서 실행하므로, 읽기 전용 트랜잭션에서는
  --     잠금 없이 존재만 확인합니다(SELECT FOR SHARE 는 읽기 전용 트랜잭션에서 오류).
  if current_setting('transaction_read_only', true) = 'on' then
    if not exists (select 1 from auth.users u where u.id = v_uid) then
      raise exception '세션이 만료되었습니다. 다시 로그인해 주세요.'
        using errcode = '28000', hint = 'session_expired';
    end if;
  elsif not exists (select 1 from auth.users u where u.id = v_uid for share) then
    raise exception '세션이 만료되었습니다. 다시 로그인해 주세요.'
      using errcode = '28000', hint = 'session_expired';
  end if;
  -- Stage 5.4.3: 로그아웃(세션 삭제) 뒤 exp 전까지 남은 access JWT 를 거부합니다.
  if not public.tastecard_v3_session_alive() then
    raise exception '세션이 만료되었습니다. 다시 로그인해 주세요.'
      using errcode = '28000', hint = 'session_expired';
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
volatile
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
  v_anon boolean;
  v_found boolean := false;
begin
  if v_uid is null then
    raise exception '세션이 필요합니다. 페이지를 새로고침해 주세요.'
      using errcode = '28000', hint = 'auth_required';
  end if;
  -- Stage 5.4.2: 계정 삭제와 직렬화(FOR SHARE). 읽기 전용 트랜잭션(PostgREST STABLE RPC)에서는 잠금 없이 확인만 합니다.
  if current_setting('transaction_read_only', true) = 'on' then
    select u.is_anonymous into v_anon from auth.users u where u.id = v_uid;
  else
    select u.is_anonymous into v_anon from auth.users u where u.id = v_uid for share;
  end if;
  v_found := found;
  if not v_found then
    raise exception '계정을 찾을 수 없습니다.' using errcode = '28000', hint = 'auth_required';
  end if;
  if v_anon then
    raise exception '계정 연결(이메일 인증)이 필요합니다.'
      using errcode = '42501', hint = 'identity_required';
  end if;
  -- Stage 5.4.3: 로그아웃(세션 삭제) 뒤 exp 전까지 남은 access JWT 를 거부합니다.
  if not public.tastecard_v3_session_alive() then
    raise exception '세션이 만료되었습니다. 다시 로그인해 주세요.'
      using errcode = '28000', hint = 'session_expired';
  end if;
  return v_uid;
end;
$$;

-- ------------------------------------------------------------
-- 1-1b. Stage 5.4.3 — 세션 생존 확인 (로그아웃·세션 종료 뒤 기존 access JWT 차단의 단일 출처)
--   · "지금 이 JWT 의 세션이 아직 살아 있는가" — auth.sessions 행 존재 여부.
--   · GoTrue 는 로그아웃(scope=local 은 그 세션, global 은 전 세션)에서 auth.sessions 행을 지웁니다.
--     세션 존재 여부
--       · 익명(anonymous) 세션도 auth.sessions 행이 있어 true (정식 참여 흐름·v2.4 호환 유지)
--       · 계정 삭제 RPC 는 auth.sessions 행을 지운 뒤 auth.users 를 지움 → false
--       · 남의 세션 존재 여부는 알려주지 않습니다(auth.uid() 본인 것만 확인)
--   · security definer · STABLE — SELECT 만 하므로 PostgREST 읽기 전용 트랜잭션에서도 안전합니다.
--   · RLS 정책에서 (select public.tastecard_v3_session_alive()) 로 쓰면 문장당 1회만 평가됩니다.
--   · realtime.messages RLS(§11d-1)도 이 함수를 씁니다.
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_session_alive()
returns boolean
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
begin
  if auth.uid() is null then
    return false;
  end if;
  return exists (
    select 1 from auth.sessions s
     where s.id::text = coalesce(auth.jwt() ->> 'session_id', '')
       and s.user_id = auth.uid()
  );
end;
$$;

revoke all on function public.tastecard_v3_session_alive() from public, anon;
grant execute on function public.tastecard_v3_session_alive() to authenticated;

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

-- ------------------------------------------------------------
-- 1-8. 정책 버전 — 서버가 권위를 갖고, 클라이언트가 보낸 값은 "표시된 문구 버전"과 대조합니다.
--      문구를 바꾸면 v3_settings 값만 올리면 됩니다(SQL Editor).
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_policy_version()
returns text
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v text := public.tastecard_v3_setting('consent_version');
begin
  if v is null or btrim(v) = '' then
    return public.tastecard_consent_version();   -- v2.4 와 같은 문구 버전을 기본값으로
  end if;
  return v;
end;
$$;

create or replace function public.tastecard_v3_archive_policy_version()
returns text
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v text := public.tastecard_v3_setting('archive_policy_version');
begin
  return coalesce(nullif(btrim(coalesce(v, '')), ''), '2026-12-v3.0');
end;
$$;

/** 이름 검색 정책 — 2026-12-18 확정: **기본 허용(opt-out)**. 본인이 끄면 `searchable=false`.
 *  (운영 설정값이 `opt_in` 이면 예전처럼 기본 비허용으로 되돌릴 수 있습니다.) */
create or replace function public.tastecard_v3_default_searchable()
returns boolean
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
begin
  return coalesce(public.tastecard_v3_setting('search_name_policy'), 'opt_out') <> 'opt_in';
end;
$$;

create or replace function public.tastecard_v3_search_policy()
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_exposure text := coalesce(public.tastecard_v3_setting('search_name_policy'), 'opt_out');
begin
  return jsonb_build_object(
    'nameExposure', v_exposure,
    'defaultSearchable', v_exposure <> 'opt_in',
    'minQueryLength', 2,
    'version', public.tastecard_v3_policy_version()
  );
end;
$$;

/** 대기 요청 만료 일수(0 이하 = 만료 없음, 정책 확정 전 기본 30일). */
create or replace function public.tastecard_v3_request_ttl_days()
returns int
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v text := public.tastecard_v3_setting('follow_request_ttl_days');
  v_n int;
begin
  begin
    v_n := nullif(btrim(coalesce(v, '')), '')::int;
  exception when others then
    v_n := 30;
  end;
  return coalesce(v_n, 30);
end;
$$;

/** 거절 뒤 재요청 대기 일수(Stage 4A 확정 기본 30일, 0 이하 = 제한 없음). */
create or replace function public.tastecard_v3_reject_retry_days()
returns int
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v text := public.tastecard_v3_setting('reject_retry_days');
  v_n int;
begin
  begin
    v_n := nullif(btrim(coalesce(v, '')), '')::int;
  exception when others then
    v_n := 30;
  end;
  return coalesce(v_n, 30);
end;
$$;

/** 종결된 팔로우 요청 이력의 보관 일수(Stage 4A.1 — 정책 확정 전 설정값, 기본 90일).
 *  0 이하 = 자동 삭제하지 않음(보관). `prune_private_data` 가 이 값을 읽습니다. */
create or replace function public.tastecard_v3_request_history_days()
returns int
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v text := public.tastecard_v3_setting('follow_request_history_days');
  v_n int;
begin
  begin
    v_n := nullif(btrim(coalesce(v, '')), '')::int;
  exception when others then
    v_n := 90;
  end;
  return coalesce(v_n, 90);
end;
$$;

-- ------------------------------------------------------------
-- 1-9. 당사자 쌍 잠금 — 팔로우 종료·Archive 생성·차단·요청이 같은 순서로 줄을 서게 합니다.
--      (차단과 Archive 생성의 경쟁 조건을 막는 유일한 지점)
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_pair_key(p_a uuid, p_b uuid)
returns bigint
language sql
immutable
set search_path = public, pg_temp
as $$
  select hashtextextended(least(p_a::text, p_b::text) || ':' || greatest(p_a::text, p_b::text), 0)
$$;

create or replace function public.tastecard_v3_lock_pair(p_a uuid, p_b uuid)
returns void
language plpgsql
volatile
security definer
set search_path = public, pg_temp
as $$
begin
  -- 한 트랜잭션이 끝날 때 자동으로 풀립니다(명시적 unlock 없음).
  perform pg_advisory_xact_lock(public.tastecard_v3_pair_key(p_a, p_b));
end;
$$;

-- 1-9b. Archive 명함 주인(p_subject) 단위 잠금 — Archive 생성(동의 읽기·스냅샷 쓰기)과
--       동의 철회·명함 삭제가 같은 줄에 서게 합니다.
--       (쌍 잠금만으로는 "동의 철회"가 Archive 를 보지 못해, 철회 뒤에도 preserved 스냅샷이
--        남는 경쟁 조건이 실제 PostgreSQL 동시 세션에서 재현됐습니다 — Stage 3.1 수정)
--       잠금 순서: 쌍 잠금 → 명함 주인 잠금. 동의 철회·명함 삭제는 쌍 잠금을 잡지 않습니다.
create or replace function public.tastecard_v3_lock_archive_subject(p_subject uuid)
returns void
language plpgsql
volatile
security definer
set search_path = public, pg_temp
as $$
begin
  if p_subject is null then
    return;
  end if;
  perform pg_advisory_xact_lock(hashtextextended('archive_subject:' || p_subject::text, 0));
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
  -- 2026-12-18 확정: 이름 검색은 기본 허용(opt-out). 본인이 끄면 false 로 바뀝니다.
  searchable boolean not null default true,
  -- 사용자가 이름 공개를 직접 선택했는지(마이그레이션·표시용). 기본값 false = 한 번도 선택 안 함.
  searchable_explicit boolean not null default false,
  adult_confirmed boolean not null default false,
  adult_confirmed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint profile_cards_handle_shape check (handle is null or handle ~ '^[a-z0-9_]{3,24}$'),
  constraint profile_cards_name_len check (char_length(name_ko) <= 30 and char_length(name_en) <= 40)
);

-- 이미 적용된 DB(opt-in 시기)에는 기본값과 추적 컬럼을 추가합니다(멱등).
alter table public.profile_cards alter column searchable set default true;
alter table public.profile_cards add column if not exists searchable_explicit boolean not null default false;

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

-- Stage 3: 동의 문구 버전 기록(서버 권위). 기존 DB 에도 더해집니다.
alter table public.profile_sensitive add column if not exists policy_version text;
alter table public.profile_sensitive add column if not exists policy_consented_at timestamptz;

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
--   Stage 5.4.3(PO 승인): **타인이 작성한 비공개 개인 메모는 계정 삭제 뒤에도 보존**합니다.
--     · owner_id(H) 외에 followee_id(H) 에도 auth.users FK CASCADE 가 걸려 있으면
--       H 의 auth.users 행 삭제가 타인(A→H)이 쓴 메모까지 지워 버리므로 followee_id FK 를 뺍니다.
--     · owner_id FK(CASCADE)는 유지 — H 가 쓴 메모(owner_id=H)는 H 삭제와 함께 사라집니다.
--     · followee_id 에 남는 H 의 uid 는 무작위 UUID 일 뿐(이메일·핸들·이름 등 식별 정보 없음).
create table if not exists public.personal_notes (
  owner_id uuid not null references auth.users(id) on delete cascade,
  followee_id uuid not null,
  note text not null default '' check (char_length(note) <= 1000),
  updated_at timestamptz not null default now(),
  primary key (owner_id, followee_id)
);
-- 이미 FK 가 걸린 DB(Stage 5.4.2 이하)에서는 뗍니다(재실행 멱등).
alter table public.personal_notes drop constraint if exists personal_notes_followee_id_fkey;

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
insert into public.v3_settings (key, value) values ('recovery_enabled', 'off')
on conflict (key) do nothing;   -- 운영자가 켠 값을 되돌리지 않습니다.

insert into public.v3_settings (key, value) values
  ('schema_version', '3.0-stage3'),
  ('consent_version', '2026-12-v2.4'),        -- 동의·처리방침 문구 버전(서버 권위)
  ('archive_policy_version', '2026-12-v3.0'), -- Archive 사전 안내·보존 동의 문구 버전
  ('search_name_policy', 'opt_out'),          -- 2026-12-18 확정: 이름 검색 기본 허용(opt-out)
  ('follow_request_ttl_days', '30'),          -- 대기 요청 자동 만료(0 = 끔)
  ('reject_retry_days', '30'),                -- 거절 뒤 재요청 대기(Stage 4A 확정 기본 30일, 0 = 끔)
  ('follow_request_history_days', '90')       -- 종결 요청 이력 보관 일수(Stage 4A.1 — 정책 확정 전 설정값, 0 = 삭제 안 함)
on conflict (key) do update set value = excluded.value, updated_at = now()
where public.v3_settings.value <> excluded.value;

-- 2-14b. 이름 검색 opt-out 전환 마이그레이션 (1회)
--   · 기존에 사용자가 직접 「이름 공개」를 켰거나 끈 기록(network_events.searchable_on/off)이 있으면
--     그 선택을 searchable_explicit=true 로 표시하고 현재 값을 그대로 둘니다(명시적 비공개 유지).
--   · 한 번도 선택하지 않아 False(예전 기본값)였던 프로필만 새 기본값 True(기본 허용)로 옮깁니다.
--   · 마커가 있으면 재실행해도 다시 돌지 않아, 운영 중 사용자가 바꾼 선택을 되돌리지 않습니다.
do $$
declare
  v_done text;
  v_explicit int := 0;
  v_opted_in int := 0;
begin
  select s.value into v_done from public.v3_settings s where s.key = 'search_opt_out_migrated';
  if v_done is null then
    update public.profile_cards c
       set searchable_explicit = true
     where c.searchable = true
        or exists (select 1 from public.network_events e
                    where e.actor = c.user_id
                      and e.action in ('searchable_on','searchable_off'));
    get diagnostics v_explicit = row_count;

    update public.profile_cards c
       set searchable = true
     where c.searchable = false
       and coalesce(c.searchable_explicit, false) = false;
    get diagnostics v_opted_in = row_count;

    insert into public.v3_settings (key, value) values
      ('search_opt_out_migrated', '2026-12-18')
    on conflict (key) do nothing;

    raise notice '이름 검색 opt-out 전환: 선택 유지/명시 %건, 기본값 허용으로 전환 %건', v_explicit, v_opted_in;
  end if;
end $$;

-- 2-15. archive_consents — "팔로우가 끝나도 내 기본 명함을 상대 명함첩에 보존해도 되는가".
--   행이 없으면 **미동의(닫힘)** 입니다. 명함 소유자만 쓸 수 있고(RPC 전용),
--   철회하면 지금까지 보존된 내 명함 스냅샷을 모두 지웁니다(값 삭제 + 상태 revoked).
create table if not exists public.archive_consents (
  user_id         uuid primary key references auth.users(id) on delete cascade,
  allow_archive   boolean not null default false,
  policy_version  text not null,
  consented_at    timestamptz,
  revoked_at      timestamptz,
  updated_at      timestamptz not null default now()
);

-- 2-16. archive_entries — 팔로우 종료 시 보존되는 **마지막 기본 명함**. 소유자(받는 사람)만 열람.
--   · card 에는 기본 명함 필드만 들어갑니다. **연락처·알레르기는 컬럼 자체가 없습니다.**
--   · card_status='not_consented' 이면 명함 스냅샷을 저장하지 않습니다(사전 동의 없음).
--   · 개인 메모·그룹은 personal_notes·contact_group_members 에 그대로 남아 여기서 join 됩니다.
create table if not exists public.archive_entries (
  id            uuid primary key default gen_random_uuid(),
  owner_id      uuid not null references auth.users(id) on delete cascade,
  -- Stage 5.4.2: subject_id 에는 auth.users FK 를 두지 않습니다(on delete cascade 금지).
  --   계정 삭제로 auth.users 행이 사라져도 상대 Archive 의 '파기됨(purged)' 흔적 행을 보존해야 합니다.
  subject_id    uuid not null,
  reason        text not null default 'unfollowed'
                check (reason in ('unfollowed','follower_removed','profile_deleted')),
  card          jsonb,                     -- 기본 명함 스냅샷(연락처·알레르기 없음)
  handle        text,
  name_ko       text,
  name_en       text,
  card_updated_at timestamptz,             -- 스냅샷의 "마지막 업데이트" 날짜
  card_status   text not null default 'not_consented'
                check (card_status in ('preserved','not_consented','revoked','purged')),
  status        text not null default 'archived'
                check (status in ('archived','restored')),
  consent_version    text,
  consent_confirmed_at timestamptz,
  archived_at   timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  unique (owner_id, subject_id),
  constraint archive_entries_no_self check (owner_id <> subject_id)
);
create index if not exists archive_entries_owner_idx
  on public.archive_entries (owner_id, status, archived_at desc);
create index if not exists archive_entries_subject_idx
  on public.archive_entries (subject_id, card_status);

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
    when exists (select 1 from public.follow_requests r where r.requester_id = p_me and r.target_id = p_other
                  and r.status = 'pending' and (r.expires_at is null or r.expires_at > now())) then 'pending_out'
    when exists (select 1 from public.follow_requests r where r.requester_id = p_other and r.target_id = p_me
                  and r.status = 'pending' and (r.expires_at is null or r.expires_at > now())) then 'pending_in'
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
    'schemaVersion', public.tastecard_v3_setting('schema_version'),
    'policy', jsonb_build_object('version', public.tastecard_v3_policy_version()),
    'searchPolicy', public.tastecard_v3_search_policy(),
    'searchable', coalesce(v_profile.searchable, public.tastecard_v3_default_searchable()),
    'archive', jsonb_build_object(
      'allowArchive', coalesce((select a.allow_archive from public.archive_consents a where a.user_id = v_uid), false),
      'policyVersion', public.tastecard_v3_archive_policy_version(),
      'consentedAt', (select a.consented_at from public.archive_consents a where a.user_id = v_uid)
    )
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
  v_current text := public.tastecard_v3_policy_version();
begin
  select * into v_profile from public.profile_cards c where c.user_id = v_uid;
  if v_profile.user_id is null then
    return jsonb_build_object('ok', true, 'exists', false, 'userId', v_uid,
                              'searchable', public.tastecard_v3_default_searchable(),
                              'searchPolicy', public.tastecard_v3_search_policy());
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
    'searchableExplicit', v_profile.searchable_explicit,
    'searchPolicy', public.tastecard_v3_search_policy(),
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
    ),
    -- 화면이 "지금 보여 준 문구 버전"을 서버 값과 맞추는 데 씁니다(불일치면 재동의).
    'policy', jsonb_build_object(
      'version', v_current,
      'sensitiveVersion', v_sens.policy_version,
      'consentedAt', v_sens.policy_consented_at,
      'reconsentRequired', (v_sens.user_id is not null and v_sens.policy_version is not null
                            and v_sens.policy_version <> v_current)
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
  p_allergy_collect_consent boolean default false,
  p_policy_version text default null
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
  v_current text := public.tastecard_v3_policy_version();
  v_ack text := nullif(btrim(coalesce(p_policy_version, '')), '');
  v_prev text;
begin
  perform public.tastecard_v3_touch_user(auth.uid());
  if not exists (select 1 from public.profile_cards c where c.user_id = v_uid) then
    raise exception '먼저 내 명함을 만들어 주세요.' using errcode = 'P0001', hint = 'profile_required';
  end if;
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:set_sensitive', 60, interval '1 hour');

  -- 정책 버전: 서버가 권위입니다. 클라이언트가 보낸 값은 "화면에 보여 준 문구 버전"과 대조합니다.
  select s.policy_version into v_prev from public.profile_sensitive s where s.user_id = v_uid;
  if v_ack is not null and v_ack <> v_current then
    raise exception '약관 문구가 바뀌었습니다. 새 문구를 확인해 주세요.'
      using errcode = '22023', hint = 'policy_version_mismatch',
            detail = jsonb_build_object('currentVersion', v_current, 'sentVersion', v_ack,
                                        'reconsentRequired', true)::text;
  end if;
  if v_ack is null and v_prev is not null and v_prev <> v_current then
    -- 구버전 동의로는 새 문구 동의를 대신할 수 없습니다.
    raise exception '새 약관 문구에 다시 동의해 주세요.'
      using errcode = '22023', hint = 'reconsent_required',
            detail = jsonb_build_object('currentVersion', v_current, 'storedVersion', v_prev)::text;
  end if;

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
    user_id, contact, allergies, allergy_status, allergy_collect_consent, allergy_collect_consented_at,
    policy_version, policy_consented_at, updated_at
  ) values (
    v_uid, v_contact, v_allergies, v_status, v_consent,
    case when v_consent then now() else null end,
    coalesce(v_ack, v_current),
    case when v_ack is not null then now() else null end,
    now()
  )
  on conflict (user_id) do update set
    contact = excluded.contact,
    allergies = excluded.allergies,
    allergy_status = excluded.allergy_status,
    allergy_collect_consent = excluded.allergy_collect_consent,
    allergy_collect_consented_at = case
      when excluded.allergy_collect_consent then coalesce(public.profile_sensitive.allergy_collect_consented_at, now())
      else null end,
    policy_version = excluded.policy_version,
    policy_consented_at = coalesce(excluded.policy_consented_at, public.profile_sensitive.policy_consented_at),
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
    jsonb_build_object('contact', v_contact <> '', 'allergyStatus', v_status,
                       'contactGrantsRevoked', v_revoked,
                       'policyVersion', coalesce(v_ack, v_current), 'policyAcknowledged', v_ack is not null)
  );

  return jsonb_build_object(
    'ok', true,
    'contact', v_contact,
    'allergies', to_jsonb(v_allergies),
    'allergyStatus', v_status,
    'allergyCollectConsent', v_consent,
    'policyVersion', coalesce(v_ack, v_current),
    'policyVersionAcknowledged', v_ack is not null
  );
end;
$$;

/** 내 명함·계정 데이터 삭제 (Stage 5.4.2 — P0 계정 삭제 보안 보완). 되돌릴 수 없음.
 *  한 트랜잭션(원자적)에서:
 *   ① auth.users 계정 행 FOR UPDATE 잠금 — 다른 RPC(require_uid/require_permanent 의 FOR SHARE)와 직렬화
 *      · 먼저 시작된 쓰기 RPC 는 FOR SHARE 를 쥐고 있어 끝나면 그 변경까지 이어서 지우고,
 *      · 삭제 중에 들어온 RPC 는 잠금 해제 뒤 "행 없음" 을 보고 거부됩니다.
 *   ② 호스트(owner_id)인 모임: 종료(closed) · 초대 링크·토큰 무효화(gathering_invites 삭제) ·
 *      전 참석자 민감정보 삭제(기존 종료 정책과 같은 규칙) · 자동 호스트 승계 없음 · 호스트 카드·멤버십 정리
 *   ③ 참석자인 모든 모임에서 탈퇴: 모임 카드(cards → card_contact·card_allergy·card_deletion_codes CASCADE)와
 *      멤버십(gathering_members) 삭제 — 차단과 달리 멤버십을 유지하지 않습니다.
 *   ④ v3 데이터(프로필·민감·관계·요청·메모·그룹·차단·복구 코드) 삭제 · Archive 파기(purged) ·
 *      동의 이력(tastecard_consent_events)·감사·rate 기록은 기존 보존 정책대로 유지.
 *   ⑤ Auth 세션 · Refresh Token 폐기(auth.sessions · auth.refresh_tokens)
 *   ⑥ Auth 계정 행 삭제(auth.users) — 이후 기존 JWT 는 require_uid/require_permanent 가 모두 거부.
 *  멱등: 이미 삭제가 커밋된 계정의 재시도는 {ok:true, deleted:true, alreadyDeleted:true} 로 답합니다.
 */
create or replace function public.tastecard_v3_delete_my_profile(p_confirm boolean default false)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
  v_user record;
  v_g record;
  v_m record;
  v_host_closed int := 0;
  v_left int := 0;
  v_cards int := 0;
  v_card_rows int := 0;
  v_sessions int := 0;
  v_refresh int := 0;
  v_sensitive int := 0;
  v_invites int := 0;
begin
  if v_uid is null then
    raise exception '세션이 필요합니다. 페이지를 새로고침해 주세요.' using errcode = '28000', hint = 'auth_required';
  end if;
  if p_confirm is not true then
    raise exception '삭제하려면 확인이 필요합니다.' using errcode = '22023', hint = 'confirm_required';
  end if;

  -- 계정 행 잠금(직렬화). 이전에 삭제가 커밋된 계정의 재시도는 멱등 성공으로 답합니다.
  select u.id, coalesce(u.is_anonymous, false) as is_anonymous into v_user
    from auth.users u where u.id = v_uid for update;
  if not found then
    if exists (select 1 from public.network_events e
                where e.kind = 'audit' and e.action = 'account_data_deleted' and e.actor = v_uid) then
      return jsonb_build_object('ok', true, 'deleted', true, 'alreadyDeleted', true);
    end if;
    raise exception '계정을 찾을 수 없습니다.' using errcode = '28000', hint = 'auth_required';
  end if;
  if v_user.is_anonymous then
    raise exception '계정 연결(이메일 인증)이 필요합니다.' using errcode = '42501', hint = 'identity_required';
  end if;
  -- Stage 5.4.3: 로그아웃(세션 삭제) 뒤 남은 access JWT 로는 삭제할 수 없습니다.
  --   (계정이 이미 삭제된 멱등 재시도는 위 '행 없음 → alreadyDeleted' 분기에서 먼저 답합니다.)
  if not public.tastecard_v3_session_alive() then
    raise exception '세션이 만료되었습니다. 다시 로그인해 주세요.' using errcode = '28000', hint = 'session_expired';
  end if;

  -- Archive 생성(동의 읽기·스냅샷 쓰기)과 직렬화 — 삭제 뒤 만들어지는 스냅샷을 막습니다.
  perform public.tastecard_v3_lock_archive_subject(v_uid);

  -- ② 호스트인 모임 — 종료 · 초대 토큰 무효화 · 민감정보 삭제(기본 종료 정책) · 호스트 승계 없음
  for v_g in
    select g.id from public.gatherings g where g.owner_id = v_uid order by g.id
  loop
    -- 잠금 순서: 모임방 → 멤버십 (v2.4 save_card·join·close 와 같은 순서)
    perform 1 from public.gatherings g where g.id = v_g.id for update;
    update public.gatherings g
       set status = 'closed', updated_at = now()
     where g.id = v_g.id and g.status is distinct from 'closed';
    get diagnostics v_sensitive = row_count;
    v_host_closed := v_host_closed + 1;

    delete from public.card_contact where gathering_id = v_g.id;
    get diagnostics v_card_rows = row_count;
    v_sensitive := v_sensitive + v_card_rows;
    delete from public.card_allergy where gathering_id = v_g.id;
    get diagnostics v_card_rows = row_count;
    v_sensitive := v_sensitive + v_card_rows;

    update public.gathering_members
       set consent_contact = false,
           allergy_collect_consent = false,
           allergy_share_consent = false,
           contact_consented_at = null,
           allergy_collect_consented_at = null,
           allergy_share_consented_at = null
     where gathering_id = v_g.id;

    -- 초대 링크·토큰 무효화
    delete from public.gathering_invites where gathering_id = v_g.id;
    get diagnostics v_invites = row_count;

    -- 호스트 본인의 모임 카드·멤버십 정리
    delete from public.cards where gathering_id = v_g.id and owner_id = v_uid;
    get diagnostics v_card_rows = row_count;
    v_cards := v_cards + v_card_rows;
    delete from public.gathering_members where gathering_id = v_g.id and user_id = v_uid;
    get diagnostics v_card_rows = row_count;
    v_left := v_left + v_card_rows;

    perform public.tastecard_log_consent(v_g.id, v_uid, 'close', 'sensitive_purge', true, false, public.tastecard_consent_version());
  end loop;

  -- ③ 참석자인 모든 모임에서 탈퇴 — 모임 카드·민감정보·멤버십 삭제(멤버십 유지 안 함)
  for v_m in
    select m.gathering_id from public.gathering_members m
     where m.user_id = v_uid
     order by m.gathering_id
  loop
    perform 1 from public.gatherings g where g.id = v_m.gathering_id for update;
    delete from public.cards where gathering_id = v_m.gathering_id and owner_id = v_uid;
    get diagnostics v_card_rows = row_count;
    v_cards := v_cards + v_card_rows;
    -- 카드가 이미 없었어도 남아 있을 수 있는 민감정보 행을 명시적으로 지웁니다.
    delete from public.card_contact where gathering_id = v_m.gathering_id and owner_id = v_uid;
    delete from public.card_allergy where gathering_id = v_m.gathering_id and owner_id = v_uid;
    delete from public.gathering_members where gathering_id = v_m.gathering_id and user_id = v_uid;
    get diagnostics v_card_rows = row_count;
    v_left := v_left + v_card_rows;
  end loop;

  -- 어느 모임에도 속하지 않은 잔여 모임 카드·민감정보·강제퇴장 기록
  delete from public.cards where owner_id = v_uid;
  get diagnostics v_card_rows = row_count;
  v_cards := v_cards + v_card_rows;
  delete from public.card_contact where owner_id = v_uid;
  delete from public.card_allergy where owner_id = v_uid;
  delete from public.gathering_bans where user_id = v_uid or banned_by = v_uid;

  -- ④ v3 데이터
  delete from public.contact_group_members where owner_id = v_uid or followee_id = v_uid;
  delete from public.contact_groups where owner_id = v_uid;
  -- Stage 5.4.3(PO 승인): 개인 메모는 **내가 쓴 메모(owner_id = v_uid)만** 삭제합니다.
  --   타인(A)이 나(H)에게 쓴 비공개 개인 메모(A→H)는 타인의 소유 기록이므로 보존합니다
  --   (personal_notes.followee_id 의 auth.users FK CASCADE 를 뻔 뒤계만 남은 행 — §2-7).
  delete from public.personal_notes where owner_id = v_uid;
  delete from public.blocks where blocker_id = v_uid or blocked_id = v_uid;
  delete from public.follow_requests where requester_id = v_uid or target_id = v_uid; -- intros CASCADE
  delete from public.follows where follower_id = v_uid or followee_id = v_uid;       -- permissions CASCADE
  delete from public.account_recovery_codes where user_id = v_uid;
  delete from public.recovery_tickets where user_id = v_uid;
  -- Archive: 내 명함 스냅샷을 모두 지우고(상대 명함첩에 있던 사본, 상대 Archive 행은 purged 로 남김), 내가 보관한 사본도 지웁니다.
  update public.archive_entries a
     set card = null, handle = null, name_ko = null, name_en = null,
         card_updated_at = null, card_status = 'purged', updated_at = now()
   where a.subject_id = v_uid and a.card_status <> 'purged';
  delete from public.archive_entries a where a.owner_id = v_uid;
  delete from public.archive_consents c where c.user_id = v_uid;
  delete from public.profile_sensitive where user_id = v_uid;
  delete from public.profile_cards where user_id = v_uid;

  -- ⑤ Auth 세션·Refresh Token 폐기 (PGlite 등 auth.sessions 가 없는 테스트 환경에서는 건너뜀)
  if to_regclass('auth.sessions') is not null then
    execute 'delete from auth.sessions where user_id = $1' using v_uid;
    get diagnostics v_sessions = row_count;
  end if;
  if to_regclass('auth.refresh_tokens') is not null then
    execute 'delete from auth.refresh_tokens where user_id::text = $1' using v_uid::text;
    get diagnostics v_refresh = row_count;
  end if;

  -- ⑥ Auth 계정 행 삭제 — 이후 기존 JWT 는 모든 RPC 에서 거부되고,
  --    같은 이메일로 다시 가입하면 새 계정(새 uid)이 됩니다.
  delete from auth.users where id = v_uid;

  perform public.tastecard_v3_log_event('account_data_deleted', v_uid, v_uid,
    jsonb_build_object('gatheringsClosed', v_host_closed, 'gatheringsLeft', v_left,
                       'cardsDeleted', v_cards, 'sessionsRevoked', v_sessions,
                       'authAccountDeleted', true));

  return jsonb_build_object(
    'ok', true, 'deleted', true,
    'gatheringsClosed', v_host_closed,
    'gatheringsLeft', v_left,
    'cardsDeleted', v_cards,
    'sessionsRevoked', v_sessions,
    'refreshTokensRevoked', v_refresh,
    'authAccountDeleted', true
  );
end;
$$;

-- ============================================================
-- 6. RPC — 상대 프로필(두 가지 뷰) · 검색
-- ============================================================
/**
 * 상대 프로필. 짚희 계약의 두 뷰를 한 엔드포인트로 돌려줍니다.
 *   view='following'      : 취향 카드 + (권한이 있을 때만) contact/allergy + myNote/myGroups
 *   view='request_stage'  : 이름·핸들 + **요청 소개(수신자에게만)** + 출처 모임 (취향·민감 키 없음)
 *   view='minimal'        : userId·handle·displayName·relationship 만
 *   차단 관계이면 not_found 로 닫힙니다(없는 상대와 코드·문구·모양이 완전히 같음 — 차단 은닉).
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
  v_is_blocked boolean;
begin
  if p_user is null then
    raise exception '대상을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;

  -- 차단 여부를 먼저 답하지 않습니다: 같은 함수·같은 순서로 평가한 뒤 없거나 차단이면 같은 오류.
  v_is_blocked := public.tastecard_v3_blocked(v_uid, p_user);
  select * into v_profile from public.profile_cards c where c.user_id = p_user;
  if v_profile.user_id is null or v_is_blocked then
    -- Stage 3: 차단된 상대도 '없는 상대'와 **똑같은** 오류 코드·문구로 닫습니다(차단 사실 은닉).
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
        and (r.expires_at is null or r.expires_at > now())
      order by r.created_at desc limit 1;

    -- 만료된 대기 요청은 어느 쪽에도 임시 접근을 열지 않습니다 → minimal 로 내려갑니다.
    if v_req.id is null then
      return jsonb_build_object(
        'view', 'minimal',
        'userId', v_profile.user_id,
        'handle', v_profile.handle,
        'displayName', jsonb_build_object('ko', v_profile.name_ko, 'en', v_profile.name_en),
        'relationship', v_rel
      );
    end if;

    select * into v_intro from public.follow_request_intros i where i.request_id = v_req.id;
    if v_req.source_gathering_id is not null then
      select jsonb_build_object('id', g.id, 'title', g.title)
        into v_gathering from public.gatherings g where g.id = v_req.source_gathering_id;
    end if;

    -- 요청 "단계"의 명함·소개는 그 요청의 **수신자**에게만 실립니다.
    --   요청자에게는 상대의 이름·핸들까지(minimal 급)이고, 요청 상태만 덧붙입니다.
    if v_rel = 'pending_in' then
      return jsonb_build_object(
        'view', 'request_stage',
        'userId', v_profile.user_id,
        'handle', v_profile.handle,
        'displayName', jsonb_build_object('ko', v_profile.name_ko, 'en', v_profile.name_en),
        'relationship', v_rel,
        'requestId', v_req.id,
        'intro', case when v_intro.request_id is null then null else jsonb_build_object(
          'company', v_intro.company, 'title', v_intro.title, 'school', v_intro.school,
          'metContext', v_intro.met_context, 'intro', v_intro.intro, 'greeting', v_intro.greeting
        ) end,
        'sourceGathering', v_gathering
      );
    end if;

    return jsonb_build_object(
      'view', 'request_stage',
      'userId', v_profile.user_id,
      'handle', v_profile.handle,
      'displayName', jsonb_build_object('ko', v_profile.name_ko, 'en', v_profile.name_en),
      'relationship', v_rel,
      'requestId', v_req.id,
      'requestDirection', 'out',
      'requestExpiresAt', v_req.expires_at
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
 *   p_mode 'name'        : 이름 부분 일치. `searchable = true` 인 프로필만(2026-12-18 확정: 기본 true — 본인이 끄면 제외).
 *   p_mode 'both'        : 둘 다(기본 raw RPC 값은 'handle', 어댑터 기본은 'both').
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
  v_doc jsonb;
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

  -- 종결 요청은 소개·임시 공개·출처 모임 **키를 만들지 않습니다**(pending 에서만 존재).
  v_doc := jsonb_build_object(
    'id', v_req.id,
    'status', v_req.status,
    'requester', v_requester,
    'target', v_target,
    'createdAt', v_req.created_at,
    'expiresAt', v_req.expires_at,
    'respondedAt', v_req.responded_at
  );
  if v_req.status = 'pending' then
    if v_intro.request_id is not null then
      v_doc := v_doc || jsonb_build_object('intro', jsonb_build_object(
        'company', v_intro.company, 'title', v_intro.title, 'school', v_intro.school,
        'metContext', v_intro.met_context, 'intro', v_intro.intro, 'greeting', v_intro.greeting));
    end if;
    if v_gathering is not null then
      v_doc := v_doc || jsonb_build_object('sourceGathering', v_gathering);
    end if;
  end if;
  return v_doc;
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

/** 대기 요청이 만료됐으면 그 자리에서 종결(expired)합니다 — 종료된 요청이 승인·거절·취소되지 않도록
 *  승인·거절·취소·공개 범위 변경·재요청이 모두 이 헬퍼를 먼저 부릅니다.
 *  반환: true = 방금 만료 처리함(호출자는 이미 종결된 요청으로 취급).
 *  종결 시 임시 공개 회수·소개 삭제를 close_request 가 함께 합니다. */
create or replace function public.tastecard_v3_expire_request_if_due(p_request uuid)
returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_req public.follow_requests;
begin
  select * into v_req from public.follow_requests r where r.id = p_request for update;
  if v_req.id is null or v_req.status <> 'pending' then
    return false;
  end if;
  if v_req.expires_at is null or v_req.expires_at > now() then
    return false;
  end if;
  perform public.tastecard_v3_close_request(p_request, 'expired');
  return true;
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
  v_is_blocked boolean;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  -- 같은 두 사람의 관계 변경(차단·종료·Archive·요청)은 한 줄로 서게 합니다.
  perform public.tastecard_v3_lock_pair(v_uid, p_target);

  if p_target is null or p_target = v_uid then
    raise exception '자기 자신에게는 요청할 수 없습니다.' using errcode = '22023', hint = 'self_follow';
  end if;
  -- 없는 상대와 차단된 상대는 **같은 오류**로 답합니다(차단 사실 은닉). 두 경우 모두 같은 함수를 평가합니다.
  v_is_blocked := public.tastecard_v3_blocked(v_uid, p_target);
  if not exists (select 1 from public.profile_cards c where c.user_id = p_target) or v_is_blocked then
    raise exception '대상을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  -- 지연 만료: 이 쌍의 만료된 대기 요청을 먼저 종결합니다(유니크 인덱스·request_exists 와 관계 표시가 어긋나지 않도록).
  for v_req in
    select r.id from public.follow_requests r
     where r.status = 'pending'
       and ((r.requester_id = v_uid and r.target_id = p_target)
         or (r.requester_id = p_target and r.target_id = v_uid))
       and r.expires_at is not null and r.expires_at <= now()
     for update
  loop
    perform public.tastecard_v3_close_request(v_req.id, 'expired');
  end loop;
  if exists (select 1 from public.follows f where f.follower_id = v_uid and f.followee_id = p_target) then
    raise exception '이미 팔로우 중입니다.' using errcode = 'P0001', hint = 'already_following';
  end if;
  if exists (select 1 from public.follow_requests r
              where r.requester_id = v_uid and r.target_id = p_target and r.status = 'pending') then
    raise exception '이미 요청을 보냈습니다.' using errcode = 'P0001', hint = 'request_exists';
  end if;
  -- 거절 뒤 재요청 대기(Stage 4A 확정 기본 30일 — v3_settings.reject_retry_days, 0 = 끔).
  if public.tastecard_v3_reject_retry_days() > 0 and exists (
       select 1 from public.follow_requests r
        where r.requester_id = v_uid and r.target_id = p_target
          and r.status = 'rejected'
          and r.responded_at is not null
          and r.responded_at > now() - make_interval(days => public.tastecard_v3_reject_retry_days())
     ) then
    raise exception '거절된 요청입니다. 기간이 지난 뒤 다시 요청할 수 있습니다.'
      using errcode = '42501', hint = 'retry_later',
            detail = jsonb_build_object('retryDays', public.tastecard_v3_reject_retry_days())::text;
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
    requester_id, target_id, status, source_gathering_id, disclosure_contact, disclosure_allergy, expires_at
  ) values (
    v_uid, p_target, 'pending', p_source_gathering,
    coalesce(p_disclosure_contact, false), coalesce(p_disclosure_allergy, false),
    case when public.tastecard_v3_request_ttl_days() > 0
         then now() + make_interval(days => public.tastecard_v3_request_ttl_days())
         else null end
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
  if public.tastecard_v3_expire_request_if_due(p_request) then
    raise exception '만료된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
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
  -- 같은 두 사람의 관계 변경은 한 줄로 서게 합니다(Archive 생성·차단과 경쟁하지 않도록).
  perform public.tastecard_v3_lock_pair(v_uid, v_req.requester_id);
  if v_req.status <> 'pending' then
    raise exception '이미 처리된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if public.tastecard_v3_expire_request_if_due(p_request) then
    raise exception '만료된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  -- 차단 관계이면 'blocked' 를 따로 알리지 않고 권한 오류로 닫습니다(차단 사실 은닉).
  if public.tastecard_v3_blocked(v_uid, v_req.requester_id) then
    raise exception '요청을 처리할 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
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
  -- 관계가 다시 살아났으니 양쪽에 남아 있던 Archive 스냅샷은 지웁니다(최소 보관 — 새 명함을 쓰면 됨).
  -- 개인 메모·그룹은 별도 테이블이라 그대로 남습니다.
  delete from public.archive_entries a
   where (a.owner_id = v_uid and a.subject_id = v_req.requester_id)
      or (a.owner_id = v_req.requester_id and a.subject_id = v_uid);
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
  if public.tastecard_v3_expire_request_if_due(p_request) then
    raise exception '만료된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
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
  if public.tastecard_v3_expire_request_if_due(p_request) then
    raise exception '만료된 요청입니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  perform public.tastecard_v3_close_request(p_request, 'cancelled');
  perform public.tastecard_v3_log_event('request_cancelled', v_uid, v_req.target_id, '{}'::jsonb);
  return public.tastecard_v3_request_json(p_request) || jsonb_build_object('direction', 'out');
end;
$$;

/**
 * 대기 요청 만료 처리 — 만료된 요청은 임시 공개를 즉시 회수하고 소개를 지웁니다.
 * · 목록 조회가 먼저 한 번 불러(지연 만료) 주고, `pg_cron` 이 같은 함수를 주기적으로 돌립니다.
 * · 한 번에 p_limit 건까지만(잠금 경합 회피). 반환: {ok, expired}
 */
create or replace function public.tastecard_v3_expire_requests(p_limit int default 200)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_ids uuid[];
  v_n int := 0;
begin
  with due as (
    select r.id
      from public.follow_requests r
     where r.status = 'pending'
       and r.expires_at is not null
       and r.expires_at <= now()
     order by r.expires_at
     limit least(greatest(coalesce(p_limit, 200), 1), 1000)
     for update skip locked
  ), upd as (
    update public.follow_requests r
       set status = 'expired',
           responded_at = now(),
           disclosure_contact = false,
           disclosure_allergy = false
      from due
     where r.id = due.id
    returning r.id
  )
  select coalesce(array_agg(id), '{}'::uuid[]) into v_ids from upd;

  v_n := coalesce(array_length(v_ids, 1), 0);
  if v_n > 0 then
    delete from public.follow_request_intros i where i.request_id = any (v_ids);
  end if;
  return jsonb_build_object('ok', true, 'expired', v_n);
end;
$$;

/**
 * 받은/보낸 요청 목록. 차단 관계는 양방향 제외.
 * pending 이 아닌 요청은 상대 명함·소개가 실리지 않습니다(임시 접근 즉시 회수).
 * 만료된 대기 요청은 조회 전에 먼저 종결 처리합니다("expired" 로 보입니다).
 *
 * Stage 4A.1 — 보낸 요청(out)의 다섯 상태(pending·accepted·rejected·cancelled·expired)를
 * 모두 돌려주고, p_status 로 하나만 고를 수 있습니다. `counts` 에 상태별 건수를 함께 줍니다.
 * (상태 문자열은 계약·mock 과 같이 영국식 `cancelled` 입니다.)
 */
drop function if exists public.tastecard_v3_list_follow_requests(text, int, int);
create or replace function public.tastecard_v3_list_follow_requests(
  p_direction text default 'in',
  p_cursor int default 0,
  p_limit int default 20,
  p_status text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_dir text := lower(coalesce(p_direction, 'in'));
  v_cursor int := greatest(coalesce(p_cursor, 0), 0);
  v_limit int := least(greatest(coalesce(p_limit, 20), 1), 20);
  v_status text := nullif(lower(btrim(coalesce(p_status, ''))), '');
  v_items jsonb := '[]'::jsonb;
  v_total int := 0;
  v_counts jsonb := '{}'::jsonb;
  v_id uuid;
  v_doc jsonb;
begin
  if v_dir not in ('in','out') then
    raise exception '방향이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if v_status is not null and v_status not in ('pending','accepted','rejected','cancelled','expired') then
    raise exception '요청 상태가 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if v_cursor > 200 then
    raise exception '목록이 너무 깁니다. 조건을 좁혀 주세요.' using errcode = '22023', hint = 'cursor_too_far';
  end if;

  -- 지연 만료: 다음 조회부터는 expired 로 보입니다.
  perform public.tastecard_v3_expire_requests(200);

  -- 상태별 건수(필터 전) — 보낸/받은 요청 화면의 상태 탭에 그대로 쓸 수 있습니다.
  select coalesce(jsonb_object_agg(s.status, s.n), '{}'::jsonb)
    into v_counts
    from (
      select r.status, count(*)::int as n
        from public.follow_requests r
       where (case when v_dir = 'in' then r.target_id = v_uid else r.requester_id = v_uid end)
         and not public.tastecard_v3_blocked(r.requester_id, r.target_id)
       group by r.status
    ) s;

  select count(*) into v_total
    from public.follow_requests r
   where (case when v_dir = 'in' then r.target_id = v_uid else r.requester_id = v_uid end)
     and not public.tastecard_v3_blocked(r.requester_id, r.target_id)
     and (v_status is null or r.status = v_status);

  for v_id in
    select r.id
      from public.follow_requests r
     where (case when v_dir = 'in' then r.target_id = v_uid else r.requester_id = v_uid end)
       and not public.tastecard_v3_blocked(r.requester_id, r.target_id)
       and (v_status is null or r.status = v_status)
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
    'direction', v_dir,
    'status', v_status,
    'counts', v_counts
  );
end;
$$;

/**
 * 관계 종료 시 Archive 만들기 — **팔로우 삭제와 같은 트랜잭션**에서 호출합니다.
 *   · 상대(명함 소유자)의 사전 보존 동의가 없으면 명함을 **저장하지 않습니다**(card_status='not_consented').
 *   · 저장하는 것은 기본 명함 필드뿐 — 연락처·알레르기는 컬럼도 없습니다.
 *   · 차단 관계이면 아무것도 만들지 않습니다(차단이 이깁니다).
 *   · 반환: 'preserved' | 'not_consented' | 'skipped'
 */
create or replace function public.tastecard_v3_archive_from_relationship(
  p_owner uuid,
  p_subject uuid,
  p_reason text
)
returns text
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_consent public.archive_consents;
  v_card public.profile_cards;
  v_status text := 'not_consented';
  v_reason text := case when p_reason in ('unfollowed','follower_removed','profile_deleted')
                         then p_reason else 'unfollowed' end;
begin
  if p_owner is null or p_subject is null or p_owner = p_subject then
    return 'skipped';
  end if;
  if public.tastecard_v3_blocked(p_owner, p_subject) then
    return 'skipped';
  end if;

  -- 명함 주인의 동의 철회·명함 삭제와 같은 줄에 섭니다(잠금 순서: 쌍 잠금 → 명함 주인 잠금).
  perform public.tastecard_v3_lock_archive_subject(p_subject);

  select * into v_consent from public.archive_consents c where c.user_id = p_subject;

  if coalesce(v_consent.allow_archive, false) then
    select * into v_card from public.profile_cards c where c.user_id = p_subject;
    insert into public.archive_entries (
      owner_id, subject_id, reason, card, handle, name_ko, name_en, card_updated_at,
      card_status, status, consent_version, consent_confirmed_at, archived_at, updated_at
    ) values (
      p_owner, p_subject, v_reason,
      case when v_card.user_id is null then null else jsonb_build_object(
        'nameKo', v_card.name_ko, 'nameEn', v_card.name_en,
        'likes', to_jsonb(v_card.likes), 'avoids', to_jsonb(v_card.avoids),
        'notes', to_jsonb(v_card.notes), 'into', to_jsonb(v_card."into"),
        'regions', to_jsonb(v_card.regions), 'drinkPrefs', to_jsonb(v_card.drink_preferences),
        'noAlcohol', v_card.no_alcohol, 'role', v_card.role, 'theme', v_card.theme
      ) end,
      v_card.handle, v_card.name_ko, v_card.name_en, v_card.updated_at,
      case when v_card.user_id is null then 'not_consented' else 'preserved' end,
      'archived', v_consent.policy_version, v_consent.consented_at, now(), now()
    )
    on conflict (owner_id, subject_id) do update set
      reason = excluded.reason,
      card = excluded.card,
      handle = excluded.handle,
      name_ko = excluded.name_ko,
      name_en = excluded.name_en,
      card_updated_at = excluded.card_updated_at,
      card_status = excluded.card_status,
      status = 'archived',
      consent_version = excluded.consent_version,
      consent_confirmed_at = excluded.consent_confirmed_at,
      archived_at = now(),
      updated_at = now();
    v_status := case when v_card.user_id is null then 'not_consented' else 'preserved' end;
  else
    -- 동의가 없어도 "관계가 끝났다"는 사실과 내 메모·그룹은 남깁니다(상대 개인정보는 보관 안 함).
    insert into public.archive_entries (
      owner_id, subject_id, reason, card, handle, name_ko, name_en, card_updated_at,
      card_status, status, consent_version, consent_confirmed_at, archived_at, updated_at
    ) values (
      p_owner, p_subject, v_reason, null, null, null, null, null,
      'not_consented', 'archived', null, null, now(), now()
    )
    on conflict (owner_id, subject_id) do update set
      reason = excluded.reason, card = null, handle = null, name_ko = null, name_en = null,
      card_updated_at = null, card_status = 'not_consented', status = 'archived',
      updated_at = now();
  end if;

  return v_status;
end;
$$;

/** 팔로우 취소(내가 상대를) — 관계 종료와 **같은 트랜잭션**에서 내 Archive 에 마지막 명함을 보존합니다. */
create or replace function public.tastecard_v3_unfollow(p_target uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_n int := 0;
  v_archive text := 'skipped';
begin
  perform public.tastecard_v3_touch_user(v_uid);
  perform public.tastecard_v3_lock_pair(v_uid, p_target);

  delete from public.follows f where f.follower_id = v_uid and f.followee_id = p_target;
  get diagnostics v_n = row_count;
  if v_n > 0 then
    v_archive := public.tastecard_v3_archive_from_relationship(v_uid, p_target, 'unfollowed');
  end if;
  perform public.tastecard_v3_log_event('unfollowed', v_uid, p_target,
                                        jsonb_build_object('removed', v_n > 0, 'archive', v_archive));
  return jsonb_build_object('ok', true, 'removed', v_n > 0, 'archived', v_archive);
end;
$$;

/** 팔로워 제거(내 명함 접근 회수) — 그 사람이 나를 팔로우하는 관계만 끊고 내 Archive 에 보존합니다. */
create or replace function public.tastecard_v3_remove_follower(p_follower uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_n int := 0;
  v_archive text := 'skipped';
begin
  perform public.tastecard_v3_touch_user(v_uid);
  perform public.tastecard_v3_lock_pair(v_uid, p_follower);

  delete from public.follows f where f.follower_id = p_follower and f.followee_id = v_uid;
  get diagnostics v_n = row_count;
  if v_n > 0 then
    v_archive := public.tastecard_v3_archive_from_relationship(v_uid, p_follower, 'follower_removed');
  end if;
  perform public.tastecard_v3_log_event('follower_removed', v_uid, p_follower,
                                        jsonb_build_object('removed', v_n > 0, 'archive', v_archive));
  return jsonb_build_object('ok', true, 'removed', v_n > 0, 'archived', v_archive);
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
 * 차단 — **한 RPC = 한 트랜잭션**으로 서버가 아래를 모두 처리합니다(UI 선택 없음).
 *   ① 양방향 팔로우 종료(권한 행 CASCADE)
 *   ② 양쪽 Archive 에 저장된 상대방 명함 삭제
 *   ③ 대기 요청 취소 + 소개·임시 공개 권한 제거
 *   ④ 상호 검색·열람·팔로우 요청 차단(다른 RPC 가 blocks 를 보고 닫힘)
 *   ⑤ 차단 알림 미발송 — 상대가 읽을 수 있는 어떤 행도 만들지 않음(감사 로그는 내부 전용)
 *   · 내가 쓴 개인 메모·그룹은 지우지 않습니다(소유자 데이터). 목록·상세에서는 숨기고,
 *     차단 확인 정책 확정 전까지 보존하는 안전 기본값입니다.
 *     차단 중 notes.get(조회)과 notes.remove(삭제)는 내 데이터라 계속 동작하고,
 *     notes.save·saveNoteWithGroups·set_groups_for_person·set_group_members 등 저장 계열은
 *     can_note 가 차단을 보고 false 를 돌려줘 not_followed 로 막힙니다(기존 값은 보존).
 *   · 같은 두 사람의 관계 변경과 겹치지 않게 당사자 쌍 잠금을 잡습니다.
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
  v_follows int := 0;
  v_requests int := 0;
  v_archives int := 0;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  if p_target is null or p_target = v_uid then
    raise exception '자기 자신은 차단할 수 없습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if not exists (select 1 from auth.users u where u.id = p_target) then
    raise exception '대상을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;

  perform public.tastecard_v3_lock_pair(v_uid, p_target);

  insert into public.blocks (blocker_id, blocked_id) values (v_uid, p_target)
  on conflict (blocker_id, blocked_id) do nothing;

  -- ① 양방향 팔로우 종료
  delete from public.follows f
   where (f.follower_id = v_uid and f.followee_id = p_target)
      or (f.follower_id = p_target and f.followee_id = v_uid);
  get diagnostics v_follows = row_count;

  -- ② 양쪽 Archive 에서 상대방 명함 삭제(내 쪽·상대 쪽 모두)
  delete from public.archive_entries a
   where (a.owner_id = v_uid and a.subject_id = p_target)
      or (a.owner_id = p_target and a.subject_id = v_uid);
  get diagnostics v_archives = row_count;

  -- ③ 대기 요청 취소 + 임시 공개·소개 제거
  for v_req in
    select r.id from public.follow_requests r
     where r.status = 'pending'
       and ((r.requester_id = v_uid and r.target_id = p_target)
         or (r.requester_id = p_target and r.target_id = v_uid))
  loop
    perform public.tastecard_v3_close_request(v_req.id, 'cancelled');
    v_requests := v_requests + 1;
  end loop;

  perform public.tastecard_v3_log_event('blocked', v_uid, p_target, jsonb_build_object(
    'endedFollows', v_follows, 'cancelledRequests', v_requests, 'removedArchives', v_archives,
    'notified', false, 'noteRetention', 'kept'));

  return jsonb_build_object(
    'ok', true, 'blocked', true,
    'endedFollows', v_follows,
    'cancelledRequests', v_requests,
    'removedArchives', v_archives,
    'notified', false,
    -- Stage 4A.2 모임 내 차단 정책 — 어댑터·UI·테스트가 같은 문자열로 확인합니다(host.flags.gatheringBlockPolicy 와 동일).
    'gatheringPolicy', 'hide_cards'
  );
end;
$$;

/**
 * 차단 해제 — 차단 행만 지웁니다.
 * · 이전 팔로우 관계·Archive·요청은 **자동 복구하지 않습니다**(다시 요청·승인이 필요).
 * · 차단 중에 쌓인 상대의 메모는 내 것이므로 그대로 둡니다(정책 확정 전).
 */
create or replace function public.tastecard_v3_unblock_user(p_target uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_n int := 0;
begin
  perform public.tastecard_v3_lock_pair(v_uid, p_target);
  delete from public.blocks b where b.blocker_id = v_uid and b.blocked_id = p_target;
  get diagnostics v_n = row_count;
  perform public.tastecard_v3_log_event('unblocked', v_uid, p_target, jsonb_build_object('removed', v_n > 0));
  return jsonb_build_object('ok', true, 'blocked', false, 'removed', v_n > 0, 'restored', false);
end;
$$;

/** 차단 목록 — 내가 차단한 사람만(비공개). 상대에게는 알리지 않습니다. */
create or replace function public.tastecard_v3_list_blocks(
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
  v_limit int := least(greatest(coalesce(p_limit, 20), 1), 50);
  v_total int := 0;
  v_items jsonb;
begin
  select count(*) into v_total from public.blocks b where b.blocker_id = v_uid;

  select coalesce(jsonb_agg(item order by ord), '[]'::jsonb)
    into v_items
    from (
      select jsonb_build_object(
               'userId', b.blocked_id,
               'handle', c.handle,
               'displayName', jsonb_build_object('ko', c.name_ko, 'en', c.name_en),
               'blockedAt', b.created_at
             ) as item,
             row_number() over (order by b.created_at desc, b.blocked_id) as ord
        from public.blocks b
        left join public.profile_cards c on c.user_id = b.blocked_id
       where b.blocker_id = v_uid
       order by b.created_at desc, b.blocked_id
       offset v_cursor limit v_limit
    ) s;

  return jsonb_build_object(
    'items', v_items,
    'nextCursor', case when v_cursor + v_limit < v_total then v_cursor + v_limit else null end,
    'total', v_total
  );
end;
$$;

-- ============================================================
-- 6c. RPC — Archive (보존 동의 · 목록 · 상세 · 삭제)
--     정책: Unfollow/Remove follower 로 관계가 끝나면 마지막 기본 명함을 보존.
--           단, 명함 소유자의 **사전 보존 동의**가 있을 때만 값을 저장합니다(기본 닫힘).
--           연락처·알레르기는 저장 자체를 하지 않습니다. 개인 메모·그룹은 별도 테이블이라 그대로 남습니다.
-- ============================================================
/** 내 보존 동의 상태 — 화면 안내문의 초기값. */
create or replace function public.tastecard_v3_archive_consent_state()
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_row public.archive_consents;
begin
  select * into v_row from public.archive_consents a where a.user_id = v_uid;
  return jsonb_build_object(
    'allowArchive', coalesce(v_row.allow_archive, false),
    'policyVersion', public.tastecard_v3_archive_policy_version(),
    'storedVersion', v_row.policy_version,
    'consentedAt', v_row.consented_at,
    'revokedAt', v_row.revoked_at,
    'reconsentRequired', (v_row.user_id is not null and v_row.policy_version is not null
                          and v_row.policy_version <> public.tastecard_v3_archive_policy_version())
  );
end;
$$;

/**
 * 보존 동의/철회 — 명함 소유자의 결정입니다.
 *   · 켜기: 문구 버전을 확인해야 저장됩니다(policyVersion 불일치 → policy_version_mismatch).
 *   · 끄기: 그 순간까지 보존된 **내 명함 스냅샷을 모두 삭제**합니다(행은 "동의 철회"로 남김).
 *   · 재동의해도 이미 지운 스냅샷은 되살아나지 않습니다(다시 팔로우→종료해야 생김).
 */
create or replace function public.tastecard_v3_set_archive_consent(
  p_allow boolean default false,
  p_policy_version text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_current text := public.tastecard_v3_archive_policy_version();
  v_ack text := nullif(btrim(coalesce(p_policy_version, '')), '');
  v_allow boolean := coalesce(p_allow, false);
  v_purged int := 0;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  -- 이 사용자의 명함을 보관하는 Archive 생성과 직렬화 — 동시에 만들어지는 스냅샷까지 파기합니다.
  perform public.tastecard_v3_lock_archive_subject(v_uid);

  if v_ack is not null and v_ack <> v_current then
    raise exception '안내 문구가 바뀌었습니다. 새 문구를 확인해 주세요.'
      using errcode = '22023', hint = 'policy_version_mismatch',
            detail = jsonb_build_object('currentVersion', v_current, 'sentVersion', v_ack,
                                        'reconsentRequired', true)::text;
  end if;
  if v_allow and v_ack is null then
    raise exception '보존 안내를 확인해야 동의할 수 있습니다.'
      using errcode = '22023', hint = 'policy_version_required',
            detail = jsonb_build_object('currentVersion', v_current)::text;
  end if;

  insert into public.archive_consents (user_id, allow_archive, policy_version, consented_at, revoked_at, updated_at)
  values (v_uid, v_allow, v_current,
          case when v_allow then now() else null end,
          case when v_allow then null else now() end,
          now())
  on conflict (user_id) do update set
    allow_archive = excluded.allow_archive,
    policy_version = excluded.policy_version,
    consented_at = case when excluded.allow_archive then now() else public.archive_consents.consented_at end,
    revoked_at = case when excluded.allow_archive then null else now() end,
    updated_at = now();

  if not v_allow then
    update public.archive_entries a
       set card = null, handle = null, name_ko = null, name_en = null,
           card_updated_at = null, card_status = 'revoked', updated_at = now()
     where a.subject_id = v_uid and a.card_status <> 'revoked';
    get diagnostics v_purged = row_count;
  end if;

  perform public.tastecard_v3_log_event(
    case when v_allow then 'archive_consent_on' else 'archive_consent_off' end,
    v_uid, v_uid,
    jsonb_build_object('policyVersion', v_current, 'purgedSnapshots', v_purged)
  );

  return jsonb_build_object(
    'ok', true,
    'allowArchive', v_allow,
    'policyVersion', v_current,
    'purgedSnapshots', v_purged
  );
end;
$$;

/**
 * Archive 목록 — 내가 보관 중인 사람들(소유자만).
 *   · 관계가 끝난 시점의 마지막 기본 명함 + 마지막 업데이트 날짜 + "업데이트 중단" 표시.
 *   · 내 메모·그룹은 지금 값(계속 수정 가능)을 함께 보여 줍니다.
 *   · 차단한 상대는 제외(양방향), 동의 철회/삭제된 스냅샷은 값 없이 표시합니다.
 *   · 검색은 보존된 명함 필드와 **내 메모·내 그룹 이름**만 봅니다.
 */
create or replace function public.tastecard_v3_list_archive(
  p_query text default null,
  p_group_ids uuid[] default null,
  p_sort text default 'recent',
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
  v_sort text := lower(coalesce(p_sort, 'recent'));
  v_cursor int := greatest(coalesce(p_cursor, 0), 0);
  v_limit int := least(greatest(coalesce(p_limit, 20), 1), 50);
  v_groups uuid[] := coalesce(p_group_ids, '{}'::uuid[]);
  v_items jsonb;
  v_total int := 0;
begin
  if v_sort not in ('recent','name','archived') then
    raise exception '정렬 방식이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if v_cursor > 500 then
    raise exception '목록이 너무 깁니다. 조건을 좁혀 주세요.' using errcode = '22023', hint = 'cursor_too_far';
  end if;

  select count(*) into v_total
    from public.archive_entries a
    left join public.personal_notes n on n.owner_id = v_uid and n.followee_id = a.subject_id
   where a.owner_id = v_uid and a.status = 'archived'
     and not public.tastecard_v3_blocked(v_uid, a.subject_id)
     and (cardinality(v_groups) = 0 or (
           select count(distinct m.group_id) from public.contact_group_members m
            where m.owner_id = v_uid and m.followee_id = a.subject_id
              and m.group_id = any (v_groups)
         ) = cardinality(v_groups))
     and (v_q = ''
          or position(v_q in public.tastecard_v3_norm(coalesce(a.name_ko, ''))) > 0
          or position(v_q in public.tastecard_v3_norm(coalesce(a.name_en, ''))) > 0
          or position(v_q in public.tastecard_v3_norm(coalesce(a.handle, ''))) > 0
          or position(v_q in public.tastecard_v3_norm(coalesce(n.note, ''))) > 0
          or exists (select 1 from public.contact_group_members m2
                       join public.contact_groups g2 on g2.id = m2.group_id
                      where m2.owner_id = v_uid and m2.followee_id = a.subject_id
                        and position(v_q in public.tastecard_v3_norm(g2.name)) > 0));

  select coalesce(jsonb_agg(item order by ord), '[]'::jsonb)
    into v_items
    from (
      select jsonb_build_object(
               'userId', a.subject_id,
               'handle', a.handle,
               'displayName', case when a.card_status = 'preserved'
                                   then jsonb_build_object('ko', a.name_ko, 'en', a.name_en)
                                   else null end,
               'card', a.card,
               'cardStatus', a.card_status,
               'archivedAt', a.archived_at,
               'lastUpdatedAt', a.card_updated_at,
               'updatedAt', a.card_updated_at,
               'frozen', true,
               'reason', a.reason,
               'consentVersion', a.consent_version,
               'note', n.note,
               'groups', coalesce((
                 select jsonb_agg(jsonb_build_object('id', g.id, 'name', g.name) order by g.sort, g.created_at)
                   from public.contact_groups g
                   join public.contact_group_members m3 on m3.group_id = g.id
                  where g.owner_id = v_uid and m3.followee_id = a.subject_id), '[]'::jsonb)
             ) as item,
             row_number() over (
               order by case when v_sort = 'name' then a.name_ko else null end asc nulls last,
                        case when v_sort = 'archived' then a.archived_at else null end desc nulls last,
                        case when v_sort = 'recent' then a.card_updated_at else null end desc nulls last,
                        a.archived_at desc
             ) as ord
        from public.archive_entries a
        left join public.personal_notes n on n.owner_id = v_uid and n.followee_id = a.subject_id
       where a.owner_id = v_uid and a.status = 'archived'
         and not public.tastecard_v3_blocked(v_uid, a.subject_id)
         and (cardinality(v_groups) = 0 or (
               select count(distinct m.group_id) from public.contact_group_members m
                where m.owner_id = v_uid and m.followee_id = a.subject_id
                  and m.group_id = any (v_groups)
             ) = cardinality(v_groups))
         and (v_q = ''
              or position(v_q in public.tastecard_v3_norm(coalesce(a.name_ko, ''))) > 0
              or position(v_q in public.tastecard_v3_norm(coalesce(a.name_en, ''))) > 0
              or position(v_q in public.tastecard_v3_norm(coalesce(a.handle, ''))) > 0
              or position(v_q in public.tastecard_v3_norm(coalesce(n.note, ''))) > 0
              or exists (select 1 from public.contact_group_members m2
                           join public.contact_groups g2 on g2.id = m2.group_id
                          where m2.owner_id = v_uid and m2.followee_id = a.subject_id
                            and position(v_q in public.tastecard_v3_norm(g2.name)) > 0))
       order by case when v_sort = 'name' then a.name_ko else null end asc nulls last,
                case when v_sort = 'archived' then a.archived_at else null end desc nulls last,
                case when v_sort = 'recent' then a.card_updated_at else null end desc nulls last,
                a.archived_at desc
       offset v_cursor limit v_limit
    ) s;

  return jsonb_build_object(
    'items', v_items,
    'nextCursor', case when v_cursor + v_limit < v_total then v_cursor + v_limit else null end,
    'total', v_total
  );
end;
$$;

/** Archive 상세 — 보존된 명함 한 장 + 내 메모·그룹. 차단 상대는 not_found 로 닫힙니다. */
create or replace function public.tastecard_v3_get_archive(p_subject uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_row public.archive_entries;
  v_note text;
  v_groups jsonb := '[]'::jsonb;
begin
  if p_subject is null then
    raise exception '보관된 명함을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  select * into v_row from public.archive_entries a
   where a.owner_id = v_uid and a.subject_id = p_subject and a.status = 'archived';
  if v_row.id is null or public.tastecard_v3_blocked(v_uid, p_subject) then
    raise exception '보관된 명함을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;

  select n.note into v_note from public.personal_notes n
   where n.owner_id = v_uid and n.followee_id = p_subject;
  select coalesce(jsonb_agg(jsonb_build_object('id', g.id, 'name', g.name) order by g.sort, g.created_at), '[]'::jsonb)
    into v_groups
    from public.contact_groups g
    join public.contact_group_members m on m.group_id = g.id
   where g.owner_id = v_uid and m.followee_id = p_subject;

  return jsonb_build_object(
    'userId', v_row.subject_id,
    'handle', v_row.handle,
    'displayName', case when v_row.card_status = 'preserved'
                        then jsonb_build_object('ko', v_row.name_ko, 'en', v_row.name_en) else null end,
    'card', v_row.card,
    'cardStatus', v_row.card_status,
    'archivedAt', v_row.archived_at,
    'lastUpdatedAt', v_row.card_updated_at,
    'updatedAt', v_row.card_updated_at,
    'frozen', true,
    'reason', v_row.reason,
    'consentVersion', v_row.consent_version,
    'note', v_note,
    'groups', v_groups,
    'liveRelationship', public.tastecard_v3_relationship(v_uid, p_subject)
  );
end;
$$;

/** 내 Archive 에서 한 사람치 보관을 지웁니다(내 사본 삭제 — 되돌릴 수 없음). 확인 필요. */
create or replace function public.tastecard_v3_delete_archive(p_subject uuid, p_confirm boolean default false)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_n int := 0;
begin
  if p_confirm is not true then
    raise exception '삭제하려면 확인이 필요합니다.' using errcode = '22023', hint = 'confirm_required';
  end if;
  delete from public.archive_entries a where a.owner_id = v_uid and a.subject_id = p_subject;
  get diagnostics v_n = row_count;
  perform public.tastecard_v3_log_event('archive_deleted', v_uid, p_subject, jsonb_build_object('removed', v_n > 0));
  return jsonb_build_object('ok', true, 'removed', v_n > 0);
end;
$$;

-- ============================================================
-- 6d. RPC — 개인 메모 · 그룹 (Phase 3)
--     둘 다 **내 것**이고 소유자만 읽고 씁니다. 상대는 권한도 알 수 없습니다.
--     대상 검증: 지금 팔로우 중·내 팔로워·내 Archive 에 있는 사람만(그 외 not_followed).
-- ============================================================
/** 메모·그룹을 쓸 수 있는 상대인가 — 지금 팔로우 중이거나 내 Archive 에 있는 사람(차단 제외). */
create or replace function public.tastecard_v3_can_note(p_uid uuid, p_other uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select case
    when p_uid is null or p_other is null or p_uid = p_other then false
    when public.tastecard_v3_blocked(p_uid, p_other) then false
    else exists (select 1 from public.follows f
                  where (f.follower_id = p_uid and f.followee_id = p_other)
                     or (f.follower_id = p_other and f.followee_id = p_uid))
      or exists (select 1 from public.archive_entries a
                  where a.owner_id = p_uid and a.subject_id = p_other and a.status = 'archived')
  end
$$;

/** 메모·그룹을 쓸 수 있는 상대인지 — 아니면 예외(not_followed). */
create or replace function public.tastecard_v3_assert_note_target(p_uid uuid, p_other uuid)
returns void
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
begin
  if p_other is null or p_other = p_uid then
    raise exception '대상을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if not public.tastecard_v3_can_note(p_uid, p_other) then
    raise exception '팔로우 관계가 없습니다.' using errcode = '42501', hint = 'not_followed';
  end if;
end;
$$;

create or replace function public.tastecard_v3_get_note(p_user uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_row public.personal_notes;
begin
  select * into v_row from public.personal_notes n where n.owner_id = v_uid and n.followee_id = p_user;
  return jsonb_build_object(
    'userId', p_user,
    'note', v_row.note,
    'updatedAt', v_row.updated_at
  );
end;
$$;

create or replace function public.tastecard_v3_save_note(p_user uuid, p_note text default '')
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_note text := public.tastecard_v3_clean_text(p_note, 1000);
  v_row public.personal_notes;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  perform public.tastecard_v3_assert_note_target(v_uid, p_user);
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:note', 300, interval '1 hour');

  if v_note = '' then
    delete from public.personal_notes n where n.owner_id = v_uid and n.followee_id = p_user;
    return jsonb_build_object('userId', p_user, 'note', null, 'updatedAt', null);
  end if;

  insert into public.personal_notes (owner_id, followee_id, note, updated_at)
  values (v_uid, p_user, v_note, now())
  on conflict (owner_id, followee_id) do update set note = excluded.note, updated_at = now()
  returning * into v_row;

  return jsonb_build_object('userId', v_row.followee_id, 'note', v_row.note, 'updatedAt', v_row.updated_at);
end;
$$;

create or replace function public.tastecard_v3_remove_note(p_user uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_n int := 0;
begin
  delete from public.personal_notes n where n.owner_id = v_uid and n.followee_id = p_user;
  get diagnostics v_n = row_count;
  return jsonb_build_object('ok', true, 'removed', v_n > 0);
end;
$$;

/**
 * 개인 기록(비공개 보관 메모·그룹) 범위 — 지금 Following·Followers·Archive 로 관리할 수 없는 상대.
 *   · 차단 관계(내가 차단했든 상대가 차단했든) 포함.
 *   · 차단 해제 직후처럼 관계가 끝나 can_note 가 아닌 상대(비팔로우) 포함 — 기존에 내가 쓴 메모·그룹을
 *     계속 조회·삭제할 수 있게 하기 위함(2026-12-18 사용자 검수 반영).
 *   · 내가 쓴 메모·내 그룹 소속은 소유자 데이터이므로 조회·삭제를 허용합니다.
 */
create or replace function public.tastecard_v3_private_record_scope(p_uid uuid, p_other uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select p_uid is not null and p_other is not null and p_uid <> p_other
     and not public.tastecard_v3_can_note(p_uid, p_other)
$$;

/**
 * 비공개 개인 기록 — **차단된 상대 또는 관계 종료 후 비팔로우 상태**의 상대에 대해 내가 쓴 메모·그룹 소속.
 *   · 내 것(owner_id = 나)만 봅니다. 상대가 나에 대해 쓴 기록은 보이지 않습니다.
 *   · 메모만 있는 사람, 그룹 소속만 있는 사람(메모 없음) 모두 한 줄로 돌려줍니다.
 *   · `note` 는 메모가 없으면 null, `groups` 는 내가 그 사람을 넣어 둔 내 그룹 이름 목록입니다.
 *     (그룹 하나만 빼는 것은 `remove_private_group`, 메모·그룹 전부는 `remove_private_record`)
 */
create or replace function public.tastecard_v3_list_private_records()
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_items jsonb;
begin
  with note_rows as (
    select n.followee_id as user_id, n.note as note, n.updated_at as note_updated_at
      from public.personal_notes n
     where n.owner_id = v_uid
       and coalesce(n.note, '') <> ''
  ),
  group_rows as (
    select distinct m.followee_id as user_id
      from public.contact_group_members m
     where m.owner_id = v_uid
  ),
  people as (
    select coalesce(n.user_id, g.user_id) as user_id, n.note, n.note_updated_at
      from note_rows n
      full outer join group_rows g on g.user_id = n.user_id
  ),
  scoped as (
    select p.user_id, p.note, p.note_updated_at
      from people p
     where public.tastecard_v3_private_record_scope(v_uid, p.user_id)
  )
  select coalesce(jsonb_agg(
           jsonb_build_object(
             'userId', s.user_id,
             'note', s.note,
             'updatedAt', s.note_updated_at,
             'groups', coalesce((
               select jsonb_agg(jsonb_build_object('id', g.id, 'name', g.name) order by g.sort, g.created_at)
                 from public.contact_groups g
                 join public.contact_group_members m on m.group_id = g.id
                where g.owner_id = v_uid and m.followee_id = s.user_id), '[]'::jsonb)
           )
           order by s.note_updated_at desc nulls last, s.user_id
         ), '[]'::jsonb)
    into v_items
    from scoped s;
  return jsonb_build_object('items', v_items, 'total', jsonb_array_length(v_items));
end;
$$;

/**
 * 비공개 개인 기록 삭제 — 차단되었거나 관계가 끝난(비팔로우) 상대에 대해 내가 쓴 메모와 내 그룹 소속을 지웁니다(내 것만).
 *   · 지금 Following·Followers·Archive 로 관리 중인 상대(can_note=true)는 일반 경로로 정리하도록 `not_blocked` 로 거절합니다.
 *   · 상대에 대한 내 기록만 지우고, 상대가 나에 대해 쓴 기록은 건드리지 못합니다.
 */
create or replace function public.tastecard_v3_remove_private_record(p_user uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_notes int := 0;
  v_members int := 0;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  if p_user is null or p_user = v_uid then
    raise exception '대상을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if not public.tastecard_v3_private_record_scope(v_uid, p_user) then
    raise exception '지금 Following·Archive 에서 관리 중인 상대입니다. 그 화면에서 메모·그룹을 정리해 주세요.'
      using errcode = '22023', hint = 'not_blocked';
  end if;

  delete from public.personal_notes n where n.owner_id = v_uid and n.followee_id = p_user;
  get diagnostics v_notes = row_count;
  delete from public.contact_group_members m where m.owner_id = v_uid and m.followee_id = p_user;
  get diagnostics v_members = row_count;

  perform public.tastecard_v3_log_event('private_record_removed', v_uid, p_user,
                                        jsonb_build_object('notes', v_notes, 'groupMemberships', v_members));
  return jsonb_build_object('ok', true, 'removed', (v_notes + v_members) > 0,
                            'notesRemoved', v_notes, 'groupMembershipsRemoved', v_members);
end;
$$;

/** 비공개 개인 기록에서 내 그룹 하나만 빼기 — 내 그룹 소속 한 행만 삭제합니다(내 그룹·내 소속만). */
create or replace function public.tastecard_v3_remove_private_group(p_user uuid, p_group uuid)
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
  if p_user is null or p_user = v_uid or p_group is null then
    raise exception '대상을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if not public.tastecard_v3_private_record_scope(v_uid, p_user) then
    raise exception '지금 Following·Archive 에서 관리 중인 상대입니다. 그 화면에서 메모·그룹을 정리해 주세요.'
      using errcode = '22023', hint = 'not_blocked';
  end if;
  if not exists (select 1 from public.contact_groups g where g.id = p_group and g.owner_id = v_uid) then
    raise exception '그룹을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;

  delete from public.contact_group_members m
   where m.owner_id = v_uid and m.followee_id = p_user and m.group_id = p_group;
  get diagnostics v_n = row_count;
  perform public.tastecard_v3_log_event('private_record_group_removed', v_uid, p_user,
                                        jsonb_build_object('group', p_group, 'removed', v_n > 0));
  return jsonb_build_object('ok', true, 'removed', v_n > 0, 'groupMembershipsRemoved', v_n);
end;
$$;

/** 내 그룹 목록 — 인원 수 포함(멤버 id 는 기본으로 내보내지 않음). */
create or replace function public.tastecard_v3_list_groups()
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_items jsonb;
begin
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', g.id, 'name', g.name, 'sort', g.sort, 'createdAt', g.created_at,
           'memberCount', (select count(*) from public.contact_group_members m where m.group_id = g.id)
         ) order by g.sort, g.created_at), '[]'::jsonb)
    into v_items
    from public.contact_groups g
   where g.owner_id = v_uid;
  return jsonb_build_object('items', v_items, 'total', jsonb_array_length(v_items));
end;
$$;

create or replace function public.tastecard_v3_group_json(p_group uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_g public.contact_groups;
begin
  select * into v_g from public.contact_groups g where g.id = p_group;
  if v_g.id is null then
    return null;
  end if;
  return jsonb_build_object(
    'id', v_g.id, 'name', v_g.name, 'sort', v_g.sort, 'createdAt', v_g.created_at,
    'memberCount', (select count(*) from public.contact_group_members m where m.group_id = v_g.id)
  );
end;
$$;

create or replace function public.tastecard_v3_create_group(p_name text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_name text := public.tastecard_v3_clean_text(p_name, 30);
  v_id uuid;
  v_count int := 0;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  if v_name = '' then
    raise exception '그룹 이름을 입력해 주세요.' using errcode = '22023', hint = 'invalid_input';
  end if;
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:group', 120, interval '1 hour');

  select count(*) into v_count from public.contact_groups g where g.owner_id = v_uid;
  if v_count >= 50 then
    raise exception '그룹은 50개까지 만들 수 있습니다.' using errcode = '22023', hint = 'group_limit';
  end if;
  if exists (select 1 from public.contact_groups g where g.owner_id = v_uid and lower(g.name) = lower(v_name)) then
    raise exception '같은 이름의 그룹이 있습니다.' using errcode = '22023', hint = 'group_exists';
  end if;

  insert into public.contact_groups (owner_id, name, sort)
  values (v_uid, v_name, v_count)
  returning id into v_id;

  return jsonb_build_object('ok', true, 'group', public.tastecard_v3_group_json(v_id));
end;
$$;

create or replace function public.tastecard_v3_rename_group(p_group uuid, p_name text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_name text := public.tastecard_v3_clean_text(p_name, 30);
  v_row public.contact_groups;
begin
  select * into v_row from public.contact_groups g where g.id = p_group and g.owner_id = v_uid for update;
  if v_row.id is null then
    raise exception '그룹을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if v_name = '' then
    raise exception '그룹 이름을 입력해 주세요.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if exists (select 1 from public.contact_groups g
              where g.owner_id = v_uid and g.id <> p_group and lower(g.name) = lower(v_name)) then
    raise exception '같은 이름의 그룹이 있습니다.' using errcode = '22023', hint = 'group_exists';
  end if;
  update public.contact_groups g set name = v_name where g.id = p_group;
  return jsonb_build_object('ok', true, 'group', public.tastecard_v3_group_json(p_group));
end;
$$;

create or replace function public.tastecard_v3_remove_group(p_group uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_n int := 0;
begin
  delete from public.contact_groups g where g.id = p_group and g.owner_id = v_uid;
  get diagnostics v_n = row_count;
  if v_n = 0 then
    raise exception '그룹을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  return jsonb_build_object('ok', true, 'removed', true);
end;
$$;

/**
 * 그룹 구성원 전체 교체 — 원자적(한 트랜잭션).
 *   · 그룹 소유자만, 각 대상은 "지금 팔로우 중이거나 내 Archive 에 있는 사람"만.
 *   · 한 명이라도 검증에 실패하면 **아무 것도 바뀌지 않습니다**.
 */
create or replace function public.tastecard_v3_set_group_members(p_group uuid, p_user_ids uuid[] default '{}'::uuid[])
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_ids uuid[] := coalesce(p_user_ids, '{}'::uuid[]);
  v_id uuid;
  v_bad uuid;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  if not exists (select 1 from public.contact_groups g where g.id = p_group and g.owner_id = v_uid for update) then
    raise exception '그룹을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;
  if cardinality(v_ids) > 500 then
    raise exception '한 그룹의 인원이 너무 많습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;

  for v_id in select distinct unnest(v_ids) loop
    if not public.tastecard_v3_can_note(v_uid, v_id) then
      v_bad := v_id;
      raise exception '그룹에 넣을 수 없는 사람이 있습니다.' using errcode = '42501', hint = 'not_followed',
            detail = jsonb_build_object('userId', v_bad)::text;
    end if;
  end loop;

  delete from public.contact_group_members m where m.group_id = p_group;
  insert into public.contact_group_members (group_id, followee_id, owner_id)
  select p_group, x, v_uid from (select distinct unnest(v_ids) as x) s;

  return jsonb_build_object('ok', true, 'group', public.tastecard_v3_group_json(p_group));
end;
$$;

/**
 * 한 사람의 그룹 소속만 교체 — 여러 그룹을 동시에 편집할 때 잃어버린 갱신(lost update)을 막는 delta 방식.
 *   · 내 그룹 id 만 허용(남의 그룹 id → permission_denied).
 *   · 이 사람의 기존 소속만 지우고 다시 넣습니다. 다른 사람 소속은 건드리지 않습니다.
 */
create or replace function public.tastecard_v3_set_groups_for_person(p_user uuid, p_group_ids uuid[] default '{}'::uuid[])
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_ids uuid[] := coalesce(p_group_ids, '{}'::uuid[]);
  v_hit int := 0;
  v_groups jsonb := '[]'::jsonb;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  perform public.tastecard_v3_assert_note_target(v_uid, p_user);

  select count(*) into v_hit from public.contact_groups g
   where g.id = any (v_ids) and g.owner_id = v_uid;
  if v_hit <> cardinality(v_ids) then
    raise exception '그룹을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;

  delete from public.contact_group_members m where m.owner_id = v_uid and m.followee_id = p_user;
  insert into public.contact_group_members (group_id, followee_id, owner_id)
  select x, p_user, v_uid from (select distinct unnest(v_ids) as x) s;

  select coalesce(jsonb_agg(jsonb_build_object('id', g.id, 'name', g.name) order by g.sort, g.created_at), '[]'::jsonb)
    into v_groups
    from public.contact_groups g
    join public.contact_group_members m on m.group_id = g.id
   where g.owner_id = v_uid and m.followee_id = p_user;

  return jsonb_build_object('ok', true, 'userId', p_user, 'groups', v_groups);
end;
$$;

/**
 * 메모 + 그룹을 **한 트랜잭션으로** 저장 — 화면이 둘을 같이 저장할 때 중간 실패 상태를 만들지 않습니다.
 *   p_note 가 null 이면 메모는 건드리지 않고, p_group_ids 가 null 이면 그룹은 건드리지 않습니다.
 */
create or replace function public.tastecard_v3_save_note_and_groups(
  p_user uuid,
  p_note text default null,
  p_group_ids uuid[] default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_note jsonb;
  v_groups jsonb;
  v_note_text text;
  v_ids uuid[];
  v_hit int := 0;
begin
  perform public.tastecard_v3_touch_user(v_uid);
  perform public.tastecard_v3_assert_note_target(v_uid, p_user);
  perform public.tastecard_v3_rate_check('user:' || v_uid::text, 'rl:note', 300, interval '1 hour');

  if p_note is not null then
    v_note_text := public.tastecard_v3_clean_text(p_note, 1000);
    if v_note_text = '' then
      delete from public.personal_notes n where n.owner_id = v_uid and n.followee_id = p_user;
    else
      insert into public.personal_notes (owner_id, followee_id, note, updated_at)
      values (v_uid, p_user, v_note_text, now())
      on conflict (owner_id, followee_id) do update set note = excluded.note, updated_at = now();
    end if;
  end if;

  if p_group_ids is not null then
    v_ids := coalesce(p_group_ids, '{}'::uuid[]);
    select count(*) into v_hit from public.contact_groups g
     where g.id = any (v_ids) and g.owner_id = v_uid;
    if v_hit <> cardinality(v_ids) then
      raise exception '그룹을 찾을 수 없습니다.' using errcode = '42501', hint = 'permission_denied';
    end if;
    delete from public.contact_group_members m where m.owner_id = v_uid and m.followee_id = p_user;
    insert into public.contact_group_members (group_id, followee_id, owner_id)
    select x, p_user, v_uid from (select distinct unnest(v_ids) as x) s;
  end if;

  select jsonb_build_object('userId', p_user, 'note', n.note, 'updatedAt', n.updated_at) into v_note
    from public.personal_notes n where n.owner_id = v_uid and n.followee_id = p_user;
  if v_note is null then
    v_note := jsonb_build_object('userId', p_user, 'note', null, 'updatedAt', null);
  end if;

  select coalesce(jsonb_agg(jsonb_build_object('id', g.id, 'name', g.name) order by g.sort, g.created_at), '[]'::jsonb)
    into v_groups
    from public.contact_groups g
    join public.contact_group_members m on m.group_id = g.id
   where g.owner_id = v_uid and m.followee_id = p_user;

  return jsonb_build_object('ok', true, 'note', v_note, 'groups', v_groups);
end;
$$;

/** 이름 검색 노출 선택 — 2026-12-18 확정: 기본 허용(opt-out). 본인이 끌 때 `p_enabled=false`.
 *  선택할 때마다 searchable_explicit=true 로 기록합니다(다음 정책 변경 때도 이 선택을 유지하기 위함).
 *  문구 버전을 보내면 현재 버전과 대조합니다. */
create or replace function public.tastecard_v3_set_searchable(
  p_enabled boolean default false,
  p_policy_version text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_current text := public.tastecard_v3_policy_version();
  v_ack text := nullif(btrim(coalesce(p_policy_version, '')), '');
begin
  perform public.tastecard_v3_touch_user(v_uid);
  if v_ack is not null and v_ack <> v_current then
    raise exception '안내 문구가 바뀌었습니다. 새 문구를 확인해 주세요.'
      using errcode = '22023', hint = 'policy_version_mismatch',
            detail = jsonb_build_object('currentVersion', v_current, 'sentVersion', v_ack)::text;
  end if;
  if not exists (select 1 from public.profile_cards c where c.user_id = v_uid) then
    raise exception '먼저 내 명함을 만들어 주세요.' using errcode = 'P0001', hint = 'profile_required';
  end if;

  update public.profile_cards c
     set searchable = coalesce(p_enabled, false),
         searchable_explicit = true
   where c.user_id = v_uid;
  perform public.tastecard_v3_log_event(
    case when coalesce(p_enabled, false) then 'searchable_on' else 'searchable_off' end,
    v_uid, v_uid, jsonb_build_object('policyVersion', v_current, 'ack', v_ack is not null));

  return jsonb_build_object(
    'ok', true,
    'searchable', coalesce(p_enabled, false),
    'policy', public.tastecard_v3_search_policy()
  );
end;
$$;

-- ============================================================
-- 6e. RPC — 모임 목록 (v2.4 에 없던 목록 API)
-- ============================================================
/**
 * 내 모임 목록 — 참여 중인 모임 + 역할·인원·마지막 활동.
 * 읽기 전용(v2.4 테이블 변경 없음). 차단한 사람이 방장이어도 모임 카드·멤버십은 그대로 둡니다(정책 유지).
 */
create or replace function public.tastecard_v3_list_gatherings(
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
  v_uid uuid := public.tastecard_v3_require_uid();
  v_cursor int := greatest(coalesce(p_cursor, 0), 0);
  v_limit int := least(greatest(coalesce(p_limit, 20), 1), 50);
  v_total int := 0;
  v_items jsonb;
begin
  select count(*) into v_total
    from public.gathering_members m
    join public.gatherings g on g.id = m.gathering_id
   where m.user_id = v_uid;

  select coalesce(jsonb_agg(item order by ord), '[]'::jsonb)
    into v_items
    from (
      select jsonb_build_object(
               'id', g.id,
               'slug', g.slug,
               'title', g.title,
               'status', g.status,
               'role', m.role,
               'date', g.date,
               'dateTbd', g.date_tbd,
               'description', g.description,
               'memberCount', (select count(*) from public.gathering_members m2 where m2.gathering_id = g.id),
               'createdAt', g.created_at,
               'expiresAt', g.expires_at,
               'lastActivityAt', greatest(
                 g.updated_at,
                 -- Stage 4A.2: 차단 당사자(양방향)의 카드 갱신 시각은 이 모임의 마지막 활동에 반영하지 않습니다
                 -- (차단 상대의 활동 간접 노출 방지. 멤버 참여 시각·모임 갱신 시각은 그대로).
                 coalesce((select max(c.updated_at) from public.cards c
                            where c.gathering_id = g.id
                              and not public.tastecard_v3_blocked(v_uid, c.owner_id)), g.updated_at),
                 coalesce((select max(m3.joined_at) from public.gathering_members m3 where m3.gathering_id = g.id), g.updated_at)
               )
             ) as item,
             row_number() over (order by g.updated_at desc, g.created_at desc) as ord
        from public.gathering_members m
        join public.gatherings g on g.id = m.gathering_id
       where m.user_id = v_uid
       order by g.updated_at desc, g.created_at desc
       offset v_cursor limit v_limit
    ) s;

  return jsonb_build_object(
    'items', v_items,
    'nextCursor', case when v_cursor + v_limit < v_total then v_cursor + v_limit else null end,
    'total', v_total
  );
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
alter table public.archive_consents       enable row level security;
alter table public.archive_entries        enable row level security;

-- profile_cards: 본인 또는 내가 팔로우하는 사람(취향 카드는 팔로워에게 공개)
-- Stage 5.4.3: 모든 v3 SELECT 정책에 (select public.tastecard_v3_session_alive()) 를 둡니다.
--   → 로그아웃(세션 삭제) 뒤 exp 전까지 남은 access JWT 의 직접 REST SELECT 도 0행.
--   → 문장당 1회 평가(auth.sessions PK 조회) · 익명 세션은 auth.sessions 행이 있어 통과.
drop policy if exists profile_cards_select on public.profile_cards;
create policy profile_cards_select on public.profile_cards
  for select to authenticated
  using (
    (select public.tastecard_v3_session_alive())
    and (
      user_id = auth.uid()
      or exists (
        select 1 from public.follows f
         where f.follower_id = auth.uid() and f.followee_id = profile_cards.user_id
           and not public.tastecard_v3_blocked(auth.uid(), profile_cards.user_id)
      )
    )
  );

-- profile_sensitive: **본인만**. 상대용 정책을 만들지 않는 것이 핵심.
drop policy if exists profile_sensitive_select on public.profile_sensitive;
create policy profile_sensitive_select on public.profile_sensitive
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and user_id = auth.uid());

drop policy if exists follows_select on public.follows;
create policy follows_select on public.follows
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (follower_id = auth.uid() or followee_id = auth.uid()));

drop policy if exists follow_permissions_select on public.follow_permissions;
create policy follow_permissions_select on public.follow_permissions
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (follower_id = auth.uid() or followee_id = auth.uid()));

drop policy if exists follow_requests_select on public.follow_requests;
create policy follow_requests_select on public.follow_requests
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (requester_id = auth.uid() or target_id = auth.uid()));

drop policy if exists follow_request_intros_select on public.follow_request_intros;
create policy follow_request_intros_select on public.follow_request_intros
  for select to authenticated
  using (
    (select public.tastecard_v3_session_alive())
    and exists (
      select 1 from public.follow_requests r
       where r.id = follow_request_intros.request_id
         and (r.requester_id = auth.uid() or r.target_id = auth.uid())
    )
  );

drop policy if exists personal_notes_select on public.personal_notes;
create policy personal_notes_select on public.personal_notes
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (owner_id = auth.uid()));

drop policy if exists contact_groups_select on public.contact_groups;
create policy contact_groups_select on public.contact_groups
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (owner_id = auth.uid()));

drop policy if exists contact_group_members_select on public.contact_group_members;
create policy contact_group_members_select on public.contact_group_members
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (owner_id = auth.uid()));

drop policy if exists blocks_select on public.blocks;
create policy blocks_select on public.blocks
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (blocker_id = auth.uid()));

-- Archive: **소유자만** 열람. 상대(명함 주인)도 내 Archive 를 볼 수 없습니다.
drop policy if exists archive_entries_select on public.archive_entries;
create policy archive_entries_select on public.archive_entries
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (owner_id = auth.uid()));

drop policy if exists archive_consents_select on public.archive_consents;
create policy archive_consents_select on public.archive_consents
  for select to authenticated
  using ((select public.tastecard_v3_session_alive()) and (user_id = auth.uid()));

-- Stage 5.4.3 — v2.4 테이블 정책 2개에도 세션 생존 확인을 더합니다.
--   (cards·card_contact·card_allergy·gathering_bans·gathering_invites 는 HELPER(§11d-2 · tastecard_is_host)
--    가 세션을 확인하므로 따로 쓰지 않습니다. cards_view 는 security_invoker 라 cards 정책을 탑니다.)
do $$
begin
  if exists (select 1 from pg_policies where schemaname='public' and tablename='gatherings' and policyname='members can read their gatherings') then
    execute $p$alter policy "members can read their gatherings" on public.gatherings
      using (
        (select public.tastecard_v3_session_alive())
        and exists (
          select 1 from public.gathering_members m
           where m.gathering_id = gatherings.id and m.user_id = auth.uid()
        )
      )$p$;
  end if;
  if exists (select 1 from pg_policies where schemaname='public' and tablename='gathering_members' and policyname='members and hosts can read membership') then
    execute $p$alter policy "members and hosts can read membership" on public.gathering_members
      using (
        (select public.tastecard_v3_session_alive())
        and (user_id = auth.uid() or public.tastecard_is_host(gathering_members.gathering_id))
      )$p$;
  end if;
end $$;

-- network_events·account_recovery_codes·recovery_tickets·v3_settings: 정책 없음 = 아무도 못 읽음
--   (service_role·SECURITY DEFINER 만 접근)

-- 테이블 권한: 읽기는 authenticated 만(anon 은 v3 데이터를 볼 수 없음). 쓰기 권한은 주지 않습니다.
revoke all on public.profile_cards, public.profile_sensitive, public.follows,
              public.follow_permissions, public.follow_requests, public.follow_request_intros,
              public.personal_notes, public.contact_groups, public.contact_group_members,
              public.blocks, public.network_events, public.account_recovery_codes,
              public.recovery_tickets, public.v3_settings,
              public.archive_consents, public.archive_entries
  from public, anon, authenticated;

grant select on public.profile_cards, public.follows, public.follow_permissions,
                public.follow_requests, public.follow_request_intros, public.personal_notes,
                public.contact_groups, public.contact_group_members, public.blocks,
                public.archive_consents, public.archive_entries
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
       'tastecard_v3_has_network_data',
       -- Stage 3
       'tastecard_v3_policy_version', 'tastecard_v3_archive_policy_version',
       'tastecard_v3_search_policy', 'tastecard_v3_request_ttl_days',
       'tastecard_v3_reject_retry_days',
       -- Stage 4A.1
       'tastecard_v3_default_searchable', 'tastecard_v3_request_history_days',
       'tastecard_v3_expire_request_if_due', 'tastecard_v3_private_record_scope',
       'tastecard_v3_pair_key', 'tastecard_v3_lock_pair', 'tastecard_v3_lock_archive_subject',
       'tastecard_v3_archive_from_relationship', 'tastecard_v3_can_note',
       'tastecard_v3_assert_note_target', 'tastecard_v3_group_json',
       -- Stage 5.4.1
       'tastecard_v3_follow_request_signal',
       -- Stage 5.4.2
       'tastecard_v3_clean_description', 'tastecard_v3_gatherings_normalize'
     )
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
  end loop;

  -- 9-a2. RLS 정책이 직접 호출하는 헬퍼 — authenticated 실행이 필요합니다.
  execute 'revoke all on function public.tastecard_v3_blocked(uuid, uuid) from public, anon';
  execute 'grant execute on function public.tastecard_v3_blocked(uuid, uuid) to authenticated';
  -- Stage 5.4.1 — §11d-1 에서 정의되므로(재실행 시 존재) 있을 때만 조정합니다.
  if to_regprocedure('public.tastecard_v3_session_alive()') is not null then
    execute 'revoke all on function public.tastecard_v3_session_alive() from public, anon';
    execute 'grant execute on function public.tastecard_v3_session_alive() to authenticated';
  end if;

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
       'tastecard_v3_block_user', 'tastecard_v3_unblock_user',
       -- Stage 3
       'tastecard_v3_list_blocks',
       'tastecard_v3_archive_consent_state', 'tastecard_v3_set_archive_consent',
       'tastecard_v3_list_archive', 'tastecard_v3_get_archive', 'tastecard_v3_delete_archive',
       'tastecard_v3_get_note', 'tastecard_v3_save_note', 'tastecard_v3_remove_note',
       'tastecard_v3_list_private_records', 'tastecard_v3_remove_private_record',
       'tastecard_v3_remove_private_group',
       'tastecard_v3_list_groups', 'tastecard_v3_create_group', 'tastecard_v3_rename_group',
       'tastecard_v3_remove_group', 'tastecard_v3_set_group_members',
       'tastecard_v3_set_groups_for_person', 'tastecard_v3_save_note_and_groups',
       'tastecard_v3_set_searchable', 'tastecard_v3_list_gatherings',
       -- Stage 5.4.1
       'tastecard_v3_get_gathering_roster',
       -- Stage 5.4.2
       'tastecard_v3_update_gathering_details'
     )
  loop
    execute format('revoke all on function %s from public, anon', f.sig);
    execute format('grant execute on function %s to authenticated', f.sig);
  end loop;

  -- 9-b2. 운영·정리 함수: service_role 만(지연 만료는 RPC 내부에서 definer 로 호출됨)
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public' and p.proname in (
       'tastecard_v3_expire_requests', 'tastecard_v3_prune_private_data'
     )
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
    execute format('grant execute on function %s to service_role', f.sig);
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
       'tastecard_v3_has_network_data',
       'tastecard_v3_policy_version', 'tastecard_v3_archive_policy_version',
       'tastecard_v3_search_policy', 'tastecard_v3_request_ttl_days',
       'tastecard_v3_reject_retry_days',
       'tastecard_v3_default_searchable', 'tastecard_v3_request_history_days',
       'tastecard_v3_expire_request_if_due', 'tastecard_v3_private_record_scope',
       'tastecard_v3_pair_key', 'tastecard_v3_lock_pair', 'tastecard_v3_lock_archive_subject',
       'tastecard_v3_archive_from_relationship', 'tastecard_v3_can_note',
       'tastecard_v3_assert_note_target', 'tastecard_v3_group_json',
       -- Stage 5.4.1
       'tastecard_v3_follow_request_signal',
       -- Stage 5.4.2
       'tastecard_v3_clean_description', 'tastecard_v3_gatherings_normalize'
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
       'tastecard_v3_block_user', 'tastecard_v3_unblock_user',
       'tastecard_v3_list_blocks',
       'tastecard_v3_archive_consent_state', 'tastecard_v3_set_archive_consent',
       'tastecard_v3_list_archive', 'tastecard_v3_get_archive', 'tastecard_v3_delete_archive',
       'tastecard_v3_get_note', 'tastecard_v3_save_note', 'tastecard_v3_remove_note',
       'tastecard_v3_list_private_records', 'tastecard_v3_remove_private_record',
       'tastecard_v3_remove_private_group',
       'tastecard_v3_list_groups', 'tastecard_v3_create_group', 'tastecard_v3_rename_group',
       'tastecard_v3_remove_group', 'tastecard_v3_set_group_members',
       'tastecard_v3_set_groups_for_person', 'tastecard_v3_save_note_and_groups',
       'tastecard_v3_set_searchable', 'tastecard_v3_list_gatherings',
       -- Stage 5.4.1
       'tastecard_v3_get_gathering_roster',
       -- Stage 5.4.2
       'tastecard_v3_update_gathering_details'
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
      or exists (select 1 from public.blocks b where b.blocker_id = p_user or b.blocked_id = p_user)
      or exists (select 1 from public.archive_entries a where a.owner_id = p_user or a.subject_id = p_user)
      or exists (select 1 from public.archive_consents c where c.user_id = p_user);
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
-- 11b. Archive 경쟁 조건 최후 방어 — 차단 관계에서는 Archive 행을 만들지 않습니다.
--      (정상 경로는 당사자 쌍 잠금으로 이미 직렬화되지만, 잠금을 빠져나온 경로도 막습니다.)
-- ============================================================
create or replace function public.tastecard_v3_archive_block_guard()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  -- INSERT 에서는 쌍 잠금을 먼저 잡습니다. "차단 진행 중(미커밋)에 들어온 INSERT" 는
  -- MVCC 스냅샷으로 차단 행을 보지 못하므로, 잠금으로 차단 트랜잭션이 끝날 때까지 기다린 뒤
  -- 아래 EXISTS 를 다시 평가해야 차단이 이깁니다. (UPDATE 는 동의 철회·파기 경로라 쌍 잠금을 잡지 않음)
  if tg_op = 'INSERT' then
    perform public.tastecard_v3_lock_pair(new.owner_id, new.subject_id);
  end if;
  if exists (
    select 1 from public.blocks b
     where (b.blocker_id = new.owner_id and b.blocked_id = new.subject_id)
        or (b.blocker_id = new.subject_id and b.blocked_id = new.owner_id)
  ) then
    return null;   -- 조용히 버립니다(차단이 이깁니다 — 상대에게 오류로도 알리지 않음).
  end if;
  return new;
end;
$$;

drop trigger if exists archive_entries_block_guard on public.archive_entries;
create trigger archive_entries_block_guard
  before insert or update on public.archive_entries
  for each row execute function public.tastecard_v3_archive_block_guard();

-- ============================================================
-- 11c. 개인정보 정리 — 만료 요청·끝난 요청의 소개·요청 이력·복구 티켓·복원된 Archive 스냅샷
--      pg_cron 이 service_role 로 주기 실행합니다(migrations/v3.0/README.md).
--      기본값은 "남길 것을 최소로"입니다. p_dry_run=true 면 세기만 합니다.
--      · 종결 요청 이력 보관 기간은 v3_settings.follow_request_history_days (0 = 삭제 안 함).
-- ============================================================
create or replace function public.tastecard_v3_prune_private_data(
  p_dry_run boolean default true,
  p_audit_days int default 180
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_dry boolean := coalesce(p_dry_run, true);
  v_intros int := 0;
  v_tickets int := 0;
  v_events int := 0;
  v_restored int := 0;
  v_expired int := 0;
  v_history_days int := public.tastecard_v3_request_history_days();
  v_old_requests int := 0;
  v_terminal_disclosures int := 0;
begin
  -- 1) 끝난(또는 만료된) 요청의 소개 행 — 종결 즉시 지우는 것이 기본이지만 잔여분을 쓿어냅니다.
  select count(*) into v_intros
    from public.follow_request_intros i
    join public.follow_requests r on r.id = i.request_id
   where r.status <> 'pending';

  -- 2) 사용·만료된 복구 티켓(해시만 있어도 남길 이유 없음, 30일)
  select count(*) into v_tickets
    from public.recovery_tickets t
   where (t.used_at is not null or t.expires_at < now() - interval '30 days');

  -- 3) 감사·rate 로그(개인정보 0건이지만 보관 기간을 둡니다)
  select count(*) into v_events
    from public.network_events e
   where e.at < now() - make_interval(days => greatest(coalesce(p_audit_days, 180), 30));

  -- 4) 관계가 되살아난(restored) Archive 행의 스냅샷 — 최소 보관
  select count(*) into v_restored
    from public.archive_entries a
   where a.status = 'restored' and a.card is not null;

  -- 5) 만료된 대기 요청
  select count(*) into v_expired
    from public.follow_requests r
   where r.status = 'pending' and r.expires_at is not null and r.expires_at <= now();

  -- 6) 종결된 지 오래된 요청 이력 — 보관 일수(follow_request_history_days)를 넘긴 행(0 이하는 삭제 안 함)
  if v_history_days > 0 then
    select count(*) into v_old_requests
      from public.follow_requests r
     where r.status <> 'pending'
       and coalesce(r.responded_at, r.created_at) < now() - make_interval(days => greatest(v_history_days, 1));
  end if;

  -- 7) 종결 요청에 남은 임시 공개 플래그 — 방어적 확인(모든 종결 경로는 close_request 로 즉시 회수합니다).
  --    보관 기간(90일) 안에 남은 이력 행에도 임시 공개는 남기지 않습니다(종료 즉시 회수 정책).
  select count(*) into v_terminal_disclosures
    from public.follow_requests r
   where r.status <> 'pending'
     and (r.disclosure_contact or r.disclosure_allergy);

  if v_dry then
    return jsonb_build_object('ok', true, 'dry_run', true,
      'terminalRequestIntros', v_intros, 'staleRecoveryTickets', v_tickets,
      'oldAuditEvents', v_events, 'restoredArchiveCards', v_restored, 'expiredPendingRequests', v_expired,
      'oldTerminalRequests', v_old_requests, 'requestHistoryDays', v_history_days,
      'terminalRequestDisclosures', v_terminal_disclosures);
  end if;

  delete from public.follow_request_intros i
   using public.follow_requests r
   where r.id = i.request_id and r.status <> 'pending';
  update public.follow_requests r
     set disclosure_contact = false, disclosure_allergy = false
   where r.status <> 'pending'
     and (r.disclosure_contact or r.disclosure_allergy);
  delete from public.recovery_tickets t
   where t.used_at is not null or t.expires_at < now() - interval '30 days';
  delete from public.network_events e
   where e.at < now() - make_interval(days => greatest(coalesce(p_audit_days, 180), 30));
  update public.archive_entries a
     set card = null, handle = null, name_ko = null, name_en = null,
         card_updated_at = null, card_status = 'purged', updated_at = now()
   where a.status = 'restored' and a.card is not null;
  if v_history_days > 0 then
    delete from public.follow_requests r
     where r.status <> 'pending'
       and coalesce(r.responded_at, r.created_at) < now() - make_interval(days => greatest(v_history_days, 1));
  end if;
  perform public.tastecard_v3_expire_requests(1000);

  return jsonb_build_object('ok', true, 'dry_run', false,
    'terminalRequestIntros', v_intros, 'staleRecoveryTickets', v_tickets,
    'oldAuditEvents', v_events, 'restoredArchiveCards', v_restored, 'expiredPendingRequests', v_expired,
    'oldTerminalRequests', v_old_requests, 'requestHistoryDays', v_history_days,
    'terminalRequestDisclosures', v_terminal_disclosures);
end;
$$;

revoke all on function public.tastecard_v3_prune_private_data(boolean, int) from public, anon, authenticated;
grant execute on function public.tastecard_v3_prune_private_data(boolean, int) to service_role;
revoke all on function public.tastecard_v3_archive_block_guard() from public, anon, authenticated;

-- ============================================================
-- 11d. Realtime — Stage 5.4.1 Private Broadcast 최소 신호 (테이블 publication 0개)
--      · Stage 5.4 실서버 검증: Supabase Realtime 의 postgres_changes 는 INSERT/UPDATE 만
--        RLS 로 행을 거릅니다. DELETE 이벤트는 RLS 필터 없이 모든 구독자(익명 세션·anon key 포함)
--        에게 old_record 와 함께 전달됩니다(follows · follow_permissions · blocks 는 관계/차단 노출).
--      · Stage 5.4 에서 위험 5개 테이블을 publication 에서 제외하고 follow_requests 1개만 남겼으나,
--        Stage 5.4.1(PO 승인)에서 **원본 테이블 직접 구독을 완전히 없앱니다** — v3 테이블은
--        supabase_realtime publication 에 넣지 않습니다(v_keep 없음 · 기존 프로젝트는 제거).
--        · cards 는 v2.4 기존 발행(v2.4 모임방 실시간)이었으나, Stage 5.4.3(PO 승인)에서 **v3 프로젝트의
--          supabase_realtime publication 에서도 제거**합니다(publication 0개).
--          · 이유: postgres_changes DELETE 는 RLS 필터 없이 인증된 모든 구독자에게 카드 {id} 를 보냅니다.
--          · 영향: v3 앱은 postgres_changes 를 쓰지 않으므로(§11d-1 Private Broadcast) 영향 0.
--            같은 DB 를 v2.4 앱으로도 쓰는 경우 v2.4 모임방 카드 실시간 갱신만 멈춥니다
--            (카드 저장·조회 등 v2.4 기능은 그대로). 복원은 아래 rollback draft 참조.
--      · v3 앱의 실시간 용도는 "follow_requests 가 바뀌었다"는 신호 하나뿐입니다.
--        → follow_requests AFTER INSERT/UPDATE/DELETE 트리거가 realtime.send(...) 로
--          payload {"kind":"follow_request_changed"} · event 'signal' · topic 'session:<sid>' · private=true
--          신호만 보냅니다(관계·id·카드 데이터 0 — realtime.send 가 붙이는 임의 UUID 'id' 는 데이터 아님).
--          알림 대상: INSERT → target_id / UPDATE → target_id + requester_id / DELETE → OLD 의 둘.
--          Stage 5.5: 대상 사용자의 살아 있는 auth.sessions 행마다 'session:<sid>' 로 하나씩 보냅니다.
--        → 수신 권한은 realtime.messages RLS select 정책이 강제합니다:
--          topic = 'session:' || JWT.session_id 이고 session_alive 인 authenticated 만 읽을 수 있습니다
--          (private 채널 → Realtime 이 realtime.authorize 로 SELECT 정책을 평가).
--          익명·타인·다른 세션·session_id 없는 토큰은 신호 자체를 받지 못합니다.
--        → 기존 연결 철회: 신호에 개인정보가 없고, 채널 topic 은 본인 세션 하나뿐입니다. 로그아웃 시
--          클라이언트가 채널을 해지(removeChannel) + Realtime 토큰 비움(supabase-js SIGNED_OUT 처리)이고,
--          세션 행이 지워지면 트리거가 그 세션으로 보내지 않으며, 채널 재가입(새 JWT 검증)도 거부됩니다.
--          보조 방어: 클라이언트는 신호 수신 시 tastecard_v3_session_alive() 확인 후 false 면 해지합니다.
--      · profile_sensitive(연락처·알레르기)·archive_consents·v3_settings 등은 발행하지 않습니다.
--      · 로컬 PGlite·일반 PostgreSQL 에는 supabase_realtime publication·realtime 스키마가 없을 수 있어
--        존재할 때만 동작합니다(재실행 멱등).
-- ============================================================
do $$
declare
  v_keep text[] := array[]::text[];
  v_removed text[] := array['follow_requests', 'follows', 'follow_permissions', 'profile_cards', 'blocks', 'archive_entries', 'cards'];
  v_table text;
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    foreach v_table in array v_keep loop
      if not exists (
        select 1 from pg_publication_tables
         where pubname = 'supabase_realtime'
           and schemaname = 'public'
           and tablename = v_table
      ) then
        execute format('alter publication supabase_realtime add table public.%I', v_table);
      end if;
      begin
        execute format('alter table public.%I replica identity full', v_table);
      exception when others then
        raise notice 'replica identity 설정을 건너뜁니다(%): %', v_table, sqlerrm;
      end;
    end loop;
    foreach v_table in array v_removed loop
      if exists (
        select 1 from pg_publication_tables
         where pubname = 'supabase_realtime'
           and schemaname = 'public'
           and tablename = v_table
      ) then
        execute format('alter publication supabase_realtime drop table public.%I', v_table);
      end if;
      begin
        execute format('alter table public.%I replica identity default', v_table);
      exception when others then
        raise notice 'replica identity 초기화를 건너뜁니다(%): %', v_table, sqlerrm;
      end;
    end loop;
  else
    raise notice 'supabase_realtime publication 이 없어 v3 Realtime 등록을 건너뜁니다.';
  end if;
exception when others then
  raise notice 'v3 Realtime 등록을 건너뜁니다: %', sqlerrm;
end $$;

-- ------------------------------------------------------------
-- 11d-1. Stage 5.5 — 세션별 Private Broadcast 최소 신호 (follow_requests → realtime.send)
--   · Stage 5.4.1 은 사용자별 topic 'user:<uid>' 로 보냈으나, 이미 열린 채널은 로그아웃 뒤에도
--     (JWT exp 전까지) 그대로 남아 있어 신호가 수신될 수 있었습니다.
--   · Stage 5.5(PO 확정 ②): **세션별 private topic 'session:<sid>'** 로 보냅니다.
--       - 발송 대상: 그 사용자의 **살아 있는 auth.sessions 행**마다 하나씩(sid = auth.sessions.id).
--         (not_after 가 지난 세션은 제외 · 로그아웃으로 행이 지워진 세션에는 보내지 않음)
--       - 수신 권한(realtime.messages SELECT 정책): topic = 'session:' || JWT.session_id 이고
--         tastecard_v3_session_alive() 일 때만 → 다른 세션·타인·익명·session_id 없는 토큰은 join 거부.
--       - 로그아웃(세션 행 삭제) 뒤에는 트리거가 그 세션 topic 으로 보내지 않으므로
--         채널을 고의로 유지한 변조 클라이언트에도 **신규 신호가 가지 않습니다**.
--         (세션 삭제와 같은 순간 이미 보내진 1건의 지연 전달은 클라이언트 보조 방어 — 수신 시
--          tastecard_v3_session_alive() 확인 후 false 면 removeChannel — 가 막습니다.)
--   · 이 함수는 내부 트리거 전용입니다(authenticated/anon 실행 권한 없음 · §9-a).
--   · realtime.send 가 없는 로컬 DB(PGlite)에서는 호출 시 예외를 조용히 넘깁니다.
--   · auth.sessions.not_after 는 실제 GoTrue 스키마에만 있는 컬럼이라(테스트 하네스 호환)
--     to_jsonb(s) 로 읽습니다.
-- ------------------------------------------------------------
create or replace function public.tastecard_v3_follow_request_signal()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_payload jsonb := jsonb_build_object('kind', 'follow_request_changed');
  v_target uuid;
  v_requester uuid;
  v_uid uuid;
  v_sid uuid;
begin
  if tg_op = 'INSERT' then
    v_target := new.target_id;
    v_requester := null;
  elsif tg_op = 'UPDATE' then
    v_target := new.target_id;
    v_requester := new.requester_id;
  else
    v_target := old.target_id;
    v_requester := old.requester_id;
  end if;
  begin
    for v_uid in
      select distinct u from unnest(array[v_target, v_requester]) as u where u is not null
    loop
      for v_sid in
        select s.id from auth.sessions s
         where s.user_id = v_uid
           and coalesce((to_jsonb(s) ->> 'not_after')::timestamptz, 'infinity'::timestamptz) > now()
      loop
        perform realtime.send(v_payload, 'signal', 'session:' || v_sid::text, true);
      end loop;
    end loop;
  exception when others then
    raise notice 'follow_request signal skipped: %', sqlerrm;
  end;
  return null;
end;
$$;

revoke all on function public.tastecard_v3_follow_request_signal() from public, anon, authenticated;

-- 수신 정책 보조 — "지금 이 JWT 의 세션이 아직 살아 있는가"(로그아웃·세션 종료 뒤에는 private 채널 join 거부).
--   · 정의는 §1-1b (Stage 5.4.3 에서 RPC 관문·RLS 정책에서도 쓰므로 앞쪽으로 옮겼습니다). 같은 함수 그대로입니다.
--   · realtime.authorize 가 authenticated 역할로 정책을 평가하므로 authenticated 실행 권한이 필요합니다.
--   · 남의 세션 존재 여부는 알려주지 않습니다(auth.uid() 본인 것만 확인).

do $$
begin
  if exists (
    select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'realtime' and p.proname = 'send'
  ) then
    execute 'drop trigger if exists tastecard_v3_follow_request_signal_trg on public.follow_requests';
    execute 'create trigger tastecard_v3_follow_request_signal_trg after insert or update or delete on public.follow_requests for each row execute function public.tastecard_v3_follow_request_signal()';
  else
    raise notice 'realtime.send 가 없어 follow_requests 신호 트리거를 건너뜁니다.';
  end if;
end $$;

do $$
begin
  if exists (
    select 1 from information_schema.tables
     where table_schema = 'realtime' and table_name = 'messages'
  ) then
    execute 'drop policy if exists tastecard_v3_realtime_user_topic_select on realtime.messages';
    execute 'drop policy if exists tastecard_v3_realtime_session_topic_select on realtime.messages';
    -- Stage 5.5: 세션별 topic — JWT 의 session_id 로만 자기 세션의 topic 을 읽을 수 있습니다.
    --   session_id claim 이 없으면 coalesce 로 빈 문자열 → 어떤 topic 과도 일치하지 않습니다.
    execute $p$create policy tastecard_v3_realtime_session_topic_select on realtime.messages
      for select to authenticated
      using ( (select realtime.topic()) = 'session:' || coalesce((select auth.jwt() ->> 'session_id'), '')
              and (select public.tastecard_v3_session_alive()) )$p$;
  else
    raise notice 'realtime.messages 가 없어 수신 정책을 건너뜁니다.';
  end if;
end $$;

-- ============================================================
-- 11d-2. Stage 4A.2 — 모임 내 차단 정책 (2026-12-18 최종 확정)
--   정책
--   · 차단해도 모임 참여 자격(gathering_members)·카드 소유(cards)·실제 인원수(memberCount)는
--     그대로 유지합니다(자동 강제퇴장 없음).
--   · 모임 안에서도 차단 당사자(차단자 ↔ 피차단자 양방향)끼리는 상대의 개별 명함과
--     민감정보(연락처·알레르기)를 볼 수 없습니다.
--   · 차단 사실을 직접 알리지 않습니다 — 오류 없이 그 행만 0행(not_found)으로 내려갑니다.
--   구현 — v2.4 RLS 정책이 부르는 헬퍼 3개를 **같은 시그니처로 교체**합니다.
--   · cards · card_contact · card_allergy · cards_view(security_invoker) · Realtime(cards publication)
--     모두 이 헬퍼들의 결과로 행을 고릅니다.
--   · v2.4 단독 프로젝트(tastecard-seoul)는 supabase_schema.sql 만 적용하므로 이 교체와 무관합니다
--     (v2.4 단독 동작·회귀 유지. supabase_schema.sql 파일은 수정하지 않음).
--   · v3 가 연결된 프로젝트(같은 DB 에 v2.4 + v3 스키마)에서만 차단이 모임 카드 읽기에 강제됩니다.
--   권한 주의 — v2.4 이벤트 트리거(tastecard_protect_new_functions_trg)가 CREATE OR REPLACE 에도
--   걸려서 authenticated 실행 권한을 회수하므로, 교체 뒤 아래에서 다시 GRANT 합니다.
-- ============================================================
-- 차단 관계 조회는 양방향(차단자/피차단자)입니다 — PK (blocker_id, blocked_id) 의 역방향도
-- 인덱스로 타게 합니다(RLS 평가가 카드 행마다 이 조회를 합니다).
create index if not exists blocks_blocked_idx on public.blocks (blocked_id, blocker_id);

create or replace function public.tastecard_can_read_card(p_gathering uuid, p_owner uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select
    auth.uid() is not null
    and (select public.tastecard_v3_session_alive())
    and (
      auth.uid() = p_owner
      or (
        -- Stage 4A.2: 차단 당사자(양방향)에게는 상대 명함을 내려주지 않습니다(차단 사실 미노출 — 오류 없이 0행).
        not public.tastecard_v3_blocked(auth.uid(), p_owner)
        and exists (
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

create or replace function public.tastecard_can_read_contact(p_gathering uuid, p_owner uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select
    auth.uid() is not null
    and (select public.tastecard_v3_session_alive())
    and (
      auth.uid() = p_owner
      or (
        -- Stage 4A.2: 차단 당사자(양방향)에게는 상대 연락처를 내려주지 않습니다.
        not public.tastecard_v3_blocked(auth.uid(), p_owner)
        and exists (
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
    and (select public.tastecard_v3_session_alive())
    and (
      auth.uid() = p_owner
      or (
        -- Stage 4A.2: 차단 당사자(양방향)에게는 상대 알레르기를 내려주지 않습니다.
        not public.tastecard_v3_blocked(auth.uid(), p_owner)
        and exists (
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

-- 이벤트 트리거가 회수한 실행 권한을 다시 엽니다(v2.4 6-b 와 같은 상태: authenticated 만).
revoke all on function public.tastecard_can_read_card(uuid, uuid) from public, anon;
grant execute on function public.tastecard_can_read_card(uuid, uuid) to authenticated;
revoke all on function public.tastecard_can_read_contact(uuid, uuid) from public, anon;
grant execute on function public.tastecard_can_read_contact(uuid, uuid) to authenticated;
revoke all on function public.tastecard_can_read_allergy(uuid, uuid) from public, anon;
grant execute on function public.tastecard_can_read_allergy(uuid, uuid) to authenticated;

-- ============================================================
-- 11d-3. Stage 5.4.1 — 모임 참석자 명단(roster) RPC · 동일 모임 내 차단 양측 표시 정책(2026-12-24 PO 확정)
--   정책(같은 모임 안)
--     · 양측 모두 상대방 이름을 표시합니다.
--     · 차단자 화면: '내가 차단한 사용자'(access = 'blocked_by_me')
--     · 피차단자 화면: '명함 열람 불가'(access = 'unavailable') — 역방향 차단 여부 자체를
--       클라이언트에 전달하지 않습니다(피차단자에게는 차단 사실·방향이 드러나지 않고,
--       명함을 공개하지 않은 다른 참석자와 같은 값으로 내려갑니다).
--     · 양측 모두 명함·연락처·알레르기 열람 불가(cards · card_contact · card_allergy · cards_view RLS 그대로)
--     · 양측 모두 취향 통계에서 제외(cards_view 가 차단 당사자 행을 내려주지 않음 → 통계는 cards 기준)
--     · 실제 모임 참여 인원수(memberCount)·참여 상태는 그대로 유지.
--   · 이름은 같은 모임의 모임 카드(cards) → 없으면 개인 명함(profile_cards) 이름 순으로 찾습니다.
--     차단 당사자가 아닌 'unavailable'(명함 미공개·카드 없음) 참석자의 이름은 내려주지 않습니다.
--   · userId 는 visible 항목에만 넣습니다(차단·비공개 항목은 식별자 없이 이름과 access 만).
--   · 모임 외부(people.get · 검색 · 팔로우 요청)의 양방향 차단(not_found) 정책은 그대로입니다.
-- ============================================================
create or replace function public.tastecard_v3_get_gathering_roster(p_gathering uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_uid();
  v_g public.gatherings;
  v_items jsonb := '[]'::jsonb;
  v_count int := 0;
  r record;
  v_access text;
  v_name text;
  v_blocked_pair boolean;
  v_i_blocked boolean;
  v_card_found boolean := false;
  v_card_ko text;
  v_card_en text;
  v_handle text;
  v_item jsonb;
begin
  if p_gathering is null then
    raise exception '모임을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  select * into v_g from public.gatherings g where g.id = p_gathering;
  if v_g.id is null then
    raise exception '모임을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  if not exists (select 1 from public.gathering_members m
                  where m.gathering_id = p_gathering and m.user_id = v_uid) then
    raise exception '모임방에 참여한 사람만 볼 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;
  if v_g.status = 'closed' then
    raise exception '이미 종료된 모임입니다' using errcode = 'P0001', hint = 'gathering_closed';
  end if;
  if v_g.expires_at <= now() then
    raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
  end if;

  for r in
    select m.user_id, m.consent_shared
      from public.gathering_members m
     where m.gathering_id = p_gathering
     order by m.joined_at asc, m.user_id asc
  loop
    v_count := v_count + 1;
    v_card_found := false;
    v_card_ko := null;
    v_card_en := null;
    select true, c.name_ko, c.name_en into v_card_found, v_card_ko, v_card_en
      from public.cards c
     where c.gathering_id = p_gathering and c.owner_id = r.user_id;
    v_card_found := coalesce(v_card_found, false);

    if r.user_id = v_uid then
      v_access := 'visible';
      v_name := coalesce(nullif(btrim(coalesce(v_card_ko, '')), ''), nullif(btrim(coalesce(v_card_en, '')), ''), '이름 미등록');
    else
      v_blocked_pair := public.tastecard_v3_blocked(v_uid, r.user_id);
      v_i_blocked := v_blocked_pair and exists (
        select 1 from public.blocks b where b.blocker_id = v_uid and b.blocked_id = r.user_id);
      if v_blocked_pair then
        -- 양측 모두 이름은 표시. 방향은 차단자에게만 'blocked_by_me' 로, 피차단자에게는 'unavailable'.
        v_access := case when v_i_blocked then 'blocked_by_me' else 'unavailable' end;
        v_name := coalesce(nullif(btrim(coalesce(v_card_ko, '')), ''), nullif(btrim(coalesce(v_card_en, '')), ''),
                          (select nullif(btrim(coalesce(pc.name_ko, '')), '') from public.profile_cards pc where pc.user_id = r.user_id),
                          (select nullif(btrim(coalesce(pc.name_en, '')), '') from public.profile_cards pc where pc.user_id = r.user_id),
                          '이름 미등록');
      elsif v_card_found and coalesce(r.consent_shared, false) then
        v_access := 'visible';
        v_name := coalesce(nullif(btrim(coalesce(v_card_ko, '')), ''), nullif(btrim(coalesce(v_card_en, '')), ''), '이름 미등록');
      else
        v_access := 'unavailable';
        v_name := '이름 미등록';
      end if;
    end if;

    v_item := jsonb_build_object('displayName', v_name, 'access', v_access);
    if v_access = 'visible' then
      -- Stage 5.4.3: @handle 을 roster 응답에 포함합니다(개인 명함이 없으면 null).
      --   → 모임방 프런트엔드가 카드마다 get_shared_profile 을 부르지 않아도 됩니다
      --     (프로필 없는 익명 참석자에서 나던 400 not_found 조회 제거).
      select pc.handle into v_handle from public.profile_cards pc where pc.user_id = r.user_id;
      v_item := v_item || jsonb_build_object('userId', r.user_id, 'handle', v_handle);
    end if;
    v_items := v_items || jsonb_build_array(v_item);
  end loop;

  return jsonb_build_object(
    'ok', true,
    'gatheringId', p_gathering,
    'memberCount', v_count,
    'items', v_items
  );
end;
$$;

-- 공개 RPC — authenticated 만(§9-b 목록은 이 함수 정의보다 먼저 실행되므로 여기서 직접 부여합니다).
revoke all on function public.tastecard_v3_get_gathering_roster(uuid) from public, anon;
grant execute on function public.tastecard_v3_get_gathering_roster(uuid) to authenticated;

-- ============================================================
-- 11f. Stage 5.4.2 — P0 계정 삭제 보안 보완 (2026-12-24 PO 승인)
--   · 삭제 RPC(tastecard_v3_delete_my_profile)가
--     호스트 모임 종료·초대 토큰 무효화 / 참석 모임 전부 탈퇴·모임 카드·민감정보·멤버십 정리 /
--     Auth 세션·Refresh Token 폐기 / Auth 계정 행 삭제(auth.users)까지 한 트랜잭션으로 처리합니다.
--   · 계정 삭제 뒤 기존 JWT 가 쓰지 못하도록, 계정 행에 FOR SHARE 를 잡으며(require_uid·require_permanent),
--     계정 행이 없으면 세션 만료로 거부합니다. RLS 방장 헬퍼(tastecard_is_host)도 계정 존재를 확인합니다.
--   · Archive 상대 행(subject_id)은 purged 흔적으로 보존해야 하므로 auth.users FK CASCADE 를 뗍니다.
-- ============================================================
alter table public.archive_entries drop constraint if exists archive_entries_subject_id_fkey;

-- v2.4 내부 헬퍼 재정의 — 익명 세션 확인 + 계정 행 FOR SHARE(계정 삭제와 직렬화). 계정 행이 없으면 거부.
create or replace function public.tastecard_require_uid()
returns uuid
language plpgsql
volatile
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := auth.uid();
begin
  if v_uid is null then
    raise exception '익명 세션이 필요합니다. 페이지를 새로고침해 주세요.'
      using errcode = '28000', hint = 'no_session';
  end if;
  if not exists (select 1 from auth.users u where u.id = v_uid for share) then
    raise exception '세션이 만료되었습니다. 다시 로그인해 주세요.'
      using errcode = '28000', hint = 'session_expired';
  end if;
  -- Stage 5.4.3: 로그아웃(세션 삭제) 뒤 남은 access JWT 거부 — v2.4 보호 RPC 전부의 관문.
  if not public.tastecard_v3_session_alive() then
    raise exception '세션이 만료되었습니다. 다시 로그인해 주세요.'
      using errcode = '28000', hint = 'session_expired';
  end if;
  return v_uid;
end;
$$;

revoke all on function public.tastecard_require_uid() from public, anon, authenticated;

-- RLS 방장 헬퍼 — 방장 계정이 삭제되었으면 방장 권한이 남지 않습니다(호스트 승계 없음).
-- Stage 5.4.3: 세션이 살아 있을 때만 방장(RLS 방장 테이블: gathering_members·gathering_bans·gathering_invites).
create or replace function public.tastecard_is_host(p_gathering uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select (select public.tastecard_v3_session_alive())
     and exists (
       select 1 from public.gatherings g
         join auth.users u on u.id = auth.uid()
        where g.id = p_gathering and g.owner_id = auth.uid()
     );
$$;

revoke all on function public.tastecard_is_host(uuid) from public, anon;
grant execute on function public.tastecard_is_host(uuid) to authenticated;

-- ============================================================
-- 11g. Stage 5.4.2 — 모임 날짜·설명 DTO (2026-12-24 PO 승인)
--   · gatherings: date(date null) · date_tbd(boolean) · description(text ≤300)
--   · 상태 일관성: CHECK ((date_tbd AND date IS NULL) OR (NOT date_tbd))
--     + BEFORE 트리거가 date/date_tbd 를 정규화(날짜 없으면 미정=true, 있으면 false)
--   · 날짜(date)와 모임 만료(expires_at)는 별개 — 날짜 경과만으로 자동 종료하지 않습니다.
--   · 호스트만 수정: tastecard_v3_update_gathering_details(p_gathering, p_date, p_date_tbd, p_description)
--   · 기존 모임·v2.4 호출 호환: tastecard_create_gathering 은 4인자 그대로 호출 가능(뒤 3인자 기본값).
--   · 설명은 서버에서 HTML 태그·제어문자를 제거해 저장하고 화면은 textContent 로만 표시(XSS 방지).
-- ============================================================
alter table public.gatherings add column if not exists date date;
alter table public.gatherings add column if not exists date_tbd boolean not null default false;
alter table public.gatherings add column if not exists description text not null default '';

-- 기존 행(날짜 미정)을 일관 상태로 맞춥니다.
update public.gatherings g set date_tbd = true where g.date is null and g.date_tbd = false;

do $$
begin
  if not exists (
    select 1 from pg_constraint c join pg_class r on r.oid = c.conrelid
      join pg_namespace n on n.oid = r.relnamespace
     where n.nspname = 'public' and r.relname = 'gatherings' and c.conname = 'gatherings_date_tbd_consistency'
  ) then
    alter table public.gatherings add constraint gatherings_date_tbd_consistency
      check ((date_tbd and date is null) or (not date_tbd));
  end if;
  if not exists (
    select 1 from pg_constraint c join pg_class r on r.oid = c.conrelid
      join pg_namespace n on n.oid = r.relnamespace
     where n.nspname = 'public' and r.relname = 'gatherings' and c.conname = 'gatherings_description_len'
  ) then
    alter table public.gatherings add constraint gatherings_description_len
      check (char_length(description) <= 300);
  end if;
end $$;

/** 설명 정제 — 줄바꿈(\n)은 살리고 제어문자·HTML 태그를 제거, 공백을 정리합니다. 300자 초과는 거부. */
create or replace function public.tastecard_v3_clean_description(p_value text, p_max int default 300)
returns text
language plpgsql
immutable
set search_path = public, pg_temp
as $$
declare
  v text;
begin
  v := coalesce(p_value, '');
  v := replace(replace(v, chr(13) || chr(10), chr(10)), chr(13), chr(10));
  v := regexp_replace(v, E'[\\x00-\\x09\\x0B-\\x1F\\x7F]', '', 'g');  -- 제어문자(줄바꿈 제외)
  v := regexp_replace(v, '<[^>]*>', '', 'g');                         -- HTML 태그 제거
  v := regexp_replace(v, E'[ \\t]+', ' ', 'g');
  v := regexp_replace(v, E'\\n{3,}', chr(10) || chr(10), 'g');
  v := btrim(v);
  if char_length(v) > p_max then
    raise exception '설명은 %자까지 입력할 수 있습니다.', p_max using errcode = '22023', hint = 'too_long';
  end if;
  return v;
end;
$$;

revoke all on function public.tastecard_v3_clean_description(text, int) from public, anon, authenticated;

/** date/date_tbd 정규화 — 날짜가 없으면 date_tbd=true, 있으면 false 로 항상 일관되게 만듭니다. */
create or replace function public.tastecard_v3_gatherings_normalize()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
  if new.date is null then
    new.date_tbd := true;
  else
    new.date_tbd := false;
  end if;
  return new;
end;
$$;

revoke all on function public.tastecard_v3_gatherings_normalize() from public, anon, authenticated;

drop trigger if exists tastecard_v3_gatherings_normalize_trg on public.gatherings;
create trigger tastecard_v3_gatherings_normalize_trg
  before insert or update of date, date_tbd on public.gatherings
  for each row execute function public.tastecard_v3_gatherings_normalize();

-- 11g-1. 모임 개설 — 날짜·설명 파라미터 추가(뒤 3개는 기본값 → 기존 4인자 호출 그대로 호환).
--   ⚠️ 기존 4인자 시그니처를 먼저 drop 해야 오버로드 충돌(함수 중복·PostgREST 후보 모호)이 없습니다.
drop function if exists public.tastecard_create_gathering(text, text, int, boolean);
create or replace function public.tastecard_create_gathering(
  p_title text,
  p_default_region text default '',
  p_max_members int default 30,
  p_adult_confirmed boolean default false,
  p_date date default null,
  p_date_tbd boolean default false,
  p_description text default ''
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
  v_date date;
  v_date_tbd boolean;
  v_desc text;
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
  v_desc := public.tastecard_v3_clean_description(p_description, 300);

  -- 날짜 미정(date_tbd) 정규화 — 날짜가 없으면 미정, 있으면 지정.
  if coalesce(p_date_tbd, false) or p_date is null then
    v_date := null;
    v_date_tbd := true;
  else
    v_date := p_date;
    v_date_tbd := false;
  end if;

  v_token := replace(gen_random_uuid()::text, '-', '');

  for i in 1..6 loop
    v_slug := substr(replace(gen_random_uuid()::text, '-', ''), 1, 8);
    begin
      insert into public.gatherings (slug, title, default_region, owner_id, max_members, date, date_tbd, description)
      values (v_slug, v_title, v_region, v_uid, v_limit, v_date, v_date_tbd, v_desc)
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
    'date', g.date,
    'date_tbd', g.date_tbd,
    'description', g.description,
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

revoke all on function public.tastecard_create_gathering(text, text, int, boolean, date, boolean, text) from public, anon;
grant execute on function public.tastecard_create_gathering(text, text, int, boolean, date, boolean, text) to authenticated;


-- 11g-3. 모임 날짜·설명 수정 — 호스트만. 종료·만료된 모임은 수정 불가.
--   p_date_tbd=true → 날짜 미정(date=null) · p_date 지정 → 지정일 · 둘 다 생략 → 기존 날짜 유지
--   p_description=null → 기존 설명 유지 · '' → 비움 · 그 외에는 정제(태그 제거·300자 제한) 후 저장
create or replace function public.tastecard_v3_update_gathering_details(
  p_gathering uuid,
  p_date date default null,
  p_date_tbd boolean default null,
  p_description text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  g public.gatherings;
  v_date date;
  v_date_tbd boolean;
  v_desc text;
begin
  if p_gathering is null then
    raise exception '모임을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  -- 잠금 순서: auth.users(require_permanent FOR SHARE) → 모임방
  select * into g from public.gatherings gg where gg.id = p_gathering for update;
  if not found then
    raise exception '모임을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  if g.owner_id <> v_uid then
    raise exception '방장만 모임 정보를 수정할 수 있습니다.' using errcode = '42501', hint = 'not_host';
  end if;
  if g.status <> 'active' then
    raise exception '종료된 모임방입니다. 정보를 수정할 수 없습니다.' using errcode = 'P0001', hint = 'gathering_closed';
  end if;
  if g.expires_at <= now() then
    raise exception '만료된 모임방입니다.' using errcode = 'P0001', hint = 'gathering_expired';
  end if;

  if coalesce(p_date_tbd, false) then
    v_date := null;
    v_date_tbd := true;
  elsif p_date is not null then
    v_date := p_date;
    v_date_tbd := false;
  elsif p_date_tbd is not null then
    v_date := null;
    v_date_tbd := true;
  else
    v_date := g.date;
    v_date_tbd := g.date_tbd;
  end if;

  if p_description is null then
    v_desc := g.description;
  else
    v_desc := public.tastecard_v3_clean_description(p_description, 300);
  end if;

  update public.gatherings gg
     set date = v_date,
         date_tbd = v_date_tbd,
         description = v_desc,
         updated_at = now()
   where gg.id = g.id
  returning * into g;

  return jsonb_build_object(
    'ok', true,
    'gatheringId', g.id,
    'slug', g.slug,
    'title', g.title,
    'date', g.date,
    'dateTbd', g.date_tbd,
    'description', g.description,
    'updatedAt', g.updated_at
  );
end;
$$;

revoke all on function public.tastecard_v3_update_gathering_details(uuid, date, boolean, text) from public, anon;
grant execute on function public.tastecard_v3_update_gathering_details(uuid, date, boolean, text) to authenticated;


-- ============================================================
-- 11e. 스키마 버전 기록 — v2.4 베이스라인의 tastecard_schema_versions 에 3.0 행
--      · 멱등(ON CONFLICT DO NOTHING). 재실행해도 행이 중복되지 않습니다.
-- ============================================================
insert into public.tastecard_schema_versions (version, notes)
values ('3.0', 'v3.0 Stage 3 — Archive(보존 동의·원자 처리) · Block 강화 · 메모/그룹 · 검색 동의 · 모임 목록 · 만료/정리')
on conflict (version) do nothing;

-- ============================================================
-- 12. 롤백 (자식 → 부모 순서)
-- ============================================================
-- rollback 참고: 11d-2 의 v2.4 RLS 헬퍼 3개 교체는 v3 기능 제거 후 supabase_schema.sql 의
-- 정의로 다시 덮어쓰면(그 파일의 해당 함수 3개만 재실행) 원래대로 돌아갑니다.
-- drop index if exists public.blocks_blocked_idx;
-- drop trigger if exists archive_entries_block_guard on public.archive_entries;
-- drop function if exists public.tastecard_v3_archive_block_guard();
-- drop function if exists public.tastecard_v3_prune_private_data(boolean, int);
-- drop function if exists public.tastecard_v3_audit_function_privileges();
-- drop function if exists public.tastecard_v3_has_network_data(uuid);
-- drop table if exists public.archive_entries;
-- drop table if exists public.archive_consents;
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
