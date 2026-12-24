-- ============================================================
-- TasteCard v3.0 Stage 3 — 적용 확인 쿼리 (verify.sql)
-- 실행: v3/schema_v3.sql 적용 직후 SQL Editor 에서 1회
-- ============================================================

-- 1. 버전·운영 스위치 -------------------------------------------------
select 'settings' as section, key, value
  from public.v3_settings
 order by key;
-- 기대: schema_version = 3.0-stage3, recovery_enabled = off,
--       consent_version = 2026-12-v2.4, archive_policy_version = 2026-12-v3.0,
--       search_name_policy = opt_out (2026-12-18 확정: 이름 검색 기본 허용),
--       follow_request_ttl_days = 30, reject_retry_days = 30,
--       follow_request_history_days = 90 (Stage 4A.1 — 종결 요청 이력 보관 일수, 0 = 삭제 안 함)

-- 2. 테이블 수·RLS ----------------------------------------------------
select 'tables' as section,
       count(*) as tables,
       count(*) filter (where c.relrowsecurity) as rls_on
  from pg_class c
  join pg_namespace n on n.oid = c.relnamespace
 where n.nspname = 'public'
   and c.relname in ('profile_cards','profile_sensitive','follows','follow_permissions',
                     'follow_requests','follow_request_intros','personal_notes','contact_groups',
                     'contact_group_members','blocks','network_events','account_recovery_codes',
                     'recovery_tickets','v3_settings','archive_consents','archive_entries');
-- 기대: tables = 16, rls_on = 16

-- 3. 쓰기 정책은 없어야 합니다(쓰기는 RPC 만) -------------------------
select 'write_policies' as section, tablename, policyname, cmd
  from pg_policies
 where schemaname = 'public'
   and cmd in ('INSERT','UPDATE','DELETE','ALL');
-- 기대: 0행

-- 4. v3 함수 수 -------------------------------------------------------
select 'functions' as section, count(*) as v3_functions
  from pg_proc p
  join pg_namespace n on n.oid = p.pronamespace
 where n.nspname = 'public' and p.proname like 'tastecard_v3\_%';
-- 기대: 50개 이상(Stage 3 기준)

-- 5. 함수 권한 감사 ---------------------------------------------------
select 'privilege_audit' as section, public.tastecard_v3_audit_function_privileges() as result;
-- 기대: ok = true, internal_helpers_executable = [], public_rpc_missing_grant = []
--       anon_executable_public = begin_recovery / redeem_recovery_ticket 두 개

-- 6. anon 이 실행할 수 있는 v3 함수 목록(2개여야 함) ------------------
select 'anon_executable' as section, p.proname
  from pg_proc p
  join pg_namespace n on n.oid = p.pronamespace
 where n.nspname = 'public'
   and p.proname like 'tastecard_v3\_%'
   and has_function_privilege('anon', p.oid, 'execute')
 order by 1, 2;

-- 7. Stage 3 신규 테이블의 RLS 정책 ----------------------------------
select 'archive_policies' as section, tablename, policyname, cmd
  from pg_policies
 where schemaname = 'public' and tablename in ('archive_entries','archive_consents')
 order by 1, 2, 3;
-- 기대: archive_entries_select / archive_consents_select (SELECT 만)

-- 8. Archive 트리거(차단 가드) ---------------------------------------
select 'archive_trigger' as section, tgname, tgenabled
  from pg_trigger
 where tgrelid = 'public.archive_entries'::regclass and not tgisinternal;
-- 기대: archive_entries_block_guard (tgenabled = O)

-- 9. 핵심 불변식(제약) 확인 ------------------------------------------
select 'constraints' as section, conrelid::regclass as table_name, conname
  from pg_constraint
 where conrelid in ('public.profile_sensitive'::regclass,
                    'public.profile_cards'::regclass,
                    'public.follows'::regclass,
                    'public.blocks'::regclass,
                    'public.archive_entries'::regclass,
                    'public.archive_consents'::regclass)
 order by 1, 2, 3;
