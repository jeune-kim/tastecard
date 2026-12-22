-- ============================================================================
-- TasteCard v3 — Stage 4B.3 "명함 컬러 · 모임 명함 컬러" 마이그레이션 (초안)
-- ============================================================================
--  !! 초안(DRAFT)입니다. 운영·테스트 어느 Supabase DB 에도 실행하지 않았습니다. !!
--  · 대상: `v3/schema_v3.sql` 이 적용된 v3 전용 프로젝트(tastecard-seoul-v3)
--  · 적용 시점: Stage 5 (별도 테스트 환경에서 검토·검증 후)
--  · 이 초안은 v3/schema_v3.sql 을 수정하지 않고 "추가 실행"만으로 반영되게 썼습니다.
--  · 앱 테마(appTheme)는 서버에 저장하지 않습니다 — 사용자 자기 화면 전용(localStorage).
--    서버에 두는 것은 개인 명함 컬러(profile_cards.card_color)와 모임 명함 컬러(gatherings.room_card_color),
--    그리고 Archive 스냅샷 색(archive_entries.card_color / card jsonb 안 cardColor)뿐입니다.
--
--  규칙(클라이언트 v3/theme.js · 어댑터 v3/store-v3.js 와 동일)
--   1) 값은 프리셋 9종 이름 또는 6자리 HEX `^#[0-9A-Fa-f]{6}$` 만 허용.
--      프리셋: 'Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'
--   2) 자유 HEX 는 대문자로 정규화해 저장(#rrggbb → #RRGGBB).
--   3) 기본값은 'Ivory' (#FFFDF8). 레거시 카드 테마 `theme='obsidian'` 은 'Obsidian' 으로 백필.
--   4) 모임 생성 시 만든 사람의 현재 개인 명함 컬러를 복사(상속)하고, 이후 개인 컬러 변경과 무관하게 독립.
--   5) Archive 스냅샷(card jsonb + card_color)은 보존 시점 값으로 고정 — 이후 개인 컬러 변경과 무관.
--   6) 글자색 자동 대비(상대휘도 0.179 임계값)는 클라이언트 표시 규칙이라 서버 컬럼으로 저장하지 않습니다.
--
--  롤백(참고 · 실행 안 함)
--   drop trigger if exists tastecard_v3_gatherings_room_color_trg on public.gatherings;
--   drop function if exists public.tastecard_v3_gatherings_room_color();
--   drop function if exists public.tastecard_v3_set_room_card_color(uuid, text);
--   drop function if exists public.tastecard_v3_set_card_color(text);
--   drop function if exists public.tastecard_v3_card_color_ok(text);
--   alter table public.archive_entries drop column if exists card_color;
--   alter table public.gatherings drop column if exists room_card_color;
--   alter table public.profile_cards drop column if exists card_color;
--   -- 이후 tastecard_v3_card_json / archive_from_relationship / list_gatherings 는 이전 정의로 되돌립니다.
-- ============================================================================


-- ============================================================================
-- 1. 컬럼 + CHECK + 백필
-- ============================================================================

-- 1-1) 개인 명함 컬러 (profile_cards)
alter table public.profile_cards add column if not exists card_color text;
update public.profile_cards
   set card_color = case when theme = 'obsidian' then 'Obsidian' else 'Ivory' end
 where card_color is null;
alter table public.profile_cards alter column card_color set default 'Ivory';
alter table public.profile_cards alter column card_color set not null;
alter table public.profile_cards drop constraint if exists profile_cards_card_color_check;
alter table public.profile_cards
  add constraint profile_cards_card_color_check
  check (
    card_color = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
    or card_color ~ '^#[0-9A-Fa-f]{6}$'
  );

-- 1-2) Archive 스냅샷 컬러 (archive_entries)
--      · 보존 동의 없음/철회 상태에서는 null (값 자체를 저장하지 않음)
alter table public.archive_entries add column if not exists card_color text;
update public.archive_entries
   set card_color = coalesce(card ->> 'cardColor',
                             case when card ->> 'theme' = 'obsidian' then 'Obsidian' else 'Ivory' end)
 where card_status = 'preserved' and card is not null and card_color is null;
alter table public.archive_entries drop constraint if exists archive_entries_card_color_check;
alter table public.archive_entries
  add constraint archive_entries_card_color_check
  check (
    card_color is null
    or card_color = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
    or card_color ~ '^#[0-9A-Fa-f]{6}$'
  );
