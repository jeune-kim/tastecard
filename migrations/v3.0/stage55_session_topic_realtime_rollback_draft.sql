-- ============================================================
-- TasteCard v3.0 — Stage 5.5 · 되돌림 초안 (세션 topic → Stage 5.4.1 사용자 topic)
--   · ⚠️ 되돌리면 Stage 5.4.1 의 잔여 위험(이미 열린 채널이 로그아웃 뒤에도 신호를 수신)이
--     다시 생깁니다. PO 별도 승인 없이 실행하지 마세요.
--   · 용도: 새 세션 topic 클라이언트와 구 사용자 topic 클라이언트가 섞이는 롤백 상황에서만.
--   · 재실행 멱등.
-- ============================================================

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

do $$
begin
  if exists (
    select 1 from information_schema.tables
     where table_schema = 'realtime' and table_name = 'messages'
  ) then
    execute 'drop policy if exists tastecard_v3_realtime_session_topic_select on realtime.messages';
    execute 'drop policy if exists tastecard_v3_realtime_user_topic_select on realtime.messages';
    execute $p$create policy tastecard_v3_realtime_user_topic_select on realtime.messages
      for select to authenticated
      using ( (select realtime.topic()) = 'user:' || (select auth.uid())::text and (select public.tastecard_v3_session_alive()) )$p$;
  end if;
end $$;
