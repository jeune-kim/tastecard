-- ============================================================================
-- Stage 5.4.2 patch — 모임 날짜·설명 DTO (2026-12-24 PO 승인)
-- ----------------------------------------------------------------------------
-- 포함:
--   · gatherings.date(date null) · date_tbd(boolean not null default false) · description(text ≤300)
--   · CHECK ((date_tbd AND date IS NULL) OR (NOT date_tbd)) · CHECK char_length(description) <= 300
--   · BEFORE 트리거로 date/date_tbd 정규화(날짜 없으면 미정=true, 있으면 false)
--   · tastecard_create_gathering 7인자(뒤 3개 기본값 — 기존 4인자 호출 호환, 구 4인자 시그니처 drop)
--   · tastecard_v3_list_gatherings — date · dateTbd · description 키 추가 (Stage 4B.3 myCardColor 유지)
--   · tastecard_v3_update_gathering_details — 호스트만 날짜·설명 수정
-- 적용 대상: v3 스키마 + Stage 4B.3 초안(stage4b3_theme_color_draft.sql) + Stage 5.4.1·5.4.2 계정 삭제 패치 적용 프로젝트.
-- 재실행 멱등. v3/schema_v3.sql §11g 와 같은 내용입니다(list_gatherings 는 카드 색 필드 유지 버전).
-- ⚠️ v2.4 운영 프로젝트(tastecard-seoul)에는 절대 실행하지 않습니다.
-- ============================================================================

-- ============================================================
-- [11g]  Stage 5.4.2 — 모임 날짜·설명 DTO (2026-12-24 PO 승인)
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
               'myCardColor', (select c.card_color from public.cards c
                                where c.gathering_id = g.id and c.owner_id = v_uid),
               'myCardColorVersion', (select c.card_color_version from public.cards c
                                       where c.gathering_id = g.id and c.owner_id = v_uid),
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

revoke all on function public.tastecard_v3_list_gatherings(integer, integer) from public, anon;
grant execute on function public.tastecard_v3_list_gatherings(integer, integer) to authenticated;