-- 보존 카드가 있는데 색이 비어 있으면 기본 Ivory 로 채워 아래 정합성 제약을 만족시킵니다.
update public.archive_entries
   set card_color = 'Ivory'
 where card_status = 'preserved' and card is not null and card_color is null;
alter table public.archive_entries drop constraint if exists archive_entries_color_presence_check;
alter table public.archive_entries
  add constraint archive_entries_color_presence_check
  check (
    card_status <> 'preserved' or card is null or card_color is not null
  );

-- 1-3) 모임 명함 컬러 (gatherings — v2.4 공용 테이블, 추가형 컬럼)
--      · 기본값(default)을 두지 않고 BEFORE INSERT 트리거가 만든 사람의 개인 컬러로 채웁니다.
--      · NOT NULL 은 BEFORE 트리거 뒤에 검사되므로 컬럼을 생략한 기존 v2.4 모임 생성 경로도 안전합니다.
alter table public.gatherings add column if not exists room_card_color text;
update public.gatherings g
   set room_card_color = coalesce(
         (select p.card_color from public.profile_cards p where p.user_id = g.owner_id),
         'Ivory'
       )
 where g.room_card_color is null;
alter table public.gatherings alter column room_card_color set not null;
alter table public.gatherings drop constraint if exists gatherings_room_card_color_check;
alter table public.gatherings
  add constraint gatherings_room_card_color_check
  check (
    room_card_color = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
    or room_card_color ~ '^#[0-9A-Fa-f]{6}$'
  );


-- ============================================================================
-- 2. 공용 검증 헬퍼 + 모임 생성 시 컬러 상속 트리거
-- ============================================================================
create or replace function public.tastecard_v3_card_color_ok(p text)
returns boolean
language sql
immutable
set search_path = public, pg_temp
as $$
  select p is not null and (
    p = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
    or p ~ '^#[0-9A-Fa-f]{6}$'
  );
$$;
revoke all on function public.tastecard_v3_card_color_ok(text) from public, anon, authenticated;

/**
 * 모임 생성 시 room_card_color 가 비어 있으면 만든 사람(owner_id)의 현재 개인 명함 컬러를 복사합니다.
 * · 이후 개인 컬러를 바꿔도 gatherings.room_card_color 는 그대로(독립 저장).
 * · v2.4 모임 생성 RPC(tastecard_create_gathering)는 수정하지 않아도 이 트리거가 채워 줍니다.
 */
create or replace function public.tastecard_v3_gatherings_room_color()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  if new.room_card_color is null then
    new.room_card_color := coalesce(
      (select p.card_color from public.profile_cards p where p.user_id = new.owner_id),
      'Ivory'
    );
  end if;
  return new;
end;
$$;
revoke all on function public.tastecard_v3_gatherings_room_color() from public, anon, authenticated;

drop trigger if exists tastecard_v3_gatherings_room_color_trg on public.gatherings;
create trigger tastecard_v3_gatherings_room_color_trg
  before insert on public.gatherings
  for each row execute function public.tastecard_v3_gatherings_room_color();


-- ============================================================================
-- 3. 새 RPC — 개인 명함 컬러 / 모임 명함 컬러
-- ============================================================================

