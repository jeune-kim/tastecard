/* ============================================================
   TasteCard v3.0 — 스키마 뼈대 (schema_v3.sql)

   상태: **Phase 1 구현 전 스텁.** 이 파일을 그대로 실행해도 DB 는 바뀌지 않습니다.
         (아래 DDL 은 전부 주석 처리되어 있고, 섹션별 계획만 확정되어 있습니다.)

   대상: v3 전용 Supabase 프로젝트 (예: tastecard-seoul-v3 · ap-northeast-2)
         ⚠️ v2.4 운영 프로젝트(tastecard-seoul)에는 **절대 실행하지 않습니다.**

   원칙
   1. v2.4 테이블은 **읽기만** 합니다(모임·멤버십 검증용). 변경·삭제 없음.
   2. v3 테이블 11개는 **추가만** 합니다. v2.4 스키마(supabase_schema.sql)는 손대지 않습니다.
   3. 모든 함수 이름은 `tastecard_v3_` 접두 — v2.4 의 자동 권한 차단 트리거
      (public.tastecard\_% 에만 적용)와 권한 감사가 그대로 걸리게 하기 위함입니다.
   4. 모든 쓰기는 RPC(SECURITY DEFINER)로만. 테이블에는 SELECT 정책만 둡니다.
   5. 민감정보(연락처·알레르기)는 `profile_sensitive` 에 격리하고 **소유자만** SELECT.
      상대에게는 `tastecard_v3_get_shared_profile()` 이 권한 확인 뒤 필드 단위로 잘라 반환합니다.
   6. 잠금 순서: auth.users(FOR SHARE) → profile_cards → follows/follow_permissions
      → personal_notes/contact_groups (v2.4 관행 유지, 교착 방지)

   참고
   - 설계 근거: Phase 0 제안서 2026-12-17 §5 (데이터 모델·접근제어·정리 보호)
   - API 계약: v3/docs/v3-api-contract.md (짚희) · v3/README.md 3장
   - 확정 정책: v3/README.md 2장 (OTP 인증 · 핸들 3~24자 · 익명 흐름 유지 · 3상태 알레르기)

   변경 이력
   - 2026-12-17  Phase 0 스텁 작성 (픽희). 테이블/RPC/RLS 계획만.
   ============================================================ */

-- ============================================================
-- 0. 실행 전 확인 (수동 체크리스트)
-- ============================================================
-- [ ] 대상 프로젝트가 v3 전용인가? (v2.4 운영 프로젝트가 아닌가)
-- [ ] v2.4 베이스라인(supabase_schema.sql)이 같은 프로젝트에 이미 적용되어 있는가?
--     v3 는 gathering_members(모임 멤버 검증)를 읽기 전용으로 참조합니다.
-- [ ] Supabase Auth: Anonymous sign-ins = ON, Email = ON(OTP), (Google 은 이후 단계)
-- [ ] 필요 시 Manual Linking = ON (익명 → 정식 identity 연결)
-- [ ] 실행 후 Project Settings → API → Reload schema cache
-- [ ] migrations/v3.0/verify.sql 로 확인

-- ============================================================
-- 1. 확장 · 스키마 · 공통
-- ============================================================
-- 검색: pg_trgm 은 선택(있으면 GIN 인덱스, 없으면 ILIKE + 결과 상한 20건)
--   create extension if not exists pg_trgm;      -- [Phase 1] 선택 적용
--   create extension if not exists pgcrypto;     -- v2.4 와 동일(gen_random_uuid)
--
-- 복구 코드·삭제 코드 해시: v2.4 와 같은 방식(salt + SHA-256, 원문 미저장)
--   → 카운터/해시 헬퍼는 v2.4 함수(tastecard_code_hash)를 v3 접두로 새로 정의합니다
--     (v2.4 함수는 다른 프로젝트에 있으므로 참조 불가).

-- [Phase 1] 공통 헬퍼 (스텁: 시그니처만 확정)
-- create or replace function public.tastecard_v3_require_uid() returns uuid ...
-- create or replace function public.tastecard_v3_require_permanent() returns uuid ...
--   -- auth.users.is_anonymous = false 확인. 익명이면 42501 'identity_required'
-- create or replace function public.tastecard_v3_clean_text(p text, p_max int) returns text ...
-- create or replace function public.tastecard_v3_clean_array(p text[], p_max_items int, p_max_len int) returns text[] ...
-- create or replace function public.tastecard_v3_rate_check(p_action text, p_limit int, p_window interval) returns void ...
--   -- tastecard_events 패턴 재사용(개인정보 없는 subject_key)


