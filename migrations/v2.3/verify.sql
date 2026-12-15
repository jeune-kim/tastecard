-- v2.3 적용 후 확인 쿼리 (읽기 전용)
-- Supabase SQL Editor 에서 실행하세요.

-- 1) 스키마 버전
select version, applied_at, notes
  from public.tastecard_schema_versions
 order by applied_at desc;

-- 2) 새 구조가 있는가
select
  to_regclass('public.gathering_invites') as gathering_invites,
  to_regclass('public.card_contact')      as card_contact,
  to_regclass('public.card_allergy')      as card_allergy,
  to_regclass('public.card_private')      as card_private_should_be_null,
  (select count(*) from information_schema.columns
    where table_schema='public' and table_name='gatherings' and column_name='invite_token') as gatherings_invite_token_col,
  (select count(*) from information_schema.columns
    where table_schema='public' and table_name='cards'
      and column_name in ('consent_shared','consent_version','consented_at')) as cards_consent_cols;

-- 3) 동의 단일 출처 컬럼
select column_name
  from information_schema.columns
 where table_schema='public' and table_name='gathering_members'
   and column_name in ('consent_shared','consent_contact','consent_allergy',
                       'consent_version','policy_version','consented_at',
                       'contact_consented_at','allergy_consented_at','revoked_at')
 order by 1;

-- 4) 함수 권한 감사 — 내부 함수는 anon/authenticated 가 false 여야 합니다.
select *
  from public.tastecard_audit_function_privileges()
 where signature like '%tastecard_clean_%'
    or signature like '%tastecard_require_uid%'
    or signature like '%tastecard_rate_check%';

-- 5) 남은 동의 불일치/마이그레이션 기록
select count(*) as migration_audit_rows from public.tastecard_consent_migrations;

-- 6) 민감정보가 cards 에 남아 있지 않은지
select count(*) as cards_with_contact_col
  from information_schema.columns
 where table_schema='public' and table_name='cards'
   and column_name in ('contact','allergies','allergy_none');