/** 개인 명함 컬러 설정. 프리셋 9종 또는 #RRGGBB(대문자 정규화). 정식 계정만. */
create or replace function public.tastecard_v3_set_card_color(
  p_card_color text
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_color text := case when left(trim(coalesce(p_card_color, '')), 1) = '#'
                       then upper(trim(p_card_color)) else trim(coalesce(p_card_color, '')) end;
  v_updated uuid;
begin
  if not public.tastecard_v3_card_color_ok(v_color) then
    raise exception '명함 컬러는 프리셋 9종 또는 6자리 HEX(#RRGGBB)만 허용합니다.'
      using errcode = '22023', hint = 'invalid_input';
  end if;

  update public.profile_cards
     set card_color = v_color,
         updated_at = now()
   where user_id = v_uid
  returning user_id into v_updated;

  if v_updated is null then
    raise exception '명함을 먼저 만들어 주세요.' using errcode = 'P0001', hint = 'profile_required';
  end if;

  return jsonb_build_object('ok', true, 'cardColor', v_color);
end;
$$;
revoke all on function public.tastecard_v3_set_card_color(text) from public, anon;
grant execute on function public.tastecard_v3_set_card_color(text) to authenticated;

/** 모임 명함 컬러 설정. 모임 생성자(주최자)만. 개인 명함 컬러와 별도 저장. */
create or replace function public.tastecard_v3_set_room_card_color(
  p_gathering uuid,
  p_room_card_color text
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_color text := case when left(trim(coalesce(p_room_card_color, '')), 1) = '#'
                       then upper(trim(p_room_card_color)) else trim(coalesce(p_room_card_color, '')) end;
  v_owner uuid;
  v_updated uuid;
begin
  if not public.tastecard_v3_card_color_ok(v_color) then
    raise exception '모임 명함 컬러는 프리셋 9종 또는 6자리 HEX(#RRGGBB)만 허용합니다.'
      using errcode = '22023', hint = 'invalid_input';
  end if;

  select g.owner_id into v_owner from public.gatherings g where g.id = p_gathering;
  if v_owner is null then
    raise exception '모임을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;
  if v_owner <> v_uid then
    raise exception '모임 명함 컬러는 주최자만 바꿀 수 있습니다.' using errcode = '42501', hint = 'permission_denied';
  end if;

  update public.gatherings
     set room_card_color = v_color, updated_at = now()
   where id = p_gathering
  returning id into v_updated;

  return jsonb_build_object('ok', true, 'gatheringId', p_gathering, 'roomCardColor', v_color);
end;
$$;
revoke all on function public.tastecard_v3_set_room_card_color(uuid, text) from public, anon;
grant execute on function public.tastecard_v3_set_room_card_color(uuid, text) to authenticated;


-- ============================================================================
-- 4. 기존 함수 패치 (create or replace — 카드 JSON 에 cardColor 추가)
-- ============================================================================

/** [PATCH] tastecard_v3_card_json — card jsonb 에 cardColor 추가(전체·최소 보기 모두). */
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
    'cardColor', c.card_color,
    'card', case when p_full then jsonb_build_object(
      'nameKo', c.name_ko, 'nameEn', c.name_en,
      'likes', to_jsonb(c.likes), 'avoids', to_jsonb(c.avoids),
      'notes', to_jsonb(c.notes), 'into', to_jsonb(c."into"),
      'regions', to_jsonb(c.regions), 'drinkPrefs', to_jsonb(c.drink_preferences),
      'noAlcohol', c.no_alcohol, 'role', c.role, 'theme', c.theme, 'cardColor', c.card_color
    ) else jsonb_build_object(
      'nameKo', c.name_ko, 'nameEn', c.name_en,
      'noAlcohol', c.no_alcohol, 'theme', c.theme, 'cardColor', c.card_color
    ) end,
    'displayName', jsonb_build_object('ko', c.name_ko, 'en', c.name_en)
  )
  from public.profile_cards c
  where c.user_id = p;
$$;
revoke all on function public.tastecard_v3_card_json(uuid, boolean) from public, anon, authenticated;

/** [PATCH] tastecard_v3_archive_from_relationship — 보존 스냅샷에 cardColor(컬럼+jsonb) 고정. */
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
      owner_id, subject_id, reason, card, card_color, handle, name_ko, name_en, card_updated_at,
      card_status, status, consent_version, consent_confirmed_at, archived_at, updated_at
    ) values (
      p_owner, p_subject, v_reason,
      case when v_card.user_id is null then null else jsonb_build_object(
        'nameKo', v_card.name_ko, 'nameEn', v_card.name_en,
        'likes', to_jsonb(v_card.likes), 'avoids', to_jsonb(v_card.avoids),
        'notes', to_jsonb(v_card.notes), 'into', to_jsonb(v_card."into"),
        'regions', to_jsonb(v_card.regions), 'drinkPrefs', to_jsonb(v_card.drink_preferences),
        'noAlcohol', v_card.no_alcohol, 'role', v_card.role, 'theme', v_card.theme,
        'cardColor', v_card.card_color
      ) end,
      case when v_card.user_id is null then null else v_card.card_color end,
      v_card.handle, v_card.name_ko, v_card.name_en, v_card.updated_at,
      case when v_card.user_id is null then 'not_consented' else 'preserved' end,
      'archived', v_consent.policy_version, v_consent.consented_at, now(), now()
    )
    on conflict (owner_id, subject_id) do update set
      reason = excluded.reason,
      card = excluded.card,
      card_color = excluded.card_color,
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
      owner_id, subject_id, reason, card, card_color, handle, name_ko, name_en, card_updated_at,
      card_status, status, consent_version, consent_confirmed_at, archived_at, updated_at
    ) values (
      p_owner, p_subject, v_reason, null, null, null, null, null, null,
      'not_consented', 'archived', null, null, now(), now()
    )
    on conflict (owner_id, subject_id) do update set
      reason = excluded.reason, card = null, card_color = null, handle = null, name_ko = null, name_en = null,
      card_updated_at = null, card_status = 'not_consented', status = 'archived',
      updated_at = now();
  end if;

  return v_status;
