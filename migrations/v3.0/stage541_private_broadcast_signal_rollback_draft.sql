-- ============================================================================
-- Stage 5.4.1 patch ROLLBACK 초안 — Stage 5.4 상태(follow_requests postgres_changes)로 되돌림
-- ----------------------------------------------------------------------------
-- 주의: 이 상태는 follow_requests DELETE old_record(id) 가 전 구독자에게 가는 잔여 위험이 있고,
--       Private Broadcast 신호는 동작하지 않습니다(클라이언트도 이전 realtime 구독으로 되돌려야 함).
-- · 트리거·신호 함수·realtime.messages 정책 제거 · follow_requests 를 publication 에 다시 추가.
-- ============================================================================

drop trigger if exists tastecard_v3_follow_request_signal_trg on public.follow_requests;
drop function if exists public.tastecard_v3_follow_request_signal();

do $$
begin
  if exists (select 1 from information_schema.tables where table_schema = 'realtime' and table_name = 'messages') then
    execute 'drop policy if exists tastecard_v3_realtime_user_topic_select on realtime.messages';
  end if;
end $$;

do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    if not exists (
      select 1 from pg_publication_tables
       where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'follow_requests'
    ) then
      execute 'alter publication supabase_realtime add table public.follow_requests';
    end if;
    begin
      execute 'alter table public.follow_requests replica identity full';
    exception when others then
      raise notice 'replica identity 설정을 건너뜁니다: %', sqlerrm;
    end;
  end if;
end $$;
