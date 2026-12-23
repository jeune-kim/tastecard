-- ============================================================================
-- TasteCard v3 — Stage 4B.3 "명함 컬러 · 모임 명함 컬러" 마이그레이션 (초안 · 짚희 P0/P1 + 2차 검토 R-01~R-03 반영 개정 3)
-- ============================================================================
--  !! 초안(DRAFT)입니다. 운영·테스트 어느 Supabase DB 에도 실행하지 않았습니다. !!
--  · 대상: `v3/schema_v3.sql` 이 적용된 v3 전용 프로젝트(tastecard-seoul-v3)
--  · 적용 시점: Stage 5 (별도 테스트 환경에서 검토·검증 후)
--  · 이 초안은 v3/schema_v3.sql 을 수정하지 않고 "추가 실행"만으로 반영되게 썼습니다.
--  · 앱 테마(appTheme)는 서버에 저장하지 않습니다 — 사용자 자기 화면 전용(localStorage).
--    서버에 두는 것은 ① 개인 명함 컬러(profile_cards.card_color),
--    ② 참석자 각자의 모임 명함 컬러(public.cards.card_color — 참석자별 1행),
--    ③ Archive 스냅샷 안의 cardColor(card jsonb 안, 단일 출처)뿐입니다.
--
--  ── 개정 3 (2026-12-23, 짚희 2차 독립 검토 R-01 · R-02 · R-03 반영) ─────────
--  R-01 Archive CHECK 의 SQL NULL 처리
--   · archive_entries_card_color_valid_check 에 card->>'cardColor' IS NOT NULL 를 명시하고,
--     jsonb_typeof(card) = 'object' · jsonb_typeof(card->'cardColor') = 'string' 검증을 추가했습니다.
--     (CHECK 는 FALSE 일 때만 거부하고 NULL 은 통과시키므로, 키 누락·JSON null·비객체 card 가
--      기존 식에서 NULL 로 흘러 통과하던 구멍을 막습니다.)
--   · 비객체 card 를 가진 preserved 레거시 행은 백필에서 not_consented 로 내리고 payload 를 NULL 로 정리합니다.
--  R-02 버전 충돌 검증 — p_expected_version 필수화
--   · tastecard_v3_set_card_color · tastecard_v3_set_my_gathering_card_color 둘 다
--     p_expected_version 이 NULL(생략 포함)이면 22023 / version_required,
--     음수면 22023 / invalid_input 로 거절합니다. (기본값 NULL 은 PostgREST 의 named-arg 해석과
--     함수 시그니처(text, integer)/(uuid, text, integer)를 그대로 두기 위해 유지하되, NULL 을
--     "검사 생략"으로 쓰지 않고 명시적 오류로 바꿨습니다.)
--   · 어댑터(v3/store-v3.js) · 목업(v3/mock/memory-adapter.js) · UI 는 numeric expectedVersion 을
--     항상 전달하며, 없으면 RPC 호출 전에 version_required 로 거절합니다.
--  R-03 모임 상태 경쟁 조건 — 잠금 순서 통일
--   · tastecard_v3_set_my_gathering_card_color 의 잠금 순서를 v2.4 모임 관리 RPC 와 같은
--       gatherings(FOR UPDATE) → gathering_members(FOR UPDATE) → cards(FOR UPDATE)
--     로 통일했습니다. 상태·만료·멤버십·카드 검사는 모두 잠금 뒤에 합니다.
--   · tastecard_kick_member · tastecard_leave_gathering 도 같은 순서(멤버십 행을 카드보다 먼저 잠금)로
--     패치해 종료·삭제·강제퇴장·탈퇴·만료·명함 컬러 변경이 모두 gatherings 행에서 직렬화됩니다.
--     (권한 상실이 먼저 커밋되면 명함 컬러 변경은 절대 성공하지 않습니다 — 교착 0 · 권한 우회 0)
--
--  ── 개정 2 (2026-12-23, 짚희 독립 리뷰 P0-01 · P0-02 · P1-1..9 반영) ──────────
--  P0-01 모임 명함 컬러 소유권
--   · gatherings.room_card_color 컬럼과 모임 생성 상속 트리거를 없앴습니다.
--     (이전 초안이 만든 적이 없는 객체지만, 다른 draft 실행본이 남아 있을 수 있어 정리 구문을 둡니다)
--   · 모임 명함 컬러는 각 참석자의 개별 모임 명함 행(public.cards — gathering_id + owner_id)
--     의 card_color 에 저장합니다. 호스트/참석자 구분 없이 자기가 만든 모임 명함에만
--     자기 개인 컬러를 상속(카드 INSERT 시)하고, 이후에는 개인 컬러·다른 모임의 모임 컬러와
--     서로 100% 독립입니다. 누구도(호스트 포함) 다른 참석자의 모임 명함 색을 바꿀 수 없습니다.
--   · 모임 명함 색 변경 RPC(tastecard_v3_set_my_gathering_card_color)는
--     auth.uid()(익명 게스트 포함 — require_uid, require_permanent 아님),
--     활성 gathering_members 행, cards.owner_id = auth.uid() 인 자기 행만 갱신합니다.
--     → 정식 v3 계정이 아니어도 모임 참여자면 자기 모임 명함 색을 바꿀 수 있습니다.
--   · 컬러 값 규칙(클라이언트 v3/theme.js · 어댑터 v3/store-v3.js 와 동일):
--       프리셋 9종 'Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'
--       또는 6자리 HEX ^#[0-9A-Fa-f]{6}$ 만 허용 · HEX 는 대문자 정규화 · 잘못된 값 invalid_input(22023)
--       프리셋 이름은 대소문자·공백·_·- 를 무시하고 정규 이름으로 정규화합니다.
--   · 기본값: 프리셋 'Ivory'(#FFFDF8). 레거시 카드 테마 theme='obsidian' 은 'Obsidian' 으로 백필.
--
--  P0-02 Archive 파기 정합성 — 단일 출처(single source of truth)
--   · Archive 스냅샷 색은 **card jsonb 안의 cardColor 하나만** 둡니다. 별도 컬럼을 두지 않습니다.
--     이유: (1) 색은 조회 조건·인덱스·정렬에 쓰지 않는 표현 값이라 컬럼/인덱스 이점이 없고,
--           (2) card jsonb 와 별도 컬럼이 이중 저장되면 파기·갱신 시 어긋날 수 있으며,
--           (3) card = null 로 파기하면 payload 와 색이 원자적으로 함께 사라집니다.
--     UI(v3/ui/card-view.js colorOf)는 이미 `card.cardColor` 를 읽습니다.
--   · DB CHECK 2개로 강제합니다.
--       archive_entries_purged_payload_check : card_status <> 'preserved' 이면
--           card·handle·name_ko·name_en·card_updated_at 모두 NULL (not_consented/revoked/purged 는 값 보존 불가)
--       archive_entries_card_color_valid_check : card_status = 'preserved' 이면 card 가 있고
--           card->>'cardColor' 가 프리셋 9종 또는 ^#[0-9A-Fa-f]{6}$ 여야 함
--   · 파기 경로 3개 모두 개정 함수로 보장합니다.
--       (a) 동의 철회 tastecard_v3_set_archive_consent  → card=null, card_status='revoked'
--       (b) 명함 삭제 tastecard_v3_delete_my_profile    → card=null, card_status='purged'
--       (c) 차단      tastecard_v3_block_user           → Archive 행 자체를 삭제(기존 함수, 변경 없음)
--   · 동의 철회 ↔ 스냅샷 생성 경쟁 조건: Stage 3.1 의 tastecard_v3_lock_archive_subject 로
--     같은 줄에 서게 합니다(archive_from_relationship · set_archive_consent · delete_my_profile 유지).
--   · 잠금 순서 고정: tastecard_v3_unfollow · tastecard_v3_remove_follower 도
--     '쌍 잠금 → 명함 주인 잠금 → follows 행 삭제' 순서로 패치합니다. 이 순서가 없으면
--     delete_my_profile(명함 주인 잠금 → follows 삭제)와 진짜 동시 실행 시 교착이 나고
--     교착으로 삭제가 롤백되면 preserved 스냅샷이 남습니다(로컬 PostgreSQL 12+6회 검증).
--
--  P1 반영
--   · P1-1 최소 공개 프로필(minimal·request_stage·이름 검색·차단)에는 cardColor 키가 없습니다.
--          card_json(uuid,false) 에도 cardColor 를 넣지 않습니다. 승인된 팔로워(following)에게만 표시.
--   · P1-2 profile.save(tastecard_v3_save_profile_card) 와 set_card_color 는 같은 정규화 함수
--          (tastecard_v3_normalize_card_color)를 쓰고, 같은 반환 DTO(card_json || {ok, created}) ·
--          같은 version 필드를 돌려줍니다.
--   · P1-3 낙관적 동시성: 개인 명함 컬러는 profile_cards.version, 모임 명함 컬러는
--          cards.card_color_version 을 확인(expected)하고 성공 시 +1 합니다. 오래된 버전은
--          {ok:false, hint:'version_conflict', serverVersion, serverCard|serverCardColor} 로 거절.
--   · P1-6 모든 신규 함수 SECURITY DEFINER + SET search_path = public, pg_temp,
--          REVOKE ALL ... FROM PUBLIC, 의도한 역할에만 명시적 GRANT EXECUTE.
--          (익명 게스트도 authenticated 역할의 세션이므로 새 모임 명함 RPC 는 authenticated 에 부여)
--          cards/profile_cards/archive_entries/cards_view 는 SELECT 외 직접 쓰기 권한 회수.
--
--  롤백: 같은 폴더의 `stage4b3_theme_color_rollback_draft.sql` (모든 변경을 이전 상태로 되돌림)
-- ============================================================================


-- ============================================================================
-- 0. 이전 초안 잔재 정리 (멱등 · 이전 초안은 어떤 DB 에도 적용되지 않았음)
--    · 모임 전체 공용 색(gatherings.room_card_color)과 그 상속 트리거/ RPC 를 남기지 않습니다.
-- ============================================================================
alter table public.gatherings drop column if exists room_card_color;
drop trigger if exists tastecard_v3_gatherings_room_color_trg on public.gatherings;
drop function if exists public.tastecard_v3_gatherings_room_color();
drop function if exists public.tastecard_v3_set_room_card_color(uuid, text);
drop function if exists public.tastecard_v3_card_color_ok(text);


-- ============================================================================
-- 1. 컬러 정규화 헬퍼 (내부 전용)
--    · 프리셋 9종 이름(대소문자·공백·_·- 무시) → 정규 이름
--    · ^#[0-9A-Fa-f]{6}$ → 대문자 #RRGGBB
--    · 그 외(빈 문자열·null 포함) → null
-- ============================================================================
create or replace function public.tastecard_v3_normalize_card_color(p text)
returns text
language sql
immutable
security definer
set search_path = public, pg_temp
as $$
  select case
    when p is null then null
    when btrim(p) ~ '^#[0-9A-Fa-f]{6}$' then upper(btrim(p))
    else (
      select c.name
        from (values ('Ivory'), ('Obsidian'), ('Burgundy'), ('Sage'), ('Navy'),
                     ('Rose'), ('Sand'), ('Lavender'), ('Forest Green')) as c(name)
       where regexp_replace(lower(btrim(p)), '[[:space:]_-]+', '', 'g')
           = regexp_replace(lower(c.name), '[[:space:]_-]+', '', 'g')
       limit 1
    )
  end;
$$;
revoke all on function public.tastecard_v3_normalize_card_color(text) from public, anon, authenticated;


-- ============================================================================
-- 2. 컬럼 + CHECK + 백필
-- ============================================================================

-- 2-1) 개인 명함 컬러 (profile_cards)
alter table public.profile_cards add column if not exists card_color text;
-- 백필: 값이 없거나 잘못된 레거시 행 → theme='obsidian' 만 'Obsidian', 나머지는 'Ivory'.
update public.profile_cards
   set card_color = case when theme = 'obsidian' then 'Obsidian' else 'Ivory' end
 where card_color is null
    or not (card_color = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
            or card_color ~ '^#[0-9A-Fa-f]{6}$');