-- 기대: profile_sensitive_listed_needs_items / none_has_no_items / needs_collect_consent,
--       profile_cards_handle_shape, follows_no_self, blocks_no_self,
--       archive_entries_no_self, archive_entries_owner_id_subject_id_key

-- 10. 정리 함수 service_role 전용 확인 --------------------------------
select 'prune_privileges' as section, p.proname,
       has_function_privilege('authenticated', p.oid, 'execute') as authenticated_can,
       has_function_privilege('service_role', p.oid, 'execute') as service_can
  from pg_proc p
  join pg_namespace n on n.oid = p.pronamespace
 where n.nspname = 'public'
   and p.proname in ('tastecard_v3_expire_requests','tastecard_v3_prune_private_data',
                     'tastecard_v3_cleanup_orphan_anon_users')
 order by 1, 2;
-- 기대: authenticated_can = false, service_can = true

-- 11. 90일 익명 정리 dry-run (v3 보호 조건 포함) ----------------------
select 'anon_cleanup_dry_run' as section,
       public.tastecard_v3_cleanup_orphan_anon_users(true) as result;

-- 12. 개인정보 정리 dry-run -------------------------------------------
select 'prune_dry_run' as section,
       public.tastecard_v3_prune_private_data(true) as result;
-- 기대: terminalRequestIntros / staleRecoveryTickets / oldAuditEvents /
--       restoredArchiveCards / expiredPendingRequests / oldTerminalRequests 건수(모두 0 이상)
--       requestHistoryDays = 90 (v3_settings.follow_request_history_days, 0 이면 이력 삭제 안 함)

-- 13. v2.4 회귀 — 정책 RPC --------------------------------------------
select 'v2.4_policy' as section, public.tastecard_policy() as result;
-- 기대: version = 2026-12-v2.4

-- 14. pg_cron 등록 상태 (UTC 기준 스케줄) ------------------------------
select 'cron_jobs' as section, jobid, jobname, schedule, active
  from cron.job
 where jobname like 'tc3-%'
 order by jobname;
-- 기대: tc3-cleanup-anon '17 19 * * *' (KST 04:17) · tc3-expire-requests '7 * * * *' · tc3-prune-private '27 19 * * *' (KST 04:27)
--       세 잡 모두 active = true. 익명 정리 잡이 없으면 Archive 포함 v3 보호 조건이 돌지 않습니다.

-- 15. 익명 정리 함수가 v3 보호 조건(Archive 포함)을 쓰는지 확인 -----------
--   정리 함수는 보호 조건을 직접 나열하지 않고 tastecard_v3_has_network_data(uuid)
--   헬퍼를 호출합니다. 그래서 ① 정리 함수가 헬퍼를 부르는지 ② 헬퍼가 Archive 두 테이블을
--   포함한 v3 보호 테이블 10개를 실제로 보는지 를 확인합니다.
with defs as (
  select pg_get_functiondef('public.tastecard_v3_cleanup_orphan_anon_users(boolean)'::regprocedure) as cleanup_def,
         pg_get_functiondef('public.tastecard_v3_has_network_data(uuid)'::regprocedure) as helper_def
)
select 'cleanup_source_has_archive_guard' as section,
       (cleanup_def like '%tastecard_v3_has_network_data%') as cleanup_uses_helper,
       (helper_def like '%archive_entries%') as helper_has_archive_entries,
       (helper_def like '%archive_consents%') as helper_has_archive_consents,
       (helper_def like '%profile_cards%'
        and helper_def like '%profile_sensitive%'
        and helper_def like '%follows%'
        and helper_def like '%follow_requests%'
        and helper_def like '%personal_notes%'
        and helper_def like '%contact_groups%'
        and helper_def like '%contact_group_members%'
        and helper_def like '%blocks%'
        and helper_def like '%archive_entries%'
        and helper_def like '%archive_consents%') as helper_guards_all_10
  from defs;
