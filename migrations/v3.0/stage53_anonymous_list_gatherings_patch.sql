-- ============================================================================
-- Stage 5.3 patch — tastecard_v3_list_gatherings 익명(게스트) 허용
-- ----------------------------------------------------------------------------
-- · v3 원칙 #4: 익명 흐름 유지 — 모임 개설·참여·모임 카드 저장은 계정 없이 v2.4 와 똑같이 동작하고
--   v3 기능(프로필·팔로우·메모·그룹)만 정식 계정이 필요하다.
-- · Stage 5.3 실서버 연동 검증에서 익명 게스트가 v3 모임방(gatherings.list)에 들어오지 못하는 결함을 확인
--   (tastecard_v3_require_permanent → 42501 identity_required).
--   tastecard_v3_get_my_gathering_card · tastecard_v3_set_my_gathering_card_color 은 이미 require_uid(익명 허용)입니다.
-- · 적용 대상: v3 테스트 프로젝트(tastecard-seoul-v3) 를 포함해 Stage 4B.3 초안(stage4b3_theme_color_draft.sql)
--   이후 v3 스키마가 적용된 모든 프로젝트. v3/schema_v3.sql · draft 파일의 같은 함수도 require_uid 로 갱신했습니다.
-- ============================================================================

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
               'memberCount', (select count(*) from public.gathering_members m2 where m2.gathering_id = g.id),
               'myCardColor', (select c.card_color from public.cards c
                                where c.gathering_id = g.id and c.owner_id = v_uid),
               'myCardColorVersion', (select c.card_color_version from public.cards c
                                       where c.gathering_id = g.id and c.owner_id = v_uid),
               'createdAt', g.created_at,
               'expiresAt', g.expires_at,
               'lastActivityAt', greatest(
                 g.updated_at,
                 -- Stage 4A.2: 차단 당사자(양방향)의 카드 갱신 시각은 이 모임의 마지막 활동에 반영하지 않습니다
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

revoke all on function public.tastecard_v3_list_gatherings(integer, integer) from public, anon;
grant execute on function public.tastecard_v3_list_gatherings(integer, integer) to authenticated;
