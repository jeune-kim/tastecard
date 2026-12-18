-- ============================================================
-- TasteCard v3.0 Phase 1 — 적용 확인 쿼리 (verify.sql)
-- 실행: v3/schema_v3.sql 적용 직후 SQL Editor 에서 1회
-- ============================================================

-- 1. 버전·운영 스위치 -------------------------------------------------
select 'settings' as section, key, value
  from public.v3_settings
 order by key;
-- 기대: schema_version = 3.0-phase1, recovery_enabled = off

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
                     'recovery_tickets','v3_settings');
-- 기대: tables = 14, rls_on = 14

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
-- 기대: 30개 이상(Phase 1 기준)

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

-- 7. 핵심 불변식(제약) 확인 -------------------------------------------
select 'constraints' as section, conname
  from pg_constraint
 where conrelid in ('public.profile_sensitive'::regclass,
                    'public.profile_cards'::regclass,
                    'public.follows'::regclass,
                    'public.blocks'::regclass)
 order by 1, 2;
-- 기대: profile_sensitive_listed_needs_items / none_has_no_items /
--       needs_collect_consent, profile_cards_handle_shape, follows_no_self, blocks_no_self

-- 8. 90일 익명 정리 dry-run (v3 보호 조건 포함) -----------------------
select 'anon_cleanup_dry_run' as section,
       public.tastecard_v3_cleanup_orphan_anon_users(true) as result;
-- 기대: candidates(삭제 후보) / protected_v3(v3 데이터가 있어 보호된 90일 익명) 건수

-- 9. v2.4 회귀 — 정책 RPC ---------------------------------------------
select 'v2.4_policy' as section, public.tastecard_policy() as result;
-- 기대: version = 2026-12-v2.4
