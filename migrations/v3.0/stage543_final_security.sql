-- ============================================================================
-- Stage 5.4.3 patch — 최종 보안 보완 (2026-12-24 PO 승인 [#42888] · 추가 승인 [#42918])
-- ----------------------------------------------------------------------------
-- 포함:
--   1) 세션 생존 확인(tastecard_v3_session_alive)을 보호 RPC 관문과 직접 REST/RLS SELECT 전부에 적용
--      · v3 require_uid / require_permanent / delete_my_profile, v2.4 require_uid
--      · v3 SELECT 정책 12개 + v2.4 gathering_members·gatherings 정책 + can_read_card/contact/allergy·is_host
--      · 로그아웃(scope=local 로그 세션만 / global 전 세션) 뒤 exp 전 access JWT 는 403 session_expired·
--        직접 REST 는 0행. 익명 세션도 auth.sessions 행이 있어 정상 참여 흐름은 그대로 동작합니다.
--   2) 개인 메모 보존 원칙 회복(PO 추가 승인): 계정 삭제 시 **내가 쓴 메모(owner_id = 나)만** 삭제하고
--      타인이 나에게 쓴 비공개 개인 메모(owner_id = 타인, followee_id = 나)는 보존합니다.
--      → personal_notes.followee_id 의 auth.users FK CASCADE 제거(owner_id FK 는 유지).
--   3) 모임 참석자 명단 RPC(tastecard_v3_get_gathering_roster)에 visible 항목의 handle 포함
--      (프런트엔드가 카드마다 get_shared_profile 을 부르던 400 not_found 조회 제거).
--   4) supabase_realtime publication 에서 v2.4 cards 제거(publication 0개 — v3 는 Private Broadcast).
-- 적용 대상: v3 스키마 + Stage 4B.3 초안 + Stage 5.4.1/5.4.2 패치가 적용된 프로젝트(tastecard-seoul-v3 포함).
-- 재실행 멱등. v3/schema_v3.sql 의 같은 정의와 동일합니다.
-- ⚠️ v2.4 운영 프로젝트(tastecard-seoul)에는 절대 실행하지 않습니다.
-- ============================================================================

-- ------------------------------------------------------------
-- 1) 세션 생존 확인 + RPC 관문 (v3 · v2.4)
-- ------------------------------------------------------------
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

-- v2.4 내부 헬퍼 재정의 (Stage 5.4.2 + Stage 5.4.3 세션 확인)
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

-- ------------------------------------------------------------
-- 2) v2.4 RLS 헬퍼 — 세션 생존 확인 (cards · card_contact · card_allergy · 방장 테이블)
-- ------------------------------------------------------------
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

-- ------------------------------------------------------------
-- 3) RLS SELECT 정책 — v3 12개 + v2.4 2개
-- ------------------------------------------------------------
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

-- ------------------------------------------------------------
-- 4) 계정 삭제 RPC — 세션 확인 + 내가 쓴 메모만 삭제(타인이 나에게 쓴 메모 보존)
-- ------------------------------------------------------------
alter table public.personal_notes drop constraint if exists personal_notes_followee_id_fkey;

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

revoke all on function public.tastecard_v3_delete_my_profile(boolean) from public, anon;
grant execute on function public.tastecard_v3_delete_my_profile(boolean) to authenticated;

-- ------------------------------------------------------------
-- 5) 모임 참석자 명단 RPC — visible 항목에 handle 포함
-- ------------------------------------------------------------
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

-- ------------------------------------------------------------
-- 6) supabase_realtime publication — v2.4 cards 제거(있을 때만)
-- ------------------------------------------------------------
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
-- 7) 스키마 캐시 재적재
-- ------------------------------------------------------------
notify pgrst, 'reload schema';