-- 소문자 HEX 는 대문자로 정규화(저장 규칙 일관성)
update public.profile_cards
   set card_color = upper(card_color)
 where card_color ~ '^#[0-9a-f]{6}$';
alter table public.profile_cards alter column card_color set default 'Ivory';
alter table public.profile_cards alter column card_color set not null;
alter table public.profile_cards drop constraint if exists profile_cards_card_color_check;
alter table public.profile_cards
  add constraint profile_cards_card_color_check
  check (
    card_color = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
    or card_color ~ '^#[0-9A-Fa-f]{6}$'
  );

-- 2-2) 참석자별 모임 명함 컬러 (public.cards — v2.4 공용 테이블 · 행 단위 소유)
--      · 기본값(default)을 두지 않습니다 — INSERT 시 BEFORE 트리거가
--        '그 카드 주인'의 현재 개인 컬러(profile_cards.card_color)를 복사하고,
--        프로필이 없는 익명 참석자는 'Ivory' 로 채웁니다.
--        (default 'Ivory' 를 두면 BEFORE 트리거가 "지정 안 됨"을 구분할 수 없어 상속이 꺾입니다)
--      · card_color_version 은 모임 명함 컬러 편집의 낙관적 동시성 버전입니다.
--      · 이후 개인 명함 컬러를 바꿔도 이 행은 건드리지 않습니다(100% 독립).
alter table public.cards add column if not exists card_color text;
alter table public.cards add column if not exists card_color_version int not null default 1;
-- 백필: 레거시 카드 행 → 그 주인의 개인 컬러(2-1 에서 백필됨), 프로필이 없으면 'Ivory'.
update public.cards c
   set card_color = coalesce(
         (select p.card_color from public.profile_cards p where p.user_id = c.owner_id),
         'Ivory')
 where c.card_color is null
    or not (c.card_color = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
            or c.card_color ~ '^#[0-9A-Fa-f]{6}$');