-- 기대: cleanup_uses_helper = true, helper_has_archive_entries = true,
--       helper_has_archive_consents = true, helper_guards_all_10 = true
--       (정리 함수 본문에 archive_entries 문자열이 직접 없다고 보호가 없는 것이 아닙니다.)

-- 16. Realtime — Stage 5.4.1: v3 테이블 publication 0개 + Private Broadcast 신호 -----
select 'realtime_publication' as section,
       count(*) filter (where tablename = 'follow_requests') as v3_tables,
       count(*) filter (where tablename in ('follows','follow_permissions','profile_cards',
                                            'blocks','archive_entries')) as excluded_risk_tables,
       coalesce(bool_or(tablename = 'profile_sensitive'), false) as includes_sensitive,
       coalesce(bool_or(tablename = 'archive_consents'), false) as includes_archive_consents
  from pg_publication_tables
 where pubname = 'supabase_realtime' and schemaname = 'public';
-- 기대: v3_tables = 0, excluded_risk_tables = 0, includes_sensitive = false, includes_archive_consents = false
--       (supabase_realtime publication 이 없는 로컬 DB 에서도 v3_tables = 0 인 1행이 나옵니다.)
--       유지: cards(v2.4 기존)만 / v3 테이블 0개 — Stage 5.4.1 Private Broadcast(원본 테이블 구독 제거)

-- 16-b. Stage 5.4.1 Private Broadcast 최소 신호 — 트리거·수신 정책·roster RPC -------------
with sig as (
  select pg_get_functiondef('public.tastecard_v3_follow_request_signal()'::regprocedure) as fn_def
)
select 'private_broadcast_signal' as section,
       (select count(*) from pg_trigger t join pg_class c on c.oid = t.tgrelid
         where c.relname = 'follow_requests' and t.tgname = 'tastecard_v3_follow_request_signal_trg'
           and not t.tgisinternal) as signal_trigger,
       (sig.fn_def like '%realtime.send%' and sig.fn_def like '%follow_request_changed%') as fn_sends_signal_only,
       (select prosecdef from pg_proc where oid = 'public.tastecard_v3_follow_request_signal()'::regprocedure) as fn_security_definer,
       has_function_privilege('authenticated', 'public.tastecard_v3_follow_request_signal()', 'execute') as fn_authenticated_can,
       (select count(*) from pg_policy p join pg_class c on c.oid = p.polrelid
          join pg_namespace n on n.oid = c.relnamespace
         where n.nspname = 'realtime' and c.relname = 'messages'
           and p.polname = 'tastecard_v3_realtime_session_topic_select') as messages_policy,
       has_function_privilege('authenticated', 'public.tastecard_v3_get_gathering_roster(uuid)', 'execute') as roster_authenticated_can,
       (select coalesce(bool_or(p.polqual::text like '%tastecard_v3_session_alive%'), false)
          from pg_policy p join pg_class c on c.oid = p.polrelid join pg_namespace n on n.oid = c.relnamespace
         where n.nspname = 'realtime' and c.relname = 'messages'
           and p.polname = 'tastecard_v3_realtime_session_topic_select') as messages_policy_session_checked,
       has_function_privilege('authenticated', 'public.tastecard_v3_session_alive()', 'execute') as session_alive_authenticated_can
  from sig;
-- 기대: signal_trigger = 1 · fn_sends_signal_only = true · fn_security_definer = true
--       fn_authenticated_can = false · messages_policy = 1 · roster_authenticated_can = true
--       messages_policy_session_checked = true · session_alive_authenticated_can = true