-- ============================================================
-- 2. 테이블 11개  [Phase 1 에서 주석 해제 후 구현]
-- ============================================================
-- 2-1. profile_cards — 공개 가능한 취향 명함(본인 소유, 팔로워에게 공개)
-- create table public.profile_cards (
--   user_id    uuid primary key references auth.users(id) on delete cascade,
--   handle     text not null unique check (handle ~ '^[a-z0-9_]{3,24}$'),
--   name_ko    text not null default '',
--   name_en    text not null default '',
--   likes      text[] not null default '{}',
--   avoids     text[] not null default '{}',
--   notes      text[] not null default '{}',
--   "into"     text[] not null default '{}',
--   regions    text[] not null default '{}',
--   drink_preferences text[] not null default '{}',
--   no_alcohol boolean not null default false,
--   role       text not null default '',
--   theme      text not null default 'ivory',
--   version    int  not null default 1,          -- 낙관적 동시성(expected_version)
--   visibility text not null default 'followers' check (visibility in ('followers')),
--   searchable boolean not null default false,   -- 검색 정책 확정 전 닫힘
--   adult_confirmed boolean not null default false,
--   created_at timestamptz not null default now(),
--   updated_at timestamptz not null default now()
-- );
--
-- 2-2. profile_sensitive — 연락처·알레르기(소유자만). 상대는 RPC 경유.
-- create table public.profile_sensitive (
--   user_id        uuid primary key references auth.users(id) on delete cascade,
--   contact        text not null default '',
--   allergies      text[] not null default '{}',
--   allergy_status text not null default 'unknown'
--                  check (allergy_status in ('listed','none','unknown')),
--   allergy_collect_consent boolean not null default false,   -- 수집 동의(2단계 유지)
--   updated_at     timestamptz not null default now(),
--   -- 불변식: listed 인데 항목 0개 → 거부(22023). none/unknown 이면 items 무시/비움
--   constraint profile_sensitive_listed_needs_items
--     check (allergy_status <> 'listed' or cardinality(allergies) > 0)
-- );
--
-- 2-3. follows — 단방향 관계(요청→승인)
-- create table public.follows (
--   follower_id uuid not null references auth.users(id) on delete cascade,
--   followee_id uuid not null references auth.users(id) on delete cascade,
--   source_gathering_id uuid references public.gatherings(id) on delete set null,
--   created_at  timestamptz not null default now(),
--   primary key (follower_id, followee_id),
--   constraint follows_no_self check (follower_id <> followee_id)
-- );
--
-- 2-4. follow_permissions — 상대별 공개 범위(권한의 단일 출처)
-- create table public.follow_permissions (
--   follower_id uuid not null,
--   followee_id uuid not null,
--   contact_shared boolean not null default false,
--   allergy_shared boolean not null default false,
--   updated_at timestamptz not null default now(),
--   primary key (follower_id, followee_id),
--   foreign key (follower_id, followee_id)
--     references public.follows(follower_id, followee_id) on delete cascade
-- );
--
-- 2-5. follow_requests — 요청 상태 머신
-- create table public.follow_requests (
--   id uuid primary key default gen_random_uuid(),
--   requester_id uuid not null references auth.users(id) on delete cascade,
--   target_id    uuid not null references auth.users(id) on delete cascade,
--   status text not null default 'pending'
--          check (status in ('pending','accepted','rejected','cancelled','expired')),
--   source_gathering_id uuid references public.gatherings(id) on delete set null,
--   created_at timestamptz not null default now(),
--   responded_at timestamptz,
--   expires_at timestamptz,
--   constraint follow_requests_no_self check (requester_id <> target_id)
-- );
-- -- 부분 유니크: 같은 쌍의 pending 은 1건만
-- create unique index follow_requests_one_pending
--   on public.follow_requests (requester_id, target_id) where status = 'pending';
--
-- 2-6. follow_request_intros — 요청에만 쓰는 소개(정책 변경 시 DELETE 한 줄로 정리)
-- create table public.follow_request_intros (
--   request_id uuid primary key references public.follow_requests(id) on delete cascade,
--   company text not null default '', title text not null default '',
--   school text not null default '', met_context text not null default '',
--   intro text not null default '', greeting text not null default '',
--   created_at timestamptz not null default now()
-- );
--
-- 2-7. personal_notes — 내가 쓴 개인 메모(소유자만)
-- create table public.personal_notes (
--   owner_id uuid not null references auth.users(id) on delete cascade,
--   followee_id uuid not null references auth.users(id) on delete cascade,
--   note text not null default '' check (char_length(note) <= 1000),
--   updated_at timestamptz not null default now(),
--   primary key (owner_id, followee_id)
-- );
--
-- 2-8. contact_groups / 2-9. contact_group_members — 내 명함첩 그룹(소유자만)
-- create table public.contact_groups (
--   id uuid primary key default gen_random_uuid(),
--   owner_id uuid not null references auth.users(id) on delete cascade,
--   name text not null check (char_length(name) between 1 and 30),
--   sort int not null default 0,
--   created_at timestamptz not null default now()
-- );
-- create table public.contact_group_members (
--   group_id uuid not null references public.contact_groups(id) on delete cascade,
--   followee_id uuid not null references auth.users(id) on delete cascade,
--   owner_id uuid not null references auth.users(id) on delete cascade,
--   added_at timestamptz not null default now(),
--   primary key (group_id, followee_id)
-- );
--
-- 2-10. blocks — 차단(모임 기능과 독립, 양방향 팔로우 즉시 삭제)
-- create table public.blocks (
--   blocker_id uuid not null references auth.users(id) on delete cascade,
--   blocked_id uuid not null references auth.users(id) on delete cascade,
--   reason text not null default '',
--   created_at timestamptz not null default now(),
--   primary key (blocker_id, blocked_id),
--   constraint blocks_no_self check (blocker_id <> blocked_id)
-- );
--
-- 2-11. network_events — 감사·디버그(개인정보 0건, v2.4 tastecard_events 패턴)
-- create table public.network_events (
--   id bigserial primary key,
--   actor  uuid, target uuid,
--   action text not null,          -- 'request_sent' | 'request_accepted' | 'follow_removed' | ...
--   at timestamptz not null default now(),
--   meta jsonb not null default '{}'::jsonb   -- 개인정보·소개 문구 저장 금지
-- );


