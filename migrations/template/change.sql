-- v<버전> 변경 SQL 템플릿
-- 주의: 이 파일은 참고용입니다. 실제 배포는 supabase_schema.sql 전체를 실행합니다.
--       기능은 idempotent(여러 번 실행 안전)하게 작성하고, 새 함수에는 GRANT 를 명시하세요.

-- 1) 테이블/컬럼
-- alter table public.example add column if not exists ...;

-- 2) 데이터 변환
-- update ...;

-- 3) RPC
-- create or replace function public.tastecard_example(...)
-- returns jsonb language plpgsql security definer
-- set search_path = public, pg_temp
-- as $$ ... $$;

-- 4) 권한 — 새 함수는 기본적으로 PUBLIC/anon/authenticated 실행 권한이 없습니다.
-- revoke all on function public.tastecard_example(...) from public, anon, authenticated;
-- grant execute on function public.tastecard_example(...) to authenticated;

-- 5) 버전 기록
-- insert into public.tastecard_schema_versions (version, notes)
-- values ('<버전>', '<설명>') on conflict (version) do nothing;
