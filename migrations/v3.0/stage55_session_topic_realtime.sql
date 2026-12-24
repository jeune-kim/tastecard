-- ============================================================
-- TasteCard v3.0 — Stage 5.5 · Realtime 세션별 private topic ('session:<sid>')
--   · PO 확정 ②(2026-12-24 `[#43059]`): 서버 기반 세션별 private topic 우선 적용.
--   · Stage 5.4.1 의 'user:<uid>' topic 을 'session:<sid>' 로 바꿉니다.
--       1) 트리거(tastecard_v3_follow_request_signal):
--            대상 사용자의 **살아 있는 auth.sessions 행**마다 하나씩
--            realtime.send(payload, 'signal', 'session:<sid>', true) 를 보냅니다.
--            · not_after 가 지난 세션은 제외 · 로그아웃(세션 행 삭제)된 세션에는 보내지 않음.
--            · 세션이 없는 사용자(로그아웃 완료·삭제 계정)에게는 신호 자체가 생기지 않습니다.
--       2) realtime.messages SELECT 정책(수신 권한):
--            topic = 'session:' || JWT.session_id 이고 tastecard_v3_session_alive() 인
--            authenticated 만 자기 세션 topic 을 구독(join)할 수 있습니다.
--            · 기존 'user:<uid>' 정책은 삭제 — 변조 클라이언트가 'user:<uid>' 를 구독해도 거부됩니다.
--            · session_id claim 이 없는 토큰, 다른 세션의 sid, 익명·타인은 거부됩니다.
--   · 스키마 변경(테이블·컬럼) 0 · 신규 비용 ₩0 · publication 변경 0(0개 유지).
--   · 재실행 멱등(create or replace / drop policy if exists / trigger drop-create).
--   · 로컬 PGlite 에는 realtime 스키마가 없을 수 있어 존재할 때만 정책·트리거를 만듭니다.
-- ============================================================

-- ------------------------------------------------------------
-- 1. 신호 트리거 함수 — 세션별 발송
-- ------------------------------------------------------------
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
  v_uid uuid;
  v_sid uuid;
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
    for v_uid in
      select distinct u from unnest(array[v_target, v_requester]) as u where u is not null
    loop
      for v_sid in
        select s.id from auth.sessions s
         where s.user_id = v_uid
           and coalesce((to_jsonb(s) ->> 'not_after')::timestamptz, 'infinity'::timestamptz) > now()
      loop
        perform realtime.send(v_payload, 'signal', 'session:' || v_sid::text, true);
      end loop;
    end loop;
  exception when others then
    raise notice 'follow_request signal skipped: %', sqlerrm;
  end;
  return null;
end;
$$;

revoke all on function public.tastecard_v3_follow_request_signal() from public, anon, authenticated;

-- ------------------------------------------------------------
-- 2. 트리거 — realtime.send 가 있는 실제 프로젝트에서만 (재실행 멱등)
-- ------------------------------------------------------------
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

-- ------------------------------------------------------------
-- 3. realtime.messages SELECT 정책 — 세션별 topic
-- ------------------------------------------------------------
do $$
begin
  if exists (
    select 1 from information_schema.tables
     where table_schema = 'realtime' and table_name = 'messages'
  ) then
    execute 'drop policy if exists tastecard_v3_realtime_user_topic_select on realtime.messages';
    execute 'drop policy if exists tastecard_v3_realtime_session_topic_select on realtime.messages';
    execute $p$create policy tastecard_v3_realtime_session_topic_select on realtime.messages
      for select to authenticated
      using ( (select realtime.topic()) = 'session:' || coalesce((select auth.jwt() ->> 'session_id'), '')
              and (select public.tastecard_v3_session_alive()) )$p$;
  else
    raise notice 'realtime.messages 가 없어 수신 정책을 건너뜁니다.';
  end if;
end $$;
