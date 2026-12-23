-- ============================================================================
-- Stage 5.4.1 patch — 모임 참석자 명단(roster) RPC · 동일 모임 내 차단 양측 표시 정책
-- ----------------------------------------------------------------------------
-- PO 확정(2026-12-24): 같은 모임 안에서 차단 당사자 양측 모두 상대 이름을 표시합니다.
--   · 차단자: '내가 차단한 사용자'(access='blocked_by_me')
--   · 피차단자: '명함 열람 불가'(access='unavailable') — 역방향 차단 여부는 클라이언트에 전달하지 않음
--   · 명함·연락처·알레르기 열람 불가(cards_view 등 기존 RLS 그대로) · 취향 통계 제외 · 인원수 유지
-- 적용 대상: v3 스키마가 적용된 프로젝트(tastecard-seoul-v3 포함). 재실행 멱등.
-- v3/schema_v3.sql 11d-3 · §9-b · §10-c 목록도 같은 내용으로 갱신했습니다.
-- ============================================================================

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
      v_item := v_item || jsonb_build_object('userId', r.user_id);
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

-- 공개 RPC: authenticated 만
revoke all on function public.tastecard_v3_get_gathering_roster(uuid) from public, anon;
grant execute on function public.tastecard_v3_get_gathering_roster(uuid) to authenticated;
