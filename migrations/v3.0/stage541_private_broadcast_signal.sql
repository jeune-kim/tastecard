-- ============================================================================
-- Stage 5.4.1 patch — Private Broadcast 최소 신호 (원본 테이블 구독 완전 제거)
-- ----------------------------------------------------------------------------
-- · 배경: Stage 5.4 에서 위험 5개 테이블을 publication 에서 뺐으나 follow_requests 는 남겼고,
--   postgres_changes DELETE 는 RLS 필터 없이 모든 구독자에게 전달됩니다(old_record = 요청 id).
--   Stage 5.4.1(PO 승인 2026-12-24)에서 v3 테이블의 직접 구독을 없애고 "바뀜 신호"만 받습니다.
-- · 바뀌는 것
--   1) supabase_realtime publication 에서 follow_requests 제거 + replica identity default.
--      (v3 테이블 publication 0개 · cards(v2.4)는 이 패치가 건드리지 않음)
--   2) follow_requests AFTER INSERT/UPDATE/DELETE 트리거 → realtime.send(
--        '{"kind":"follow_request_changed"}'::jsonb, 'signal', 'user:<uid>', true)
--      · 알림 대상: INSERT → target_id / UPDATE → target_id + requester_id / DELETE → OLD 의 둘
--      · 신호에는 관계·id·카드 데이터가 없습니다(realtime.send 가 붙이는 임의 UUID 'id' 제외).
--   3) realtime.messages RLS select 정책:
--        topic = 'user:' || auth.uid() 인 authenticated 세션만 수신(서버 강제).
--        익명(anon key)·타인은 private 채널 join 자체가 거부됩니다(realtime.authorize).
-- · 클라이언트: topic 'user:<uid>' · event 'signal' · config { private: true } 구독 →
--   신호 수신 시 요청 배지·목록 재조회 (v3/server-adapter.js ServerAdapter.createRealtime).
-- · 적용 대상: v3 스키마가 적용된 프로젝트(tastecard-seoul-v3 포함). 재실행 멱등.
--   v3/schema_v3.sql 11d · 11d-1 장도 같은 내용으로 갱신했습니다.
-- · 롤백: stage541_private_broadcast_signal_rollback_draft.sql
-- ============================================================================

-- 1) publication 제거 + replica identity 원복
do $$
declare
  v_removed text[] := array['follow_requests'];
  v_table text;
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    foreach v_table in array v_removed loop
      if exists (
        select 1 from pg_publication_tables
         where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = v_table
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
    raise notice 'supabase_realtime publication 이 없어 publication 제거를 건너뜁니다.';
  end if;
end $$;

-- 2) 신호 함수(트리거 전용 · 실행 권한 없음)
create or replace function public.tastecard_v3_follow_request_signal()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_payload jsonb := jsonb_build_object('kind', 'follow_request_changed');
  v_target uuid;
  v_requester uuid;
begin
  if tg_op = 'INSERT' then
    v_target := new.target_id;
    v_requester := null;
  elsif tg_op = 'UPDATE' then
    v_target := new.target_id;
    v_requester := new.requester_id;
  else
    v_target := old.target_id;
    v_requester := old.requester_id;
  end if;
  begin
    if v_target is not null then
      perform realtime.send(v_payload, 'signal', 'user:' || v_target::text, true);
    end if;
    if v_requester is not null and v_requester is distinct from v_target then
      perform realtime.send(v_payload, 'signal', 'user:' || v_requester::text, true);
    end if;
  exception when others then
    raise notice 'follow_request signal skipped: %', sqlerrm;
  end;
  return null;
end;
$$;

revoke all on function public.tastecard_v3_follow_request_signal() from public, anon, authenticated;

-- 2-b) 수신 정책 보조 — "지금 이 JWT 의 세션이 아직 살아 있는가"(로그아웃·세션 종료 뒤에는 private 채널 join 거부)
create or replace function public.tastecard_v3_session_alive()
returns boolean
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
begin
  return exists (
    select 1 from auth.sessions s
     where s.id::text = coalesce(auth.jwt() ->> 'session_id', '')
       and s.user_id = auth.uid()
  );
end;
$$;

revoke all on function public.tastecard_v3_session_alive() from public, anon;
grant execute on function public.tastecard_v3_session_alive() to authenticated;

do $$
begin
  if exists (
    select 1 from pg_proc p join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'realtime' and p.proname = 'send'
  ) then
    execute 'drop trigger if exists tastecard_v3_follow_request_signal_trg on public.follow_requests';
    execute 'create trigger tastecard_v3_follow_request_signal_trg after insert or update or delete on public.follow_requests for each row execute function public.tastecard_v3_follow_request_signal()';
  else
    raise notice 'realtime.send 가 없어 follow_requests 신호 트리거를 건너뜁니다.';
  end if;
end $$;

-- 3) 수신 정책 (private 채널 · 본인 topic 만)
do $$
begin
  if exists (
    select 1 from information_schema.tables
     where table_schema = 'realtime' and table_name = 'messages'
  ) then
    execute 'drop policy if exists tastecard_v3_realtime_user_topic_select on realtime.messages';
    execute $p$create policy tastecard_v3_realtime_user_topic_select on realtime.messages
      for select to authenticated
      using ( (select realtime.topic()) = 'user:' || (select auth.uid())::text and (select public.tastecard_v3_session_alive()) )$p$;
  else
    raise notice 'realtime.messages 가 없어 수신 정책을 건너뜁니다.';
  end if;
end $$;