end;
$$;
revoke all on function public.tastecard_v3_archive_from_relationship(uuid, uuid, text) from public, anon, authenticated;

/** [PATCH] tastecard_v3_list_gatherings — 항목에 roomCardColor 추가. */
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
  v_uid uuid := public.tastecard_v3_require_permanent();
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
               'roomCardColor', g.room_card_color,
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
revoke all on function public.tastecard_v3_list_gatherings(int, int) from public, anon;
grant execute on function public.tastecard_v3_list_gatherings(int, int) to authenticated;

-- [DRAFT NOTE — patch needed, not rewritten here]
-- · tastecard_v3_set_archive_consent (동의 철회) / tastecard_v3_delete_my_profile (명함 삭제):
--   기존 본문의 archive_entries 를 'revoked'/'purged' 로 바꾸는 update 문에
--     , card_color = null
--   을 함께 넣어 스냅샷 색도 즉시 파기합니다.
-- · tastecard_v3_list_archive / tastecard_v3_get_archive:
--   항목 JSON 의 `'card', a.card` 안에 이미 `cardColor` 가 들어 있으므로(위 스냅샷 패치)
--   별도 키를 더하지 않아도 UI(CardView.colorOf)가 `card.cardColor` 를 읽습니다.
--   별도 컬럼 노출이 필요하면 `'cardColor', a.card_color` 한 줄을 추가하면 됩니다(선택).
-- · tastecard_v3_get_my_profile / get_shared_profile:
--   내부에서 tastecard_v3_card_json 을 쓰므로 cardColor 가 자동으로 함께 나갑니다(추가 패치 없음).


-- ============================================================================
-- 5. 검증 SQL (적용 뒤 수동 확인용 · 실행 결과를 기록에 남길 것)
-- ============================================================================
-- select column_name, data_type, is_nullable, column_default
--   from information_schema.columns
--  where table_schema = 'public'
--    and (table_name, column_name) in (('profile_cards','card_color'), ('archive_entries','card_color'), ('gatherings','room_card_color'))
--  order by table_name;
--
-- select conname, pg_get_constraintdef(oid)
--   from pg_constraint
--  where conname in ('profile_cards_card_color_check','archive_entries_card_color_check',
--                    'archive_entries_color_presence_check','gatherings_room_card_color_check');
--
-- -- 프리셋/HEX 만 통과하는지 (CHECK 검증)
-- --   insert/update 로 'card_color = ''red''', ''#12345'' 이 실패(23514)하는지 확인
-- -- 기본값·백필: theme='obsidian' 이었던 행이 'Obsidian' 인지, 나머지 'Ivory' 인지
-- select card_color, count(*) from public.profile_cards group by 1 order by 2 desc;
--
-- -- RPC 검증(정식 계정 세션에서)
-- --   select public.tastecard_v3_set_card_color('#1b2430');   → {ok:true, cardColor:'#1B2430'}
-- --   select public.tastecard_v3_set_card_color('Navy');       → {ok:true, cardColor:'Navy'}
-- --   select public.tastecard_v3_set_card_color('#12345');     → 22023 / invalid_input
-- --   select public.tastecard_v3_set_card_color('red');        → 22023 / invalid_input
-- --   anon 세션에서 위 호출 → 42501 (권한 없음 / authenticated 만 GRANT)
-- --   select public.tastecard_v3_set_room_card_color('<gid>', 'Sage');  → 주최자만 {ok:true, roomCardColor:'Sage'}
-- --   참여자 세션에서 같은 호출 → 42501 / permission_denied
--
-- -- 모임 상속·독립: 모임 생성 직후 room_card_color 가 만든 사람의 profile_cards.card_color 인지,
-- --   이후 tastecard_v3_set_card_color 로 개인 컬러를 바꿔도 gatherings.room_card_color 가 그대로인지 확인.
-- -- Archive 스냅샷: 언팔로우 뒤 archive_entries.card_color / card->>'cardColor' 가 시점 색인지,
-- --   이후 개인 컬러 변경에도 불변인지 확인.
-- ============================================================================