-- 17. 이름 검색 opt-out 전환(Stage 4A.1) — 기본값·명시 선택 컬럼·마이그레이션 마커 ----
select 'search_opt_out' as section,
       (select column_default from information_schema.columns
         where table_schema = 'public' and table_name = 'profile_cards' and column_name = 'searchable') as searchable_default,
       (select count(*) from information_schema.columns
         where table_schema = 'public' and table_name = 'profile_cards' and column_name = 'searchable_explicit') as has_explicit_column,
       (select value from public.v3_settings where key = 'search_opt_out_migrated') as migrated_at,
       (select count(*) from public.profile_cards where searchable = false and searchable_explicit = true) as explicit_opt_out,
       (select count(*) from public.profile_cards where searchable = true and searchable_explicit = false) as default_allowed;
-- 기대: searchable_default = true, has_explicit_column = 1, migrated_at is not null,
--       explicit_opt_out = 명시적으로 비공개를 고른 프로필 수, default_allowed = 기본값으로 이름이 허용된 프로필 수
--       (이미 비공개(searchable=false)를 명시적으로 고른 기존 사용자의 설정은 전환 뒤에도 유지됩니다.)

-- 18. 모임 내 차단 정책(Stage 4A.2) — v2.4 RLS 헬퍼 3개가 차단을 강제하는지 확인 ---------
--   11d-2 장이 tastecard_can_read_card / tastecard_can_read_contact / tastecard_can_read_allergy 를
--   같은 시그니처로 교체합니다. v2.4 단독 프로젝트(supabase_schema.sql 만 적용)는 영향 없음.
with defs as (
  select pg_get_functiondef('public.tastecard_can_read_card(uuid,uuid)'::regprocedure) as card_def,
         pg_get_functiondef('public.tastecard_can_read_contact(uuid,uuid)'::regprocedure) as contact_def,
         pg_get_functiondef('public.tastecard_can_read_allergy(uuid,uuid)'::regprocedure) as allergy_def
)
select 'gathering_block_helpers' as section,
       (card_def like '%tastecard_v3_blocked%') as card_blocks,
       (contact_def like '%tastecard_v3_blocked%') as contact_blocks,
       (allergy_def like '%tastecard_v3_blocked%') as allergy_blocks,
       has_function_privilege('authenticated', 'public.tastecard_can_read_card(uuid,uuid)', 'execute') as card_auth_can,
       has_function_privilege('anon', 'public.tastecard_can_read_card(uuid,uuid)', 'execute') as card_anon_can,
       has_function_privilege('authenticated', 'public.tastecard_can_read_contact(uuid,uuid)', 'execute') as contact_auth_can,
       has_function_privilege('authenticated', 'public.tastecard_can_read_allergy(uuid,uuid)', 'execute') as allergy_auth_can,
       (select count(*) from pg_indexes
         where schemaname = 'public' and tablename = 'blocks' and indexname = 'blocks_blocked_idx') as blocks_blocked_idx
  from defs;
-- 기대: card_blocks/contact_blocks/allergy_blocks = true (v2.4 RLS 헬퍼 3개가 차단 판정을 강제)
--       card_auth_can/contact_auth_can/allergy_auth_can = true · card_anon_can = false
--       blocks_blocked_idx = 1 (양방향 차단 판정용 인덱스)
--       적용되면 v3 프로젝트에서 cards · card_contact · card_allergy · cards_view · Realtime(cards) 모두
--       차단 당사자(양방향)의 상대 행이 0행(오류 없음)으로 내려갑니다. 멤버십·카드 행·memberCount 는 그대로입니다.
--       (차단 응답의 gatheringPolicy = 'hide_cards' · host.flags.gatheringBlockPolicy = 'hide_cards')

-- 19. 요청 이력 보관 90일(Stage 4A.2 확정) — 설정·헬퍼·정리 함수 ---------------------------
with defs as (
  select pg_get_functiondef('public.tastecard_v3_prune_private_data(boolean,int)'::regprocedure) as prune_def
)
select 'request_history_90' as section,
       (select value from public.v3_settings where key = 'follow_request_history_days') as history_days,
       public.tastecard_v3_request_history_days() as helper_days,
       (defs.prune_def like '%tastecard_v3_request_history_days%') as prune_uses_history_days,
       (defs.prune_def like '%follow_request_intros%') as prune_sweeps_intros,
       (defs.prune_def like '%disclosure_contact%') as prune_clears_disclosure
  from defs;