update public.cards
   set card_color = upper(card_color)
 where card_color ~ '^#[0-9a-f]{6}$';
alter table public.cards alter column card_color set not null;
alter table public.cards drop constraint if exists cards_card_color_check;
alter table public.cards
  add constraint cards_card_color_check
  check (
    card_color = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
    or card_color ~ '^#[0-9A-Fa-f]{6}$'
  );
alter table public.cards drop constraint if exists cards_card_color_version_check;
alter table public.cards
  add constraint cards_card_color_version_check check (card_color_version >= 1);

-- 2-2b) 카드 INSERT 시 주인의 개인 컬러 상속 (모임 생성/참여 뒤 자기 카드를 처음 만들 때)
--       · 호스트·일반 참석자 구분 없음. 주인(owner_id)의 profile_cards.card_color 만 봅니다.
--       · 카드가 이미 있고 UPDATE 로 바뀌는 경우(ON CONFLICT DO UPDATE 등)는 트리거가 값을
--         덮지 않습니다 — 컬러는 set_my_gathering_card_color 로만 바뀝니다.
create or replace function public.tastecard_v3_cards_card_color_default()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  if new.card_color is null then
    new.card_color := coalesce(
      (select p.card_color from public.profile_cards p where p.user_id = new.owner_id),
      'Ivory'
    );
  end if;
  if new.card_color ~ '^#[0-9a-f]{6}$' then
    new.card_color := upper(new.card_color);
  end if;
  if new.card_color_version is null then
    new.card_color_version := 1;
  end if;
  return new;
end;
$$;
revoke all on function public.tastecard_v3_cards_card_color_default() from public, anon, authenticated;
drop trigger if exists tastecard_v3_cards_card_color_trg on public.cards;
create trigger tastecard_v3_cards_card_color_trg
  before insert on public.cards
  for each row execute function public.tastecard_v3_cards_card_color_default();

-- 2-3) Archive 스냅샷 색 — 별도 컬럼 없이 card jsonb 안의 cardColor 만 씁니다(단일 출처).
--      · 레거시 preserved 행: cardColor 가 없거나 잘못되면 card.theme 에서 유도해 넣습니다.
--      · [R-01] preserved 인데 card 가 JSON 객체가 아니면(배열·문자열·숫자·불리언·JSON null)
--        옮길 cardColor 가 없으므로 비정상 레거시 행으로 보고 not_consented 로 내리며 payload 를 NULL 로 정리합니다.
--      · preserved 가 아닌 행은 payload·이름·핸들·시각을 모두 NULL 로 정규화합니다(파기 강제).
--      · preserved 인데 card 가 없는 비정상 레거시 행은 not_consented 로 내립니다.
update public.archive_entries a
   set card = jsonb_set(
         a.card, '{cardColor}',
         to_jsonb(case
           when jsonb_typeof(a.card -> 'cardColor') = 'string'
                and (a.card ->> 'cardColor') ~ '^#[0-9A-Fa-f]{6}$' then upper(a.card ->> 'cardColor')
           when jsonb_typeof(a.card -> 'cardColor') = 'string'
                and (a.card ->> 'cardColor') = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
             then a.card ->> 'cardColor'
           when (a.card ->> 'theme') = 'obsidian' then 'Obsidian'
           else 'Ivory'
         end))
 where a.card_status = 'preserved' and a.card is not null
   and jsonb_typeof(a.card) = 'object';
update public.archive_entries
   set card_status = 'not_consented'
 where card_status = 'preserved'
   and (card is null or jsonb_typeof(card) <> 'object');
update public.archive_entries
   set card = null, handle = null, name_ko = null, name_en = null, card_updated_at = null
 where card_status <> 'preserved'
   and (card is not null or handle is not null or name_ko is not null
        or name_en is not null or card_updated_at is not null);

