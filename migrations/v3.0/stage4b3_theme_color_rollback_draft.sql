-- ============================================================================
-- TasteCard v3 — Stage 4B.3 명함 컬러 마이그레이션 롤백 (초안)
-- ============================================================================
--  `migrations/v3.0/stage4b3_theme_color_draft.sql` 이 만든 모든 변경을 적용 전 상태로 되돌립니다.
--  · 대상: v3 전용 프로젝트(tastecard-seoul-v3) · 실제 Supabase DB 에는 아직 실행하지 않습니다.
--  · 새 함수·트리거·제약·컬럼을 지우고, 패치했던 함수 14개(v3 12개 + v2.4 tastecard_kick_member ·
--    tastecard_leave_gathering)와 cards_view 를 v3/schema_v3.sql · supabase_schema.sql 원래 정의로 복원한 뒤,
--    v2.4 이벤트 트리거가 회수한 실행 권한을 다시 부여합니다.
--  · 컬러 컬럼에 저장했던 값은 컬럼 삭제와 함께 사라집니다(되돌릴 수 없음 — 적용 전 스냅샷 권장).
-- ============================================================================

-- 1. 새로 만든 함수·트리거 정리
drop trigger if exists tastecard_v3_cards_card_color_trg on public.cards;
drop function if exists public.tastecard_v3_cards_card_color_default();
drop function if exists public.tastecard_v3_set_my_gathering_card_color(uuid, text, integer);
drop function if exists public.tastecard_v3_set_card_color(text, integer);
drop function if exists public.tastecard_v3_normalize_card_color(text);

-- 1b. 이전 초안(공용 모임 색)이 적용된 적이 있다면 그 잔재도 함께 정리
alter table public.gatherings drop column if exists room_card_color;
drop trigger if exists tastecard_v3_gatherings_room_color_trg on public.gatherings;
drop function if exists public.tastecard_v3_gatherings_room_color();
drop function if exists public.tastecard_v3_set_room_card_color(uuid, text);
drop function if exists public.tastecard_v3_card_color_ok(text);

-- 1c. cards_view 는 cards.card_color 에 의존하므로 컬럼을 지우기 전에 먼저 내립니다(5단계에서 원래 정의로 복원).
drop view if exists public.cards_view;

-- 2. 제약조건
alter table public.archive_entries drop constraint if exists archive_entries_purged_payload_check;
alter table public.archive_entries drop constraint if exists archive_entries_card_color_valid_check;
alter table public.cards drop constraint if exists cards_card_color_version_check;
alter table public.cards drop constraint if exists cards_card_color_check;
alter table public.profile_cards drop constraint if exists profile_cards_card_color_check;

-- 3. 컬럼 (추가했던 컬럼 삭제 · 타입/기본값/not null 원복은 컬럼 삭제로 함께 사라짐)
alter table public.archive_entries drop column if exists card_color;   -- 이전 초안 잔재 정리
alter table public.cards drop column if exists card_color;
alter table public.cards drop column if exists card_color_version;
alter table public.profile_cards drop column if exists card_color;

-- 4. 패치했던 함수(v3 12개 + R-03 v2.4 2개) — 원래 정의로 복원
-- 원래 정의 복원: public.tastecard_v3_card_json(uuid, boolean)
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

-- 원래 정의 복원: public.tastecard_v3_save_profile_card(jsonb, integer, boolean, text)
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

-- 원래 정의 복원: public.tastecard_v3_get_my_profile()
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

-- 원래 정의 복원: public.tastecard_v3_get_shared_profile(uuid)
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

-- 원래 정의 복원: public.tastecard_v3_get_my_gathering_card(uuid)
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

-- 원래 정의 복원: public.tastecard_v3_archive_from_relationship(uuid, uuid, text)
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

-- 원래 정의 복원: public.tastecard_v3_list_following(text, uuid[], text, integer, integer)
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

-- 원래 정의 복원: public.tastecard_v3_set_archive_consent(boolean, text)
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

-- 원래 정의 복원: public.tastecard_v3_remove_follower(uuid)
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

-- 원래 정의 복원: public.tastecard_kick_member(uuid, uuid)   [R-03 잠금 순서 패치 원복]
create or replace function public.tastecard_kick_member(p_gathering uuid, p_target_user uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  v_count int := 0;
  v_token text;
begin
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
  if not exists (
    select 1 from public.gathering_members m
     where m.gathering_id = g.id and m.user_id = p_target_user
  ) then
    raise exception '모임방에 없는 참석자입니다.' using errcode = 'P0002', hint = 'target_not_member';
  end if;

  -- 1) 차단 등록
  insert into public.gathering_bans (gathering_id, user_id, banned_at, banned_by)
  values (g.id, p_target_user, now(), v_uid)
  on conflict (gathering_id, user_id) do nothing;

  -- 2) 카드·민감정보 삭제 (멤버 삭제 cascade 와 별개로 명시)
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