-- 기대: history_days = 90 · helper_days = 90 · prune_uses_history_days = true
--       prune_sweeps_intros = true · prune_clears_disclosure = true
--       (종결 요청은 responded_at, 없으면 created_at 기준 90일 경과 시 삭제 / 89일 유지 / pending 제외.
--        소개·임시 공개는 보관 기간과 무관하게 종료 즉시 회수되고, 정리 함수가 잔여분도 다시 씻어냅니다.)

-- 20. Stage 5.4.2 — P0 계정 삭제 보안 보완 · 모임 날짜·설명 DTO ----------------------------
with f as (
  select
    pg_get_functiondef('public.tastecard_v3_delete_my_profile(boolean)'::regprocedure) as del_def,
    pg_get_functiondef('public.tastecard_require_uid()'::regprocedure) as ru_def,
    pg_get_functiondef('public.tastecard_v3_require_permanent()'::regprocedure) as rp_def,
    pg_get_functiondef('public.tastecard_is_host(uuid)'::regprocedure) as host_def,
    pg_get_functiondef('public.tastecard_v3_update_gathering_details(uuid,date,boolean,text)'::regprocedure) as upd_def,
    pg_get_functiondef('public.tastecard_create_gathering(text,text,int,boolean,date,boolean,text)'::regprocedure) as crt_def
)
select 'stage542_account_deletion' as section,
       (f.del_def like '%for update%' and f.del_def like '%auth.users%' and f.del_def like '%auth.sessions%'
        and f.del_def like '%gathering_invites%' and f.del_def like '%gathering_members%' and f.del_def like '%alreadyDeleted%') as delete_rpc_patched,
       (f.ru_def like '%for share%') as require_uid_locks_user,
       (f.rp_def like '%for share%') as require_permanent_locks_user,
       (f.host_def like '%auth.users%') as is_host_checks_account,
       has_function_privilege('authenticated', 'public.tastecard_is_host(uuid)', 'execute') as is_host_auth_can,
       has_function_privilege('authenticated', 'public.tastecard_require_uid()', 'execute') as require_uid_auth_can,
       has_function_privilege('authenticated', 'public.tastecard_v3_update_gathering_details(uuid,date,boolean,text)', 'execute') as update_auth_can,
       has_function_privilege('anon', 'public.tastecard_v3_update_gathering_details(uuid,date,boolean,text)', 'execute') as update_anon_can,
       (select count(*) from pg_constraint where conrelid = 'public.archive_entries'::regclass and contype = 'f'
          and pg_get_constraintdef(oid) like '%auth.users%') as archive_auth_fk_count
  from f;
-- 기대: delete_rpc_patched = true · require_uid_locks_user = true · require_permanent_locks_user = true
--       is_host_checks_account = true · is_host_auth_can = true · require_uid_auth_can = false
--       update_auth_can = true · update_anon_can = false · archive_auth_fk_count = 1 (owner_id FK 만)

select 'stage542_gathering_dto' as section,
       (select count(*) from information_schema.columns
         where table_schema = 'public' and table_name = 'gatherings'
           and column_name in ('date','date_tbd','description')) as dto_columns,
       (select count(*) from pg_constraint where conrelid = 'public.gatherings'::regclass
           and conname in ('gatherings_date_tbd_consistency','gatherings_description_len')) as dto_checks,
       (select count(*) from pg_trigger where tgrelid = 'public.gatherings'::regclass and not tgisinternal
           and tgname = 'tastecard_v3_gatherings_normalize_trg') as dto_normalize_trigger,
       (select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace
          where n.nspname = 'public' and p.proname = 'tastecard_create_gathering') as create_gathering_signatures,
       has_function_privilege('authenticated', 'public.tastecard_create_gathering(text,text,int,boolean,date,boolean,text)', 'execute') as create_auth_can,
       (select pg_get_functiondef('public.tastecard_v3_list_gatherings(integer,integer)'::regprocedure) like '%dateTbd%') as list_has_date,
       public.tastecard_v3_audit_function_privileges() -> 'ok' as v3_audit_ok;