-- 보존(preserved)만 명함 payload 를 가질 수 있고, 그 안의 cardColor 는 반드시 존재하는 문자열이어야 하며
-- 프리셋 9종 또는 ^#[0-9A-Fa-f]{6}$ 여야 합니다.
-- [R-01] SQL 3값 논리(NULL) 함정 수정:
--   CHECK 는 FALSE 일 때만 거부하고 NULL(UNKNOWN)은 통과시킵니다.
--   기존 식은 card->>'cardColor' 가 SQL NULL 인 경우(키 누락·JSON null·card 가 비객체)
--   `NULL = any(...)` / `NULL ~ ...` 가 NULL 이 되어 CHECK 를 그대로 통과했습니다.
--   이제 card->>'cardColor' IS NOT NULL · jsonb_typeof(card) = 'object' ·
--   jsonb_typeof(card->'cardColor') = 'string' 을 명시해 NULL 이 FALSE 로 떨어지게 하고,
--   그 뒤에 값 검사(프리셋 9종 / 6자리 HEX)를 겁니다.
alter table public.archive_entries drop constraint if exists archive_entries_card_color_valid_check;
alter table public.archive_entries
  add constraint archive_entries_card_color_valid_check
  check (
    card_status <> 'preserved'
    or (
      card is not null
      and jsonb_typeof(card) = 'object'
      and (card -> 'cardColor') is not null              -- 키 존재(JSON null 은 아래 타입 검사에서 거른다)
      and jsonb_typeof(card -> 'cardColor') = 'string'   -- cardColor 는 문자열 타입만
      and (card ->> 'cardColor') is not null             -- SQL NULL 명시 차단
      and (
        (card ->> 'cardColor') = any (array['Ivory','Obsidian','Burgundy','Sage','Navy','Rose','Sand','Lavender','Forest Green'])
        or (card ->> 'cardColor') ~ '^#[0-9A-Fa-f]{6}$'
      )
    )
  );
-- not_consented · revoked · purged 는 명함 payload·색·이름·핸들·시각을 보존할 수 없습니다.
alter table public.archive_entries drop constraint if exists archive_entries_purged_payload_check;
alter table public.archive_entries
  add constraint archive_entries_purged_payload_check
  check (
    card_status = 'preserved'
    or (card is null and handle is null and name_ko is null and name_en is null and card_updated_at is null)
  );


-- ============================================================================
-- 3. 카드 JSON 헬퍼 + 공개 프로필 패치 (P1-1 · P1-2)
-- ============================================================================

/** [PATCH] tastecard_v3_card_json — 전체 보기(p_full=true)에만 cardColor(최상위·card 안)를 싣습니다.
 *  P1-1: 최소 보기(p_full=false)에는 cardColor 키를 만들지 않습니다. */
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
      'noAlcohol', c.no_alcohol, 'role', c.role, 'theme', c.theme,
      'cardColor', c.card_color
    ) else jsonb_build_object(
      'nameKo', c.name_ko, 'nameEn', c.name_en,
      'noAlcohol', c.no_alcohol, 'theme', c.theme
    ) end,
    'displayName', jsonb_build_object('ko', c.name_ko, 'en', c.name_en)
  ) || case when p_full then jsonb_build_object('cardColor', c.card_color) else '{}'::jsonb end
  from public.profile_cards c
  where c.user_id = p;
$$;
revoke all on function public.tastecard_v3_card_json(uuid, boolean) from public, anon, authenticated;


/** [PATCH] tastecard_v3_save_profile_card — p_card.cardColor 검증·정규화, 카드 저장과 같은
 *  version 증분, set_card_color 와 동일한 반환 DTO(card_json || {ok, created}).
 *  · cardColor 키가 없거나 null 이면 기존 색을 유지합니다(신규 생성은 'Ivory').
 *  · 값이 있으면 normalize_card_color 로만 통과 — 실패 시 invalid_input(22023). */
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
  v_color text := null;
begin
  perform public.tastecard_v3_touch_user(auth.uid());
  if p_card is null or jsonb_typeof(p_card) <> 'object' then
    raise exception '명함 데이터가 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;
  if octet_length(p_card::text) > 8192 then
    raise exception '입력한 내용이 너무 큽니다. 항목을 조금 줄여 주세요.'
      using errcode = '22023', hint = 'payload_too_large';
  end if;

  -- Stage 4B.3 — cardColor 검증(set_card_color 와 같은 규칙·같은 정규화)
  if p_card ? 'cardColor' and jsonb_typeof(p_card -> 'cardColor') <> 'null' then
    if jsonb_typeof(p_card -> 'cardColor') <> 'string' then
      raise exception '명함 컬러는 프리셋 9종 또는 6자리 HEX(#RRGGBB)만 허용합니다.'
        using errcode = '22023', hint = 'invalid_input';
    end if;
    v_color := public.tastecard_v3_normalize_card_color(p_card ->> 'cardColor');
    if v_color is null then
      raise exception '명함 컬러는 프리셋 9종 또는 6자리 HEX(#RRGGBB)만 허용합니다.'
        using errcode = '22023', hint = 'invalid_input';
    end if;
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
      drink_preferences, no_alcohol, role, theme, card_color, version, adult_confirmed, adult_confirmed_at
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
      coalesce(v_color, 'Ivory'),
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
    card_color = coalesce(v_color, c.card_color),
    version = c.version + 1,
    updated_at = now()
  where c.user_id = v_uid
  returning c.version into v_version;

  perform public.tastecard_v3_log_event('profile_updated', v_uid, v_uid,
                                        jsonb_build_object('version', v_version));
  return public.tastecard_v3_card_json(v_uid, true) || jsonb_build_object('ok', true, 'created', false);
end;
$$;
revoke all on function public.tastecard_v3_save_profile_card(jsonb, integer, boolean, text) from public, anon;
grant execute on function public.tastecard_v3_save_profile_card(jsonb, integer, boolean, text) to authenticated;