-- ============================================================
-- 3. 인덱스 계획  [Phase 1]
-- ============================================================
-- index on follows (followee_id)                     -- 팔로워 목록
-- index on follow_requests (target_id, status, created_at desc)
-- index on follow_requests (requester_id, status, created_at desc)
-- index gin (profile_cards using gin (likes))        -- (선택) 취향 필터
-- index on profile_cards (lower(name_ko)), (lower(name_en))   -- 이름 검색
--   -- pg_trgm 사용 시: gin (normalized_name gin_trgm_ops)
-- index on network_events (actor, at desc), (target, at desc)


-- ============================================================
-- 4. 뷰
-- ============================================================
-- v3 는 뷰를 만들지 않는 방향(제안). 상대에게 보여줄 값은 RPC 가 필드 단위로 잘라 반환.
-- (v2.4 의 cards_view 는 v2.4 파일에만 존재)


-- ============================================================
-- 5. RPC — 모든 함수 `tastecard_v3_` 접두, SECURITY DEFINER + set search_path = public, pg_temp
-- ============================================================
-- 반환 형태: jsonb 한 덩어리(앱이 toXxx() 로 변환). 왕복 1회.
--
-- [프로필 · 핸들 · 민감정보]                                  Phase 1
--   tastecard_v3_save_profile_card(p_card jsonb, p_expected_version int)  → version 충돌 시 'version_conflict'
--   tastecard_v3_get_my_profile()                                        → 본인 프로필 + 민감정보
--   tastecard_v3_set_profile_sensitive(p_contact, p_allergies, p_allergy_status)
--   tastecard_v3_set_handle(p_handle text)                               → 중복 'handle_taken'
--   tastecard_v3_suggest_handle(p_seed text)                             → 자동 제안(3~24자 [a-z0-9_])
--
-- [상대 프로필 두 가지 뷰 — 짚희 합의]                        Phase 1·2
--   tastecard_v3_get_shared_profile(p_user uuid)  → view:'following' | 'request_stage'
--        · 승인 전: 이름·핸들·요청 소개·출처 모임까지만 (취향·연락처·알레르기 키 없음)
--        · 승인 후: 취향 카드 + contact/allergy 상태(follow_permissions 확인) + myNote/myGroups
--
-- [팔로우 요청]                                              Phase 2
--   tastecard_v3_send_follow_request(p_target uuid, p_intro jsonb, p_source_gathering uuid)
--        · 자기 자신/이미 팔로우/pending 중복/차단 관계 거부
--        · p_source_gathering 은 "내가 그 모임 멤버였는지" 서버가 gathering_members 로 검증
--   tastecard_v3_approve_follow_request(p_request uuid, p_contact boolean, p_allergy boolean)
--        · **원자 처리**: follows + follow_permissions + status='accepted' + network_events 1 트랜잭션
--   tastecard_v3_reject_follow_request(p_request uuid)
--   tastecard_v3_cancel_follow_request(p_request uuid)
--   tastecard_v3_list_follow_requests(p_direction text, p_cursor, p_limit)
--
-- [관계 · 권한]                                              Phase 2
--   tastecard_v3_list_followers(p_cursor, p_limit)
--   tastecard_v3_unfollow(p_target uuid)
--   tastecard_v3_remove_follower(p_follower uuid)
--   tastecard_v3_set_follow_permission(p_follower uuid, p_contact boolean, p_allergy boolean)
--
-- [명함첩 · 메모 · 그룹]                                      Phase 3
--   tastecard_v3_list_following(p_query, p_group_ids uuid[], p_sort, p_cursor, p_limit)
--   tastecard_v3_list_gatherings(p_cursor, p_limit)        -- v2.4 에 없던 모임 목록(짚희 합의)
--   tastecard_v3_upsert_note(p_target uuid, p_note text) / tastecard_v3_delete_note(p_target uuid)
--   tastecard_v3_create_group(p_name) / tastecard_v3_rename_group(p_id, p_name) / tastecard_v3_delete_group(p_id)
--   tastecard_v3_set_group_members(p_id uuid, p_users uuid[])
--
-- [검색 · 차단]                                              Phase 1·2
--   tastecard_v3_search_profiles(p_query text, p_mode text, p_cursor, p_limit)
--        · p_mode 'handle' | 'name' | 'both' — 이름 부분일치 + 핸들 일치/부분일치, matchKind 로 구분
--        · 반환 필드: userId·handle·displayName·matchKind·relationship 뿐
--        · rate limit(예: 사용자당 시간당 30회) · 페이지 20건 · 최대 10페이지 · 차단 양방향 제외
--   tastecard_v3_block_user(p_target uuid) / tastecard_v3_unblock_user(p_target uuid)
--        · 차단 시 양방향 follows·follow_permissions·personal_notes 삭제(모임 카드·멤버십은 그대로)
--
-- [정리 · 운영]                                              조건부
--   tastecard_v3_cleanup_expired_intros()  -- service_role. 소개 보존기간 "N일" 확정 시에만
--   tastecard_v3_audit_function_privileges()  -- 권한 감사(이름 접두 덕분에 자동 포함)