-- 기대: dto_columns = 3 · dto_checks = 2 · dto_normalize_trigger = 1 · create_gathering_signatures = 1
--       create_auth_can = true · list_has_date = true · v3_audit_ok = true

-- 21. Stage 5.4.3 — 최종 보안 보완 (세션 생존 검증 · 메모 보존 · roster handle · publication 0) ----
with f as (
  select
    pg_get_functiondef('public.tastecard_v3_session_alive()'::regprocedure) as sa_def,
    pg_get_functiondef('public.tastecard_v3_require_uid()'::regprocedure) as ru_def,
    pg_get_functiondef('public.tastecard_v3_require_permanent()'::regprocedure) as rp_def,
    pg_get_functiondef('public.tastecard_require_uid()'::regprocedure) as v24_def,
    pg_get_functiondef('public.tastecard_v3_delete_my_profile(boolean)'::regprocedure) as del_def,
    pg_get_functiondef('public.tastecard_v3_get_gathering_roster(uuid)'::regprocedure) as roster_def,
    pg_get_functiondef('public.tastecard_can_read_card(uuid,uuid)'::regprocedure) as card_def,
    pg_get_functiondef('public.tastecard_can_read_contact(uuid,uuid)'::regprocedure) as contact_def,
    pg_get_functiondef('public.tastecard_can_read_allergy(uuid,uuid)'::regprocedure) as allergy_def,
    pg_get_functiondef('public.tastecard_is_host(uuid)'::regprocedure) as host_def
)
select 'stage543_session_live' as section,
       (f.sa_def like '%auth.sessions%' and f.sa_def like '%session_id%') as session_alive_checks_sessions,
       has_function_privilege('authenticated', 'public.tastecard_v3_session_alive()', 'execute') as session_alive_auth_can,
       has_function_privilege('anon', 'public.tastecard_v3_session_alive()', 'execute') as session_alive_anon_can,
       (f.ru_def like '%tastecard_v3_session_alive%') as v3_require_uid_session_live,
       (f.rp_def like '%tastecard_v3_session_alive%') as v3_require_permanent_session_live,
       (f.v24_def like '%tastecard_v3_session_alive%') as v24_require_uid_session_live,
       (f.card_def like '%tastecard_v3_session_alive%' and f.contact_def like '%tastecard_v3_session_alive%'
        and f.allergy_def like '%tastecard_v3_session_alive%') as v24_read_helpers_session_live,
       (f.host_def like '%tastecard_v3_session_alive%') as is_host_session_live
  from f;
-- 기대: 전부 true (session_alive_anon_can = false)

select 'stage543_policies' as section,
       (select count(*) from pg_policies
         where schemaname = 'public' and cmd = 'SELECT'
           and tablename in ('profile_cards','profile_sensitive','follows','follow_permissions','follow_requests',
                             'follow_request_intros','personal_notes','contact_groups','contact_group_members',
                             'blocks','archive_consents','archive_entries')
           and coalesce(qual,'') like '%tastecard_v3_session_alive%') as v3_policies_with_session,
       (select count(*) from pg_policies
         where schemaname = 'public' and tablename in ('gatherings','gathering_members')
           and coalesce(qual,'') like '%tastecard_v3_session_alive%') as v24_member_policies_with_session,
       (select coalesce(qual,'') from pg_policies
         where schemaname='realtime' and tablename='messages' and policyname='tastecard_v3_realtime_session_topic_select'
           limit 1) like '%tastecard_v3_session_alive%' as realtime_policy_with_session;
