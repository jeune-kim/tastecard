-- ============================================================================
-- Stage 5.4 patch ROLLBACK — Realtime publication 원복(Stage 5.3 상태로 되돌림)
-- ----------------------------------------------------------------------------
-- 주의: 아래 상태는 DELETE 이벤트로 관계(팔로우·차단)와 명함 데이터가 전 구독자에게
--       노출되는 알려진 위험이 있습니다(Stage 5.4 실측). 되돌릴 때는 그 위험을 감수할
--       근거가 있을 때만 사용하세요.
-- · v3 테이블 6개를 다시 supabase_realtime publication 에 추가하고 replica identity full 로
--   되돌립니다(이미 있으면 건너뜀 · 재실행 멱등).
-- ============================================================================

do $$
declare
  v_tables text[] := array[
    'follows', 'follow_permissions', 'follow_requests',
    'profile_cards', 'blocks', 'archive_entries'
  ];
  v_table text;
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    foreach v_table in array v_tables loop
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
  else
    raise notice 'supabase_realtime publication 이 없어 롤백을 건너뜁니다.';
  end if;
end $$;