-- ============================================================
-- 6. RLS — 테이블에는 SELECT 정책만, 쓰기는 RPC 만
-- ============================================================
-- alter table ... enable row level security;  (11개 전부)
--
--  profile_cards            select: 본인 또는 follows 에 내가 follower 로 있는 행
--  profile_sensitive        select: **본인만**  ← 상대용 정책을 만들지 않는 것이 핵심
--  follows                  select: follower_id = auth.uid() or followee_id = auth.uid()
--  follow_permissions       select: follower_id = auth.uid() (내가 보는 권한) or followee_id = auth.uid() (누가 내 것을 보는지)
--  follow_requests/_intros  select: requester_id = auth.uid() or target_id = auth.uid()
--  personal_notes           select: owner_id = auth.uid()
--  contact_groups/_members  select: owner_id = auth.uid()
--  blocks                   select: blocker_id = auth.uid()
--  network_events           select: 없음(service_role 전용)
--
--  쓰기 정책 없음 = RPC(SECURITY DEFINER)만 가능.
--  알레르기 공유 불변식: not_disclosed → explicit_none 승격 금지(테스트로 고정).


-- ============================================================
-- 7. 권한 · 자동 차단
-- ============================================================
-- v2.4 이벤트 트리거(tastecard_protect_new_functions_trg)가 public.tastecard\_% 에만 걸리므로
-- `tastecard_v3_` 접두를 쓰면 새 함수도 자동으로 PUBLIC/anon 실행 권한이 회수됩니다.
--   ▸ 공개 RPC: authenticated 만 (anon 불가)
--   ▸ 내부 헬퍼: PUBLIC·anon·authenticated 불가(소유자만)
--   ▸ service_role 전용: cleanup 류
-- [Phase 1 검증] tastecard_v3_audit_function_privileges() 로 누락 0건 확인


-- ============================================================
-- 8. 90일 익명 계정 정리 보호 (v2.4 정리 함수 확장 — GA 시점에 v2.4 파일에 반영)
-- ============================================================
-- 추가 조건(전부 AND NOT EXISTS):
--   profile_cards · profile_sensitive · follows(follower/followee) · follow_requests(requester/target)
--   · personal_notes(owner/followee) · contact_groups(owner) · contact_group_members(owner)
--   · blocks(blocker/blocked)
-- 필수 테스트: T1 프로필만 있는 정식 사용자 → 삭제 안 됨 / T2 팔로우만 있는 익명 → 삭제 안 됨
--             T3 v3 행 없는 익명 → 기존대로 삭제 / T4 정리↔프로필 생성 동시 → 살아남음


-- ============================================================
-- 9. 마이그레이션 · 롤백
-- ============================================================
-- 적용: v3 전용 프로젝트에 이 파일 실행 → migrations/v3.0/verify.sql → Reload schema cache
-- 롤백: DROP 순서(자식 → 부모)
--   follow_request_intros → follow_requests → follow_permissions → follows
--   → contact_group_members → contact_groups → personal_notes → blocks
--   → profile_sensitive → profile_cards → network_events
-- v2.4 프로젝트: GA 전까지 아무것도 실행하지 않음.
