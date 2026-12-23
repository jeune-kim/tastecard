-- ============================================================================
-- Stage 5.4 patch — Realtime publication 축소(개인정보 우선)
-- ----------------------------------------------------------------------------
-- · 배경: Supabase Realtime 의 postgres_changes 는 INSERT/UPDATE 만 RLS 로 행을 거르고,
--   DELETE 이벤트는 RLS 필터 없이 모든 구독자(익명 세션·anon key 포함)에게 old_record 와
--   함께 전달됩니다(Stage 5.4 실서버 실측 · tastecard-seoul-v3).
--   · follows / follow_permissions / blocks : PK 가 두 사용자 id → "누가 누구와 팔로우/차단"
--     이 DELETE 이벤트로 전 구독자에게 노출(차단 사실 비노출 원칙 위반).
--   · profile_cards / archive_entries : 명함·보관 데이터 → 노출 차단 대상.
-- · 조치: 위 5개 테이블을 supabase_realtime publication 에서 제거하고 replica identity 를
--   default 로 되돌립니다. follow_requests 만 남깁니다
--   (DELETE old_record 는 요청 id(PK) 하나뿐 — 관계·식별자 노출 없음, INSERT/UPDATE 는 RLS).
-- · cards 는 v2.4 기존 발행(v2.4 모임방 Realtime)이라 이 패치가 건드리지 않습니다.
-- · 적용 대상: v3 스키마가 적용된 프로젝트(tastecard-seoul-v3 포함). 재실행 멱등.
--   v3/schema_v3.sql 11d 장도 같은 내용으로 갱신했습니다.
-- · 롤백: stage54_realtime_publication_narrow_rollback_draft.sql
-- ============================================================================

do $$
declare
  v_keep text[] := array['follow_requests'];
  v_removed text[] := array['follows', 'follow_permissions', 'profile_cards', 'blocks', 'archive_entries'];
  v_table text;
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    foreach v_table in array v_keep loop
      if not exists (
        select 1 from pg_publication_tables
         where pubname = 'supabase_realtime'
           and schemaname = 'public'
           and tablename = v_table
      ) then
        execute format('alter publication supabase_realtime add table public.%I', v_table);
      end if;
      begin
        execute format('alter table public.%I replica identity full', v_table);
      exception when others then
        raise notice 'replica identity 설정을 건너뜁니다(%): %', v_table, sqlerrm;
      end;
    end loop;
    foreach v_table in array v_removed loop
      if exists (
        select 1 from pg_publication_tables
         where pubname = 'supabase_realtime'
           and schemaname = 'public'
           and tablename = v_table
      ) then
        execute format('alter publication supabase_realtime drop table public.%I', v_table);
      end if;
      begin
        execute format('alter table public.%I replica identity default', v_table);
      exception when others then
        raise notice 'replica identity 초기화를 건너뜁니다(%): %', v_table, sqlerrm;
      end;
    end loop;
  else
    raise notice 'supabase_realtime publication 이 없어 Stage 5.4 Realtime 축소를 건너뜁니다.';
  end if;
end $$;