-- 기대: v3_policies_with_session = 12 · v24_member_policies_with_session = 2 · realtime_policy_with_session = true

with f as (
  select pg_get_functiondef('public.tastecard_v3_delete_my_profile(boolean)'::regprocedure) as del_def,
         pg_get_functiondef('public.tastecard_v3_get_gathering_roster(uuid)'::regprocedure) as roster_def
)
select 'stage543_notes_and_roster' as section,
       (f.del_def like '%personal_notes where owner_id = v_uid%' and f.del_def not like '%personal_notes where owner_id = v_uid or followee_id%') as notes_owner_only_delete,
       (f.del_def like '%personal_notes where owner_id = v_uid or followee_id%') as notes_bidirectional_delete,
       (f.del_def like '%tastecard_v3_session_alive%') as delete_rpc_session_live,
       (select count(*) from pg_constraint where conrelid = 'public.personal_notes'::regclass and contype = 'f'
          and pg_get_constraintdef(oid) like '%auth.users%') as notes_auth_fk_count,
       (select count(*) from pg_constraint where conrelid = 'public.personal_notes'::regclass and contype = 'f'
          and pg_get_constraintdef(oid) like '%followee_id%') as notes_followee_fk_count,
       (f.roster_def like '%''handle'', v_handle%' or f.roster_def like '%''handle''%') as roster_has_handle
  from f;
-- 기대: notes_owner_only_delete = true · notes_bidirectional_delete = false · delete_rpc_session_live = true
--       notes_auth_fk_count = 1(owner_id 만) · notes_followee_fk_count = 0 · roster_has_handle = true

select 'stage543_publication' as section,
       (select count(*) from pg_publication_tables where pubname = 'supabase_realtime' and schemaname = 'public') as realtime_publication_tables;
-- 기대: 0 (v3 는 Private Broadcast realtime.send · v2.4 cards 도 제거)

-- 22. Stage 5.5 — Realtime 세션별 private topic ('session:<sid>') ---------------------------
with f as (
  select pg_get_functiondef('public.tastecard_v3_follow_request_signal()'::regprocedure) as sig_def
)
select 'stage55_realtime_session_topic' as section,
       (f.sig_def like '%auth.sessions%' and f.sig_def like '%''session:''%' and f.sig_def like '%realtime.send%') as signal_uses_sessions,
       (f.sig_def not like '%''user:''%') as signal_no_user_topic,
       has_function_privilege('authenticated', 'public.tastecard_v3_follow_request_signal()', 'execute') as signal_auth_can,
       has_function_privilege('anon', 'public.tastecard_v3_follow_request_signal()', 'execute') as signal_anon_can
  from f;

select 'stage55_session_topic_policy' as section,
       (select count(*) from pg_policies where schemaname = 'realtime' and tablename = 'messages'
          and policyname = 'tastecard_v3_realtime_user_topic_select') as old_user_topic_policies,
       (select count(*) from pg_policies where schemaname = 'realtime' and tablename = 'messages'
          and policyname = 'tastecard_v3_realtime_session_topic_select') as session_topic_policies,
       (select coalesce(qual, '') from pg_policies where schemaname = 'realtime' and tablename = 'messages'
          and policyname = 'tastecard_v3_realtime_session_topic_select' limit 1) as session_topic_qual,
       (select count(*) from pg_publication_tables where pubname = 'supabase_realtime' and schemaname = 'public') as realtime_publication_tables;
-- 기대: signal_uses_sessions = true · signal_no_user_topic = true · signal_auth_can = false · signal_anon_can = false
--       old_user_topic_policies = 0 · session_topic_policies = 1
--       session_topic_qual 에 'session:' · 'session_id' · 'tastecard_v3_session_alive' 포함 · realtime_publication_tables = 0