/** [PATCH] tastecard_v3_get_my_profile — 내 명함에 cardColor(최상위·card) 추가. */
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
    'cardColor', v_profile.card_color,
    'searchable', v_profile.searchable,
    'searchableExplicit', v_profile.searchable_explicit,
    'searchPolicy', public.tastecard_v3_search_policy(),
    'adultConfirmed', v_profile.adult_confirmed,
    'card', jsonb_build_object(
      'nameKo', v_profile.name_ko, 'nameEn', v_profile.name_en,
      'likes', to_jsonb(v_profile.likes), 'avoids', to_jsonb(v_profile.avoids),
      'notes', to_jsonb(v_profile.notes), 'into', to_jsonb(v_profile."into"),
      'regions', to_jsonb(v_profile.regions), 'drinkPrefs', to_jsonb(v_profile.drink_preferences),
      'noAlcohol', v_profile.no_alcohol, 'role', v_profile.role, 'theme', v_profile.theme,
      'cardColor', v_profile.card_color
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
revoke all on function public.tastecard_v3_get_my_profile() from public, anon;
grant execute on function public.tastecard_v3_get_my_profile() to authenticated;


-- ============================================================================
-- 4. 개인 명함 컬러 RPC (P1-2 · P1-3) — save_profile_card 와 같은 검증·같은 DTO
-- ============================================================================
/** 개인 명함 컬러 설정. 프리셋 9종 또는 #RRGGBB(대문자 정규화). 정식 계정만.
 *  · R-02: p_expected_version 은 필수입니다. NULL(생략 포함) → 22023 / version_required ·
 *          음수 → 22023 / invalid_input. "검사 생략" 경로는 없습니다.
 *  · 현재 version 과 다르면 version_conflict(DB 불변). 성공 시 version +1,
 *    save_profile_card 와 **같은 DTO**(card_json || {ok, created}). */
create or replace function public.tastecard_v3_set_card_color(
  p_card_color text,
  p_expected_version int default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_permanent();
  v_color text;
  v_row public.profile_cards;
begin
  -- R-02: 기대 버전 필수(생략 = NULL · 음수 거절). 시그니처는 그대로 두고 NULL 을 명시적 오류로 바꿉니다.
  if p_expected_version is null then
    raise exception '기대 버전(p_expected_version)은 필수입니다.' using errcode = '22023', hint = 'version_required';
  end if;
  if p_expected_version < 0 then
    raise exception '기대 버전이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;

  v_color := public.tastecard_v3_normalize_card_color(p_card_color);
  if v_color is null then
    raise exception '명함 컬러는 프리셋 9종 또는 6자리 HEX(#RRGGBB)만 허용합니다.'
      using errcode = '22023', hint = 'invalid_input';
  end if;
  perform public.tastecard_v3_touch_user(auth.uid());

  select * into v_row from public.profile_cards c where c.user_id = v_uid for update;
  if v_row.user_id is null then
    raise exception '먼저 내 명함을 만들어 주세요.' using errcode = 'P0001', hint = 'profile_required';
  end if;
  if p_expected_version <> v_row.version then
    return jsonb_build_object('ok', false, 'hint', 'version_conflict',
                              'serverVersion', v_row.version,
                              'serverCard', public.tastecard_v3_card_json(v_uid, true));
  end if;

  update public.profile_cards c
     set card_color = v_color,
         version = c.version + 1,
         updated_at = now()
   where c.user_id = v_uid;

  return public.tastecard_v3_card_json(v_uid, true) || jsonb_build_object('ok', true, 'created', false);
end;
$$;
revoke all on function public.tastecard_v3_set_card_color(text, integer) from public, anon;
grant execute on function public.tastecard_v3_set_card_color(text, integer) to authenticated;


-- ============================================================================
-- 5. 참석자별 모임 명함 컬러 RPC (P0-01 · P1-3 · P1-6)
-- ============================================================================
/** 내 모임 명함(이 모임의 '내 카드' 행) 색만 바꿉니다.
 *  · 정식 계정 전용이 아닙니다 — require_uid(익명 게스트 허용). 익명 참여 정책 유지.
 *  · R-02: p_expected_version 은 필수입니다. NULL(생략 포함) → 22023 / version_required ·
 *          음수 → 22023 / invalid_input. 현재 card_color_version 과 다르면 version_conflict.
 *  · R-03: 잠금 순서를 v2.4 모임 관리 RPC 와 통일합니다 —
 *      gatherings(FOR UPDATE) → gathering_members(FOR UPDATE) → cards(FOR UPDATE).
 *    종료(tastecard_close_gathering) · 삭제(tastecard_delete_gathering) · 강제퇴장
 *    (tastecard_kick_member) · 자발적 탈퇴(tastecard_leave_gathering) · 만료(expires_at) 와
 *    같은 gatherings 행에서 직렬화되므로, 권한 상실이 먼저 커밋되면 이 함수는 절대 성공하지 않습니다.
 *    상태·만료·멤버십·카드 검사는 모두 잠금을 잡은 뒤에 합니다. */
create or replace function public.tastecard_v3_set_my_gathering_card_color(
  p_gathering uuid,
  p_card_color text,
  p_expected_version int default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_uid();
  v_color text;
  v_g public.gatherings;
  v_m public.gathering_members;
  v_card public.cards;
begin
  -- R-02: 기대 버전 필수(생략 = NULL · 음수 거절)
  if p_expected_version is null then
    raise exception '기대 버전(p_expected_version)은 필수입니다.' using errcode = '22023', hint = 'version_required';
  end if;
  if p_expected_version < 0 then
    raise exception '기대 버전이 올바르지 않습니다.' using errcode = '22023', hint = 'invalid_input';
  end if;

  v_color := public.tastecard_v3_normalize_card_color(p_card_color);
  if v_color is null then
    raise exception '모임 명함 컬러는 프리셋 9종 또는 6자리 HEX(#RRGGBB)만 허용합니다.'
      using errcode = '22023', hint = 'invalid_input';
  end if;

  -- R-03 잠금 순서 1: 모임방 (v2.4 모임 관리 RPC 와 같은 행 잠금 — 종료·삭제·강제퇴장·탈퇴·만료와 직렬화)
  select * into v_g from public.gatherings g where g.id = p_gathering for update;
  if v_g.id is null then
    raise exception '모임을 찾을 수 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;

  -- R-03 잠금 순서 2: 멤버십 (tastecard_save_card · tastecard_set_consent 와 같은 순서)
  select * into v_m from public.gathering_members m
    where m.gathering_id = p_gathering and m.user_id = v_uid
      for update;
  if v_m.user_id is null then
    raise exception '모임방에 참여한 사람만 모임 명함을 바꿀 수 있습니다.'
      using errcode = '42501', hint = 'not_member';
  end if;

  if v_g.status <> 'active' then
    raise exception '종료된 모임방에서는 모임 명함을 바꿀 수 없습니다.'
      using errcode = 'P0001', hint = 'gathering_closed';
  end if;
  if v_g.expires_at <= now() then
    raise exception '만료된 모임방에서는 모임 명함을 바꿀 수 없습니다.'
      using errcode = 'P0001', hint = 'gathering_expired';
  end if;

  -- R-03 잠금 순서 3: 실제 소유 행만(owner_id = auth.uid()) — 다른 참석자 행은 조회조차 하지 않습니다.
  select * into v_card from public.cards c
    where c.gathering_id = p_gathering and c.owner_id = v_uid
      for update;
  if v_card.id is null then
    raise exception '이 모임에 저장된 내 명함이 없습니다.' using errcode = 'P0001', hint = 'not_found';
  end if;

  if p_expected_version <> v_card.card_color_version then
    return jsonb_build_object('ok', false, 'hint', 'version_conflict',
                              'serverVersion', v_card.card_color_version,
                              'serverCardColor', v_card.card_color);
  end if;

  update public.cards c
     set card_color = v_color,
         card_color_version = c.card_color_version + 1,
         updated_at = now()
   where c.id = v_card.id and c.owner_id = v_uid;

  return jsonb_build_object(
    'ok', true,
    'gatheringId', p_gathering,
    'cardColor', v_color,
    'version', v_card.card_color_version + 1
  );
end;
$$;
revoke all on function public.tastecard_v3_set_my_gathering_card_color(uuid, text, integer) from public, anon;
grant execute on function public.tastecard_v3_set_my_gathering_card_color(uuid, text, integer) to authenticated;


-- ============================================================================
-- 6. 상대 프로필 · 명함첩 · 모임 카드 · 모임 목록 패치 (P1-1 · P0-01)
-- ============================================================================

/** [PATCH] tastecard_v3_get_shared_profile — following 뷰에만 cardColor 를 싣습니다.
 *  P1-1: minimal · request_stage(요청 대기) 뷰에는 cardColor 키를 만들지 않습니다(기존 형태 유지). */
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
      'cardColor', v_profile.card_color,
      'card', jsonb_build_object(
        'nameKo', v_profile.name_ko, 'nameEn', v_profile.name_en,
        'likes', to_jsonb(v_profile.likes), 'avoids', to_jsonb(v_profile.avoids),
        'notes', to_jsonb(v_profile.notes), 'into', to_jsonb(v_profile."into"),
        'regions', to_jsonb(v_profile.regions), 'drinkPrefs', to_jsonb(v_profile.drink_preferences),
        'noAlcohol', v_profile.no_alcohol, 'role', v_profile.role, 'theme', v_profile.theme,
        'cardColor', v_profile.card_color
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
revoke all on function public.tastecard_v3_get_shared_profile(uuid) from public, anon;
grant execute on function public.tastecard_v3_get_shared_profile(uuid) to authenticated;


/** [PATCH] tastecard_v3_list_following — 승인된 팔로워 목록의 card 에 cardColor 추가. */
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
                 'noAlcohol', c.no_alcohol, 'theme', c.theme, 'cardColor', c.card_color),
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
revoke all on function public.tastecard_v3_list_following(text, uuid[], text, integer, integer) from public, anon;
grant execute on function public.tastecard_v3_list_following(text, uuid[], text, integer, integer) to authenticated;


/** [PATCH] tastecard_v3_get_my_gathering_card — cardColor · version(card_color_version) 추가.
 *  · 익명 게스트도 자기 모임 카드 사본을 읽을 수 있게 require_uid 로 바꿉니다(정식 전용 아님). */
create or replace function public.tastecard_v3_get_my_gathering_card(p_gathering uuid)
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_v3_require_uid();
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
    'cardColor', v_card.card_color,
    'version', v_card.card_color_version,
    'card', jsonb_build_object(
      'nameKo', v_card.name_ko, 'nameEn', v_card.name_en,
      'likes', to_jsonb(v_card.likes), 'avoids', to_jsonb(v_card.avoids),
      'notes', to_jsonb(v_card.notes), 'into', to_jsonb(v_card."into"),
      'regions', to_jsonb(v_card.regions), 'drinkPrefs', to_jsonb(v_card.drink_preferences),
      'noAlcohol', v_card.no_alcohol, 'role', v_card.role, 'theme', v_card.theme,
      'cardColor', v_card.card_color
    )
  );
end;
$$;
revoke all on function public.tastecard_v3_get_my_gathering_card(uuid) from public, anon;
grant execute on function public.tastecard_v3_get_my_gathering_card(uuid) to authenticated;


/** [PATCH] tastecard_v3_list_gatherings — 항목에 내 모임 명함 색(myCardColor) · 버전 추가.
 *  · 모임 전체 공용 roomCardColor 는 없습니다. 호출자(v_uid) 자신의 cards 행에서만 읽습니다. */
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


-- ============================================================================
-- 7. Archive 파기 정합성 RPC 패치 (P0-02)
--    · 색은 card jsonb 안 cardColor 하나만(단일 출처).
--    · 파기(동의 철회·명함 삭제·차단)는 card = null 로 payload 와 색을 함께 지웁니다.
--    · Stage 3.1 lock_archive_subject 로 동의 철회 ↔ 스냅샷 생성 경쟁을 직렬화합니다.
-- ============================================================================

/** [PATCH] tastecard_v3_archive_from_relationship — 보존 스냅샷 card jsonb 에 cardColor 고정.
 *  · 보존 동의가 있고 카드가 있을 때만 card(=cardColor 포함)를 저장합니다.
 *  · 보존 동의 없음/카드 없음은 card=null·not_consented (색 없음). */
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
        'noAlcohol', v_card.no_alcohol, 'role', v_card.role, 'theme', v_card.theme,
        'cardColor', v_card.card_color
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
    -- 동의가 없어도 "관계가 끝났다"는 사실과 내 메모·그룹은 남깁니다(상대 개인정보·색은 보관 안 함).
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
revoke all on function public.tastecard_v3_archive_from_relationship(uuid, uuid, text) from public, anon, authenticated;


/** [PATCH] tastecard_v3_set_archive_consent — 동의 철회 시 스냅샷 파기(card=null → 색도 함께 null).
 *  · lock_archive_subject 로 동시 스냅샷 생성을 막고, card_status='revoked' 로 내립니다. */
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
    -- card=null 이 payload 와 cardColor(색)를 함께 지웁니다(단일 출처).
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
revoke all on function public.tastecard_v3_set_archive_consent(boolean, text) from public, anon;
grant execute on function public.tastecard_v3_set_archive_consent(boolean, text) to authenticated;


/** [PATCH] tastecard_v3_delete_my_profile — 명함 삭제 시 내 스냅샷 파기(card=null → 색도 null).
 *  · lock_archive_subject 유지(동시 스냅샷 생성 차단). card_status='purged'. */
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
  -- Archive 생성(동의 읽기·스냅샷 쓰기)과 직렬화 — 삭제 뒤 만들어지는 스냅샷을 막습니다.
  perform public.tastecard_v3_lock_archive_subject(v_uid);
  perform public.tastecard_v3_log_event('account_data_deleted', v_uid, v_uid, '{}'::jsonb);

  delete from public.contact_group_members where owner_id = v_uid;
  delete from public.contact_groups where owner_id = v_uid;
  delete from public.personal_notes where owner_id = v_uid or followee_id = v_uid;
  delete from public.blocks where blocker_id = v_uid or blocked_id = v_uid;
  delete from public.follow_requests where requester_id = v_uid or target_id = v_uid; -- intros CASCADE
  delete from public.follows where follower_id = v_uid or followee_id = v_uid;       -- permissions CASCADE
  delete from public.account_recovery_codes where user_id = v_uid;
  delete from public.recovery_tickets where user_id = v_uid;
  -- Archive: 내 명함 스냅샷(payload·cardColor 포함)을 모두 지우고, 내가 보관한 사본도 지웁니다.
  update public.archive_entries a
     set card = null, handle = null, name_ko = null, name_en = null,
         card_updated_at = null, card_status = 'purged', updated_at = now()
   where a.subject_id = v_uid and a.card_status <> 'purged';
  delete from public.archive_entries a where a.owner_id = v_uid;
  delete from public.archive_consents c where c.user_id = v_uid;
  delete from public.profile_sensitive where user_id = v_uid;
  delete from public.profile_cards where user_id = v_uid;

  return jsonb_build_object('ok', true, 'deleted', true);
end;
$$;
revoke all on function public.tastecard_v3_delete_my_profile(boolean) from public, anon;
grant execute on function public.tastecard_v3_delete_my_profile(boolean) to authenticated;


/** [PATCH] tastecard_v3_unfollow — 잠금 순서 고정: 쌍 잠금 → 명함 주인 잠금 → follows 행 삭제.
 *  P0-02: 이 순서가 없으면 명함 삭제(delete_my_profile: 명함 주인 잠금 → follows 삭제)와
 *  진짜로 동시에 실행될 때 교착(advisory lock ↔ follows 행 잠금)이 나고,
 *  교착으로 삭제가 롤백되면 preserved 스냅샷이 남을 수 있습니다.
 *  (Stage 3.1 잠금 순서 규칙에 맞춰 archive_from_relationship 전에 주인 잠금을 먼저 잡습니다) */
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
  perform public.tastecard_v3_lock_archive_subject(p_target);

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
revoke all on function public.tastecard_v3_unfollow(uuid) from public, anon;
grant execute on function public.tastecard_v3_unfollow(uuid) to authenticated;

/** [PATCH] tastecard_v3_remove_follower — 위와 같은 잠금 순서(쌍 잠금 → 명함 주인 잠금 → follows 삭제). */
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
  perform public.tastecard_v3_lock_archive_subject(p_follower);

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
revoke all on function public.tastecard_v3_remove_follower(uuid) from public, anon;
grant execute on function public.tastecard_v3_remove_follower(uuid) to authenticated;


-- ============================================================================
-- 7b. [R-03] 모임 관리 RPC 잠금 순서 통일 — 강제퇴장 · 자발적 탈퇴
--    · v2.4 모임 관리 RPC 의 잠금 순서(gatherings 행 → gathering_members 행 → cards/민감정보 행)에
--      맞춰, 멤버십 행을 카드/민감정보보다 먼저 FOR UPDATE 로 잠급니다.
--      (기존 tastecard_save_card · tastecard_set_consent 는 이미 이 순서입니다.)
--    · 종료(tastecard_close_gathering) · 삭제(tastecard_delete_gathering) · 만료(expires_at) 는
--      gatherings 행을 먼저 잠그고, 명함 컬러 변경(tastecard_v3_set_my_gathering_card_color) 도
--      이제 gatherings → gathering_members → cards 순서로 잠급니다 → 모두 같은 줄에서 직렬화됩니다.
--    · 동작·반환 값은 기존과 같습니다(잠금 순서만 보강).
-- ============================================================================

/** [PATCH R-03] tastecard_kick_member — 잠금 순서: gatherings → gathering_members → cards/민감정보. */
create or replace function public.tastecard_kick_member(p_gathering uuid, p_target_user uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  m public.gathering_members;
  v_count int := 0;
  v_token text;
begin
  -- 잠금 순서 1: 모임방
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

  -- 잠금 순서 2: 멤버십(대상) — 카드·민감정보를 지우기 전에 멤버십 행을 먼저 잠급니다.
  select * into m
    from public.gathering_members
   where gathering_id = g.id and user_id = p_target_user
     for update;
  if not found then
    raise exception '모임방에 없는 참석자입니다.' using errcode = 'P0002', hint = 'target_not_member';
  end if;

  -- 1) 차단 등록
  insert into public.gathering_bans (gathering_id, user_id, banned_at, banned_by)
  values (g.id, p_target_user, now(), v_uid)
  on conflict (gathering_id, user_id) do nothing;

  -- 2) 잠금 순서 3: 카드·민감정보 삭제 (멤버 삭제 cascade 와 별개로 명시)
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
revoke all on function public.tastecard_kick_member(uuid, uuid) from public, anon;
grant execute on function public.tastecard_kick_member(uuid, uuid) to authenticated;

/** [PATCH R-03] tastecard_leave_gathering — 잠금 순서: gatherings → gathering_members → cards. */
create or replace function public.tastecard_leave_gathering(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  m public.gathering_members;
  v_count int := 0;
begin
  -- 잠금 순서 1: 모임방
  select * into g from public.gatherings where id = p_gathering for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if g.owner_id = v_uid then
    raise exception '방장은 모임을 나갈 수 없습니다. 모임을 종료하거나 삭제해 주세요.' using errcode = '42501', hint = 'host_cannot_leave';
  end if;

  -- 잠금 순서 2: 멤버십(본인) — 카드를 지우기 전에 멤버십 행을 먼저 잠급니다.
  select * into m
    from public.gathering_members
   where gathering_id = g.id and user_id = v_uid
     for update;
  if not found then
    raise exception '모임방에 참여한 사람만 나갈 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  -- 잠금 순서 3: 카드
  delete from public.cards where gathering_id = g.id and owner_id = v_uid;
  get diagnostics v_count = row_count;
  delete from public.gathering_members where gathering_id = g.id and user_id = v_uid;

  return jsonb_build_object('gathering_id', g.id, 'left', true, 'cards_deleted', v_count);
end;
$$;
revoke all on function public.tastecard_leave_gathering(uuid) from public, anon;
grant execute on function public.tastecard_leave_gathering(uuid) to authenticated;


-- ============================================================================
-- 8. cards_view — 참석자별 모임 명함 색(card_color)을 회원 열람 뷰에 추가
--    · security_invoker 유지 → 기존 RLS(모임원·차단 강제)가 그대로 적용됩니다.
-- ============================================================================
create or replace view public.cards_view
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
  c.updated_at,
  c.card_color
from public.cards c
left join public.card_contact ct on ct.card_id = c.id
left join public.card_allergy ca on ca.card_id = c.id;
revoke all on public.cards_view from public, anon, authenticated;
grant select on public.cards_view to authenticated;


-- ============================================================================
-- 9. 직접 테이블/컬럼 쓰기 차단 재확인 (P1-6)
--    · 컬러 변경은 새 RPC 로만. 클라이언트 직접 UPDATE/INSERT 는 권한 자체가 없습니다.
-- ============================================================================
revoke all on public.cards from anon, authenticated;
grant select on public.cards to authenticated;
revoke all on public.profile_cards from anon, authenticated;
grant select on public.profile_cards to authenticated;
revoke all on public.archive_entries from anon, authenticated;
grant select on public.archive_entries to authenticated;


-- ============================================================================
-- 10. 검증 SQL (적용 뒤 수동 확인용 · 실행 결과를 기록에 남길 것)
-- ============================================================================
-- select column_name, data_type, is_nullable, column_default
--   from information_schema.columns
--  where table_schema = 'public'
--    and (table_name, column_name) in (('profile_cards','card_color'), ('cards','card_color'),
--                                       ('cards','card_color_version'))
--  order by table_name, column_name;
--
-- select conname, pg_get_constraintdef(oid)
--   from pg_constraint
--  where conname in ('profile_cards_card_color_check','cards_card_color_check',
--                    'cards_card_color_version_check','archive_entries_card_color_valid_check',
--                    'archive_entries_purged_payload_check');
--
-- -- 모임 공용 컬럼·트리거가 없어야 합니다
-- select count(*) from information_schema.columns
--  where table_name='gatherings' and column_name='room_card_color';            -- 0
-- select count(*) from pg_trigger where tgname='tastecard_v3_gatherings_room_color_trg';  -- 0
--
-- -- 함수 권한
-- select p.proname, pg_get_function_identity_arguments(p.oid),
--        has_function_privilege('anon', p.oid, 'execute') as anon_ok,
--        has_function_privilege('authenticated', p.oid, 'execute') as auth_ok
--   from pg_proc p join pg_namespace n on n.oid=p.pronamespace
--  where n.nspname='public' and p.proname like 'tastecard_v3_%card_color%'
--     or p.proname in ('tastecard_v3_card_json','tastecard_v3_save_profile_card',
--                      'tastecard_v3_get_my_profile','tastecard_v3_get_shared_profile',
--                      'tastecard_v3_list_following','tastecard_v3_list_gatherings',
--                      'tastecard_v3_get_my_gathering_card','tastecard_v3_set_card_color',
--                      'tastecard_v3_set_my_gathering_card_color',
--                      'tastecard_v3_set_archive_consent','tastecard_v3_delete_my_profile',
--                      'tastecard_v3_archive_from_relationship')
--  order by 1,2;
--
-- -- 개인/모임 컬러 검증(정식·익명 세션 각각)
-- --   select public.tastecard_v3_set_card_color('#1b2430', 1);    → {ok:true, version:2, cardColor:'#1B2430', created:false}
-- --   select public.tastecard_v3_set_card_color('red', 1);           → 22023 / invalid_input
-- --   select public.tastecard_v3_set_card_color('Sage');            → 22023 / version_required  [R-02]
-- --   select public.tastecard_v3_set_my_gathering_card_color('<gid>', 'Sage', 1);  → {ok:true, cardColor:'Sage', version:N}
-- --   select public.tastecard_v3_set_my_gathering_card_color('<gid>', 'Sage', null); → 22023 / version_required [R-02]
-- --   다른 참석자/비멤버 세션 → 42501 / not_member · 오래된 expected_version → {ok:false, hint:'version_conflict'}
-- --   R-01: preserved 행에 cardColor 키 누락·JSON null·잘못된 타입·비객체 card 로 직접 INSERT/UPDATE → 23514 check_violation
-- --   R-03: 권한 상실(종료·삭제·강제퇴장·탈퇴·만료) 뒤 set_my → gathering_closed / not_found / not_member / gathering_expired
-- -- Archive: 언팔로우 뒤 archive_entries.card->>'cardColor' 가 시점 색인지,
-- --   동의 철회·명함 삭제 뒤 card 가 null(cardColor 없음) 인지 확인.
-- ============================================================================
