-- ============================================================
--  TasteCard v2.4 적용 후 확인 쿼리 (읽기 전용)
--  Supabase SQL Editor 에서 실행하세요.
-- ============================================================

-- 1) 스키마 버전
select version, applied_at, notes
  from public.tastecard_schema_versions
 order by applied_at desc;

-- 2) 새 테이블
select to_regclass('public.card_deletion_codes')    as deletion_codes,
       to_regclass('public.tastecard_delete_attempts') as delete_attempts,
       to_regclass('public.tastecard_cron_runs')    as cron_runs;

-- 3) 멤버 테이블의 v2.4 컬럼
select column_name, data_type, column_default
  from information_schema.columns
 where table_schema = 'public' and table_name = 'gathering_members'
   and column_name in ('allergy_collect_consent','allergy_share_consent',
                       'allergy_collect_consented_at','allergy_share_consented_at',
                       'adult_confirmed','adult_confirmed_at','adult_policy_version')
 order by column_name;

-- 4) RPC 시그니처
select proname, pg_get_function_identity_arguments(oid) as args
  from pg_proc
 where proname in ('tastecard_save_card','tastecard_join_gathering','tastecard_create_gathering',
                   'tastecard_set_consent','tastecard_begin_delete_attempt',
                   'tastecard_delete_card_with_code','tastecard_rotate_deletion_code',
                   'tastecard_cron_purge_sensitive','tastecard_cron_cleanup_expired')
 order by proname;

-- 5) anon 이 실행할 수 있는 함수 (처리방침 · 초대 미리보기 · 삭제 코드 계열 4개여야 함)
select p.proname
  from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where n.nspname = 'public' and p.proname like 'tastecard%'
   and has_function_privilege('anon', p.oid, 'EXECUTE')
 order by 1;

-- 6) 정책 버전
select public.tastecard_consent_version() as consent_version,
       public.tastecard_adult_policy_version() as adult_policy_version,
       public.tastecard_policy() as policy;

-- 7) pg_cron 등록 상태 (UTC / KST 환산은 주석 참고)
select jobid, jobname, schedule, active, command
  from cron.job
 order by jobid;

-- 8) 최근 운영 로그 (개인정보 없음)
select job, status, dry_run, deleted_count, error_message, run_at
  from public.tastecard_cron_runs
 order by id desc
 limit 20;

-- 9) 익명 계정 정리 dry-run (실제 삭제 없음)
select public.tastecard_cleanup_orphan_anon_users(true);

-- 10) 삭제 코드는 해시만 저장되었는지 (원문 24자 hex 가 그대로 있으면 안 됨)
select count(*) as rows_with_raw_code
  from public.card_deletion_codes
 where code_hash !~ '^[0-9a-f]{64}$';