-- 원래 정의 복원: public.tastecard_leave_gathering(uuid)   [R-03 잠금 순서 패치 원복]
create or replace function public.tastecard_leave_gathering(p_gathering uuid)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_uid uuid := public.tastecard_require_uid();
  g public.gatherings;
  v_count int := 0;
begin
  select * into g from public.gatherings where id = p_gathering for update;
  if not found then
    raise exception '모임방을 찾을 수 없습니다.' using errcode = 'P0002', hint = 'not_found';
  end if;
  if g.owner_id = v_uid then
    raise exception '방장은 모임을 나갈 수 없습니다. 모임을 종료하거나 삭제해 주세요.' using errcode = '42501', hint = 'host_cannot_leave';
  end if;
  if not exists (
    select 1 from public.gathering_members m
     where m.gathering_id = g.id and m.user_id = v_uid
  ) then
    raise exception '모임방에 참여한 사람만 나갈 수 있습니다.' using errcode = '42501', hint = 'not_member';
  end if;

  delete from public.cards where gathering_id = g.id and owner_id = v_uid;
  get diagnostics v_count = row_count;
  delete from public.gathering_members where gathering_id = g.id and user_id = v_uid;

  return jsonb_build_object('gathering_id', g.id, 'left', true, 'cards_deleted', v_count);
end;
$$;
-- 5. cards_view — supabase_schema.sql 원래 정의로 복원 (card_color 컬럼 없음)
create view public.cards_view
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
    -- 행이 없을 때: 주인에게는 '미입력', 다른 사람에게는 '비공개'로 구분합니다.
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
  c.updated_at
from public.cards c
left join public.card_contact ct on ct.card_id = c.id
left join public.card_allergy ca on ca.card_id = c.id;
revoke all on public.cards_view from public, anon, authenticated;
grant select on public.cards_view to authenticated;

-- 6. 실행 권한 복원 (CREATE OR REPLACE 가 v2.4 이벤트 트리거에 걸려 회수되므로 다시 부여)
revoke all on function public.tastecard_v3_card_json(uuid, boolean) from public, anon, authenticated;
revoke all on function public.tastecard_v3_archive_from_relationship(uuid, uuid, text) from public, anon, authenticated;

revoke all on function public.tastecard_v3_save_profile_card(jsonb, integer, boolean, text) from public, anon;
grant execute on function public.tastecard_v3_save_profile_card(jsonb, integer, boolean, text) to authenticated;
revoke all on function public.tastecard_v3_get_my_profile() from public, anon;
grant execute on function public.tastecard_v3_get_my_profile() to authenticated;
revoke all on function public.tastecard_v3_get_shared_profile(uuid) from public, anon;
grant execute on function public.tastecard_v3_get_shared_profile(uuid) to authenticated;
revoke all on function public.tastecard_v3_get_my_gathering_card(uuid) from public, anon;
grant execute on function public.tastecard_v3_get_my_gathering_card(uuid) to authenticated;
revoke all on function public.tastecard_v3_list_following(text, uuid[], text, integer, integer) from public, anon;
grant execute on function public.tastecard_v3_list_following(text, uuid[], text, integer, integer) to authenticated;
revoke all on function public.tastecard_v3_set_archive_consent(boolean, text) from public, anon;
grant execute on function public.tastecard_v3_set_archive_consent(boolean, text) to authenticated;
revoke all on function public.tastecard_v3_delete_my_profile(boolean) from public, anon;
grant execute on function public.tastecard_v3_delete_my_profile(boolean) to authenticated;
revoke all on function public.tastecard_v3_unfollow(uuid) from public, anon;
grant execute on function public.tastecard_v3_unfollow(uuid) to authenticated;
revoke all on function public.tastecard_v3_remove_follower(uuid) from public, anon;
grant execute on function public.tastecard_v3_remove_follower(uuid) to authenticated;
revoke all on function public.tastecard_v3_list_gatherings(integer, integer) from public, anon;
grant execute on function public.tastecard_v3_list_gatherings(integer, integer) to authenticated;
revoke all on function public.tastecard_kick_member(uuid, uuid) from public, anon;
grant execute on function public.tastecard_kick_member(uuid, uuid) to authenticated;
revoke all on function public.tastecard_leave_gathering(uuid) from public, anon;
grant execute on function public.tastecard_leave_gathering(uuid) to authenticated;

-- 7. 직접 테이블 쓰기 차단 상태 재확인 (원래 상태와 동일: SELECT 만)
revoke all on public.cards from anon, authenticated;
grant select on public.cards to authenticated;
revoke all on public.profile_cards from anon, authenticated;
grant select on public.profile_cards to authenticated;
revoke all on public.archive_entries from anon, authenticated;
grant select on public.archive_entries to authenticated;
