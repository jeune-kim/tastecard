-- ============================================================================
-- Stage 5.4.2 patch — P0 계정 삭제 보안 보완 (2026-12-24 PO 승인)
-- ----------------------------------------------------------------------------
-- 포함:
--   · archive_entries.subject_id 의 auth.users FK CASCADE 제거 (상대 Archive 의 purged 흔적 보존)
--   · tastecard_require_uid / tastecard_is_host 재정의 (계정 행 확인·FOR SHARE 직렬화·호스트 승계 없음)
--   · tastecard_v3_delete_my_profile 재정의 — 호스트 모임 종료·초대 토큰 무효화 / 참석 모임 전부 탈퇴·
--     모임 카드(cards·card_contact·card_allergy)·멤버십 정리 / Auth 세션·Refresh Token 폐기 /
--     Auth 계정 행(auth.users) 삭제 / 멱등 재시도
-- 적용 대상: v3 스키마 + Stage 4B.3 초안 + Stage 5.4.1 패치가 적용된 프로젝트(tastecard-seoul-v3 포함).
-- 재실행 멱등. v3/schema_v3.sql §11f·delete_my_profile 과 같은 내용입니다.
-- ⚠️ v2.4 운영 프로젝트(tastecard-seoul)에는 절대 실행하지 않습니다.
-- ============================================================================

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
  delete from public.personal_notes where owner_id = v_uid or followee_id = v_uid;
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
  return v_uid;
end;
$$;

revoke all on function public.tastecard_require_uid() from public, anon, authenticated;

-- Stage 5.4.2 — v3 관문 재정의: 계정 행 FOR SHARE(계정 삭제와 직렬화) · 계정 행이 없으면 거부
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
    return v_uid;
  end if;
  if not exists (select 1 from auth.users u where u.id = v_uid for share) then
    raise exception '세션이 만료되었습니다. 다시 로그인해 주세요.'
      using errcode = '28000', hint = 'session_expired';
  end if;
  return v_uid;
end;
$$;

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
  return v_uid;
end;
$$;

revoke all on function public.tastecard_v3_require_uid() from public, anon, authenticated;
revoke all on function public.tastecard_v3_require_permanent() from public, anon, authenticated;


-- RLS 방장 헬퍼 — 방장 계정이 삭제되었으면 방장 권한이 남지 않습니다(호스트 승계 없음).
create or replace function public.tastecard_is_host(p_gathering uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
    select 1 from public.gatherings g
      join auth.users u on u.id = auth.uid()
     where g.id = p_gathering and g.owner_id = auth.uid()
  );
$$;

revoke all on function public.tastecard_is_host(uuid) from public, anon;
grant execute on function public.tastecard_is_host(uuid) to authenticated;

revoke all on function public.tastecard_v3_delete_my_profile(boolean) from public, anon;
grant execute on function public.tastecard_v3_delete_my_profile(boolean) to authenticated;
