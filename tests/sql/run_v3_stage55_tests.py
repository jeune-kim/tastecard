#!/usr/bin/env python3
"""TasteCard v3.0 Stage 5.5 — Realtime 세션별 private topic('session:<sid>') · 메모 FK 제거 보강 검증 (PGlite).

흐름: v2.4 베이스라인 + v3/schema_v3.sql → 테스트용 realtime 스키마 스텁(send · messages · topic) →
     Stage 5.4.x 마이그레이션 → Stage 5.5 마이그레이션(= 실환경 tastecard-seoul-v3 과 같은 층) → 동작 검증.

확인하는 것
  A. 스키마·정책: session_topic 정책 1개(user_topic 정책 0) · qual 에 'session:'·'session_id'·session_alive ·
     트리거 함수(auth.sessions 순회 · 'session:' topic · 'user:' 없음 · security definer · anon/auth 실행 불가) ·
     트리거 존재 · 재적용 멱등
  B. 세션별 발송: 대상 사용자의 살아 있는 auth.sessions 마다 'session:<sid>' 하나씩 ·
     INSERT 는 대상만 · UPDATE/DELETE 는 대상+요청자 · 멀티기기(2세션 = 2메시지) ·
     not_after 지난 세션 제외 · 로그아웃(세션 행 삭제) 뒤 그 세션에 발송 0 · 'user:' topic 메시지 0
  C. 수신 RLS(realtime.messages): 자기 세션 topic 만 select · 다른 세션/다른 사람 topic 0행 ·
     로그아웃(세션 삭제) 0행 · session_id claim 누락 0행 · anon 0행
  D. 메모 FK 제거 보강: 임의 UID 메모 생성 차단(not_followed) · 팔로우 관계 메모 저장 ·
     타인 메모 무단 조회 0행 · rate limit(rl:note 300/h) 우회 없음
  E. Stage 5.5 계정 삭제 로컬 보강(2026-12-27): 호스트 삭제 → 모임 종료·초대 무효 · 즉시 파기 ·
     삭제 계정 기존 토큰 차단(session_alive false·RPC 403·RLS 0행·realtime 세션 topic 0행) ·
     동일 이메일 재가입(새 UID)이 이전 UID 데이터와 연결되지 않음 · 보존 메모 정책 유지
  F. verify.sql §22

실행:
    python3 -m http.server 8811 --bind 127.0.0.1   (tastecard-web 루트)
    python3 tests/sql/run_v3_stage55_tests.py
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_v3_sql_tests import Db, Runner, card_payload, err_code, err_hint, err_msg, result

H = "11111111-1111-4111-8111-111111111111"   # 대상(호스트)
A = "22222222-2222-4222-8222-222222222222"   # 요청자
B = "33333333-3333-4333-8333-333333333333"   # 두 번째 요청자
S2 = "99999999-9999-4999-8999-999999999999"  # H 의 두 번째 기기 세션
S3 = "88888888-8888-4888-8888-888888888888"  # H 의 만료된 세션(not_after 과거)
S4 = "77777777-7777-4777-8777-777777777777"  # H 의 로그아웃 뒤 새 세션
RANDOM_UID = "66666666-6666-4666-8666-666666666666"
MAIL = {H: "h55@example.com", A: "a55@example.com", B: "b55@example.com"}
HANDLE = {H: "host55", A: "alpha55", B: "bravo55"}

REALTIME_STUB = """
create schema if not exists realtime;
create table if not exists realtime.messages (
  id bigserial primary key,
  topic text not null,
  extension text not null default 'broadcast',
  payload jsonb,
  event text,
  private boolean not null default false,
  inserted_at timestamptz not null default now()
);
alter table realtime.messages enable row level security;
grant usage on schema realtime to anon, authenticated;
grant select on realtime.messages to anon, authenticated;
create or replace function realtime.topic() returns text language sql stable as $$
  select coalesce(current_setting('realtime.topic', true), '')
$$;
create or replace function realtime.send(p_payload jsonb, p_event text, p_topic text, p_private boolean default false)
returns void language plpgsql security definer as $$
begin
  insert into realtime.messages (topic, extension, payload, event, private)
  values (p_topic, 'broadcast', p_payload, p_event, coalesce(p_private, false));
end $$;
"""


def rows(res):
    return (res or {}).get("rows") or []


def one(res):
    r = rows(res)
    return r[0] if r else {}


def ok(res):
    return (res or {}).get("ok") is True


def cnt(db, sql, params=None):
    return (one(db.q(sql, params)) or {}).get("n")


def pro_src(db, name, args):
    r = one(db.q("select prosrc from pg_proc p join pg_namespace n on n.oid=p.pronamespace "
                 "where n.nspname='public' and p.proname=$1 and pg_get_function_identity_arguments(p.oid)=$2", [name, args]))
    return r.get("prosrc") or ""


def set_claims(db, uid, session_id="__auto__"):
    """JWT claims 설정 — session_id='__auto__' 면 생략(harness 가 uid 로 채움). None 이면 claim 키를 null 로."""
    db.exec("reset role")
    claims = {"sub": uid, "role": "authenticated"}
    if session_id != "__auto__":
        claims["session_id"] = session_id
    db.exec("select set_config('request.jwt.claims', '%s', false);" % json.dumps(claims))
    return db.exec("set role authenticated;")


def topics(db):
    return [x["topic"] for x in rows(db.q("select topic from realtime.messages order by id"))]


def make_profile(db, uid):
    db.as_perm(uid, MAIL[uid])
    return db.rpc("tastecard_v3_save_profile_card", {
        "p_card": card_payload(nameKo="가상" + HANDLE[uid][:5], nameEn=HANDLE[uid]), "p_expected_version": 0,
        "p_adult_confirmed": True, "p_handle": HANDLE[uid]})


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        db = Db(page)

        # ============================================================
        r.section("A. Stage 5.5 마이그레이션 적용 · 정책 · 트리거")
        boot = db.boot()
        r.check("A1 v2.4 + v3 스키마 부트", boot.get("ok") is True, json.dumps(boot, ensure_ascii=False)[:300])
        for path in ("/migrations/v3.0/stage4b3_theme_color_draft.sql",
                     "/migrations/v3.0/stage542_account_deletion_security.sql",
                     "/migrations/v3.0/stage542_gathering_datetime_dto.sql",
                     "/migrations/v3.0/stage543_final_security.sql"):
            sql = page.evaluate("async (p) => await (await fetch(p)).text()", path)
            res = page.evaluate("(s) => window.TC.exec(s)", sql)
            r.check("A2 적용 %s" % os.path.basename(path), ok(res), json.dumps((res or {}).get("error"), ensure_ascii=False)[:300])

        # 테스트용 realtime 스키마 스텁 (실제 Supabase 의 realtime.send · messages · topic 흉내)
        stub = db.exec(REALTIME_STUB)
        r.check("A3 테스트용 realtime 스키마 스텁 생성(send · messages · topic)",
                ok(stub), json.dumps((stub or {}).get("error"), ensure_ascii=False)[:300])

        sql55 = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage55_session_topic_realtime.sql")
        res = page.evaluate("(s) => window.TC.exec(s)", sql55)
        r.check("A4 Stage 5.5 마이그레이션 적용", ok(res), json.dumps((res or {}).get("error"), ensure_ascii=False)[:300])
        res = page.evaluate("(s) => window.TC.exec(s)", sql55)
        r.check("A5 Stage 5.5 마이그레이션 재적용(멱등)", ok(res), json.dumps((res or {}).get("error"), ensure_ascii=False)[:300])

        pol = rows(db.q("""select policyname, coalesce(qual,'') as qual, cmd, roles::text as roles
                             from pg_policies where schemaname='realtime' and tablename='messages' order by 1"""))
        names = [p["policyname"] for p in pol]
        r.check("A6 realtime.messages 정책 — session_topic 1개만 · 기존 user_topic 정책 삭제",
                names == ["tastecard_v3_realtime_session_topic_select"], names)
        qual = (pol[0]["qual"] if pol else "") or ""
        r.check("A7 session_topic 정책 qual — topic = 'session:' || JWT session_id AND session_alive",
                ("'session:'" in qual and "session_id" in qual and "tastecard_v3_session_alive" in qual),
                qual[:300])

        sig = one(db.q("""select pg_get_functiondef('public.tastecard_v3_follow_request_signal()'::regprocedure) as def,
                                 (select prosecdef from pg_proc where oid='public.tastecard_v3_follow_request_signal()'::regprocedure) as secdef,
                                 has_function_privilege('authenticated','public.tastecard_v3_follow_request_signal()','execute') as auth_can,
                                 has_function_privilege('anon','public.tastecard_v3_follow_request_signal()','execute') as anon_can""")) or {}
        sig_def = sig.get("def") or ""
        r.check("A8 신호 함수 — auth.sessions 순회 · 'session:' topic · 'user:' 없음 · realtime.send",
                ("auth.sessions" in sig_def and "'session:'" in sig_def and "'user:'" not in sig_def
                 and "realtime.send" in sig_def and "not_after" in sig_def), sig_def[:200])
        r.check("A9 신호 함수 — security definer · anon/authenticated 실행 불가(트리거 전용)",
                sig.get("secdef") is True and sig.get("auth_can") is False and sig.get("anon_can") is False, sig)
        trig = cnt(db, "select count(*)::int as n from pg_trigger where tgrelid='public.follow_requests'::regclass and tgname='tastecard_v3_follow_request_signal_trg'")
        r.check("A10 follow_requests 신호 트리거 존재", trig == 1, trig)

        # ============================================================
        r.section("B. 세션별 발송 — 살아 있는 세션에만 · 멀티기기 · 만료 제외 · 로그아웃 뒤 0")
        for uid in (H, A, B):
            res = make_profile(db, uid)
            if not ok(res):
                r.check("B0 프로필 저장 실패 %s %s" % (uid[:4], err_hint(res)), False, err_hint(res))
        db.as_owner()
        db.exec("delete from realtime.messages;")

        # 1) INSERT → 대상(H) 의 세션(harness 기본 세션 id = H) 하나에만
        set_claims(db, A)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": H})
        db.as_owner()
        t1 = topics(db)
        r.check("B1 INSERT 신호 — 대상 H 의 세션 topic 하나에만 발송(요청자 A 에게는 없음 · 'user:' 0)",
                t1 == ["session:%s" % H], t1)

        # 2) 멀티기기: H 에 두 번째 세션 S2 추가 → B 의 요청은 H·S2 두 세션에 각각
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (S2, H))
        db.exec("delete from realtime.messages;")
        set_claims(db, B)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": H})
        db.as_owner()
        t2 = sorted(topics(db))
        r.check("B2 멀티기기 — H 의 살아 있는 두 세션(H·S2)에 하나씩(2건)", t2 == sorted(["session:%s" % H, "session:%s" % S2]), t2)

        # 3) 만료 세션(not_after 과거)은 제외
        db.exec("insert into auth.sessions (id, user_id, not_after) values ('%s','%s', now() - interval '1 hour')" % (S3, H))
        db.exec("insert into auth.users (id, email, is_anonymous) values ('%s','c55@example.com',false)" % RANDOM_UID.replace("6", "5", 0))
        # 세 번째 요청자는 follows 정리 후 다시 요청 — A 의 pending 요청을 취소(owner) 후 재요청
        db.exec("update public.follow_requests set status='cancelled', responded_at=now() where requester_id='%s' and target_id='%s' and status='pending'" % (A, H))
        db.exec("delete from realtime.messages;")
        set_claims(db, A)
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": H})
        db.as_owner()
        t3 = sorted(topics(db))
        r.check("B3 만료 세션(not_after 과거)은 발송 제외 — H·S2 2건만(S3 없음)",
                t3 == sorted(["session:%s" % H, "session:%s" % S2]), t3)

        # 4) UPDATE → 대상(H 세션들) + 요청자(A 세션). H·S2·A 각각 1건, S3 없음
        db.exec("delete from realtime.messages;")
        db.exec("update public.follow_requests set status='accepted', responded_at=now() where requester_id='%s' and target_id='%s' and status='pending'" % (A, H))
        t4 = sorted(topics(db))
        r.check("B4 UPDATE 신호 — 대상(H·S2) + 요청자(A) 세션 각각(총 3건 · S3 없음)",
                t4 == sorted(["session:%s" % H, "session:%s" % S2, "session:%s" % A]), t4)

        # 5) 로그아웃(H 의 모든 세션 행 삭제) 뒤에는 H 세션 topic 으로 0건 — 변조 클라이언트가 채널을 유지해도 신규 신호 없음
        db.exec("delete from auth.sessions where user_id='%s'" % H)
        db.exec("delete from realtime.messages;")
        # B 의 요청을 H 가 승인/거절하거나, owner 가 UPDATE 하면 트리거가 target=H(세션 0)·requester=B(세션 1) 로 발송
        db.exec("update public.follow_requests set status='rejected', responded_at=now() where requester_id='%s' and target_id='%s' and status='pending'" % (B, H))
        t5 = topics(db)
        r.check("B5 로그아웃(세션 0) 대상 H 에게는 신호 0 — 요청자 B 세션 1건만",
                t5 == ["session:%s" % B], t5)
        r.check("B6 전체 메시지 중 'user:' topic 0건('session:' topic 만 사용)",
                all(t.startswith("session:") for t in topics(db)), topics(db))

        # 6) DELETE(요청 삭제) → OLD 의 target·requester. H 는 세션 0, A 는 세션 1
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (S4, H))
        db.exec("delete from realtime.messages;")
        db.exec("delete from public.follow_requests where requester_id='%s' and target_id='%s' and status='accepted'" % (A, H))
        t6 = sorted(topics(db))
        r.check("B7 DELETE 신호 — 남은 H 세션(S4) + 요청자 A 세션 각각(새 세션에 발송)",
                t6 == sorted(["session:%s" % S4, "session:%s" % A]), t6)

        # ============================================================
        r.section("C. 수신 RLS — realtime.messages (realtime.topic = 요청 topic 일 때 자기 세션 topic 만 보임 · authorize 동치)")
        db.exec("delete from realtime.messages;")
        pl = json.dumps({"kind": "follow_request_changed"}).replace("'", "''")
        db.exec("insert into realtime.messages (topic, payload, event, private) values "
                "('session:%s', '%s'::jsonb, 'signal', true),"
                "('session:%s', '%s'::jsonb, 'signal', true)" % (A, pl, B, pl))

        def sel_as(uid, session_claim, topic):
            set_claims(db, uid, session_claim)
            if topic is None:
                db.exec("select set_config('realtime.topic', '', false);")
            else:
                db.exec("select set_config('realtime.topic', '%s', false);" % topic)
            # realtime.authorize 와 같은 의미: 요청한 topic 을 realtime.topic 으로 두고 그 topic 행이 보이는지(RLS 통과) 확인.
            res = db.q("select count(*)::int as n from realtime.messages where topic = $1", [topic])
            db.as_owner()
            if not res.get("ok"):
                return {"error": res.get("error")}
            return one(res).get("n")

        c1 = sel_as(A, "__auto__", "session:%s" % A)
        r.check("C1 A(세션 A) 가 자기 topic 'session:<A>' 를 select → 1행", c1 == 1, c1)
        r.check("C2 A 가 다른 사람 topic 'session:<B>' 를 select → 0행",
                sel_as(A, "__auto__", "session:%s" % B) == 0, None)
        r.check("C3 A 가 다른 세션 id 를 claim 으로 자기 topic 을 요청해도 → 0행(다른 세션의 sid 불일치)",
                sel_as(A, "99999999-9999-4999-8999-999999999999", "session:99999999-9999-4999-8999-999999999999") == 0, None)
        r.check("C4 session_id claim 이 없는 토큰(session_id:null) → 0행",
                sel_as(A, None, "session:%s" % A) == 0, None)
        r.check("C5 기존 'user:<uid>' topic 은 정책이 없어 0행",
                sel_as(A, "__auto__", "user:%s" % A) == 0, None)

        # 로그아웃(A 세션 삭제) 뒤 0행
        db.exec("delete from auth.sessions where user_id='%s'" % A)
        r.check("C6 로그아웃(세션 삭제) 뒤 A 자기 topic → 0행(session_alive false)",
                sel_as(A, "__auto__", "session:%s" % A) == 0, None)

        # anon
        db.as_anon()
        db.exec("select set_config('realtime.topic', 'session:%s', false);" % B)
        an = one(db.q("select count(*)::int as n from realtime.messages")).get("n")
        db.as_owner()
        r.check("C7 anon 역할 → 0행", an == 0, an)

        # ============================================================
        r.section("D. 메모 FK(followee_id) 제거 보강 — 임의 UID · 무단 조회 · rate limit")
        # A 는 로그아웃 상태 → 세션 복구(로그인)
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (A, A))
        db.exec("insert into public.follows (follower_id, followee_id) values ('%s','%s') on conflict do nothing" % (A, H))
        db.exec("delete from public.personal_notes")

        set_claims(db, A)
        res = db.rpc("tastecard_v3_save_note", {"p_user": RANDOM_UID, "p_note": "임의 UID 메모 시도"})
        r.check("D1 팔로우 관계 없는 임의 UID 로 메모 저장 → not_followed/not_found (FK 제거 뒤에도 차단)",
                err_hint(res) in ("not_followed", "not_found"), (err_code(res), err_hint(res), err_msg(res)[:120]))
        res = db.rpc("tastecard_v3_save_note", {"p_user": H, "p_note": "A가 H에게 남긴 메모"})
        r.check("D2 팔로우 중인 H 에게 메모 저장 → 성공", ok(res) and result(res).get("note") == "A가 H에게 남긴 메모", result(res))

        db.as_owner()
        n = cnt(db, "select count(*)::int as n from public.personal_notes")
        r.check("D3 personal_notes 행은 A→H 1건만(임의 UID 행 0)", n == 1, n)

        # 무단 조회: B 는 A 의 메모를 direct SELECT 로도 RPC 로도 못 본다
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (B, B))
        set_claims(db, B)
        bn = one(db.q("select count(*)::int as n from public.personal_notes")).get("n")
        r.check("D4 B 의 direct SELECT personal_notes → 0행(RLS owner_id=auth.uid())", bn == 0, bn)
        g = result(db.rpc("tastecard_v3_get_note", {"p_user": H}))
        r.check("D5 B 의 get_note(H) → note 없음(누설 0)", (g.get("note") in (None, "")), g)
        db.as_owner()

        # rate limit: rl:note 300/h — 300건 기록 후 저장 시도 → rate_limited
        db.exec("insert into public.network_events (kind, actor, action, subject_key) "
                "select 'rate', '%s', 'rl:note', 'user:%s' from generate_series(1, 300)" % (A, A))
        set_claims(db, A)
        res = db.rpc("tastecard_v3_save_note", {"p_user": H, "p_note": "rate limit 시도"})
        r.check("D6 rl:note 300/h 초과 시 저장 거부(rate_limited) — FK 제거가 rate limit 을 우회시키지 않는다",
                err_hint(res) == "rate_limited", (err_code(res), err_hint(res)))
        db.as_owner()

        # ============================================================
        r.section("E. 계정 삭제 · 동일 이메일 재가입 비연결 · 삭제 계정 기존 토큰 차단 (Stage 5.5 로컬 보강)")
        # 준비: H·A 세션 복구(로그인) · H 호스트 모임 + 초대 토큰 · A→H 팔로우/메모(기존 D2)
        db.as_owner()
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (H, H))
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (A, A))
        db.exec("insert into public.follows (follower_id, followee_id) values ('%s','%s') on conflict do nothing" % (A, H))
        set_claims(db, H)
        g_h = result(db.rpc("tastecard_create_gathering", {
            "p_title": "Stage 5.5 삭제 검증 모임(가상)", "p_default_region": "서초",
            "p_max_members": 30, "p_adult_confirmed": True}))
        gid55 = g_h.get("id")
        tok55 = result(db.rpc("tastecard_get_invite_token", {"p_gathering": gid55})).get("invite_token") if gid55 else None
        db.as_owner()
        r.check("E1 준비 — H 호스트 모임 · 초대 토큰 · A→H 팔로우/메모(내용 유지)",
                bool(gid55) and bool(tok55)
                and cnt(db, "select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2 and note=$3",
                        [A, H, "A가 H에게 남긴 메모"]) == 1,
                (gid55, tok55))

        # H 삭제(본인 세션으로)
        db.exec("delete from realtime.messages;")
        set_claims(db, H)
        del55 = result(db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True}))
        db.as_owner()
        r.check("E2 호스트 삭제 — deleted·authAccountDeleted · 호스트 모임 종료 · 초대 무효(행 0) · H 세션/유저 0",
                del55.get("ok") is True and del55.get("deleted") is True and del55.get("authAccountDeleted") is True
                and (del55.get("gatheringsClosed") or 0) >= 1
                and one(db.q("select status from public.gatherings where id=$1", [gid55])).get("status") == "closed"
                and cnt(db, "select count(*)::int as n from public.gathering_invites where gathering_id=$1", [gid55]) == 0
                and cnt(db, "select count(*)::int as n from auth.sessions where user_id=$1", [H]) == 0
                and cnt(db, "select count(*)::int as n from auth.users where id=$1", [H]) == 0, del55)

        # 삭제 계정 기존 토큰: 세션 생존 false · 보호 RPC 403 · RLS 0행 · realtime 세션 topic 0행
        set_claims(db, H, H)
        sa = one(db.q("select public.tastecard_v3_session_alive() as v")).get("v")
        mp = db.rpc("tastecard_v3_get_my_profile", {})
        db.as_owner()
        r.check("E3 삭제 계정 기존 JWT — session_alive false · 보호 RPC 403 session_expired(계정 부활 0)",
                sa is False and err_hint(mp) == "session_expired"
                and cnt(db, "select count(*)::int as n from auth.users where id=$1", [H]) == 0,
                (sa, err_hint(mp)))
        set_claims(db, H, H)
        db.exec("select set_config('realtime.topic', 'session:%s', false);" % H)
        rm_old = one(db.q("select count(*)::int as n from realtime.messages where topic=$1", ["session:%s" % H])).get("n")
        rls_old = one(db.q("select count(*)::int as n from public.profile_cards")).get("n")
        db.as_owner()
        r.check("E4 삭제 계정 기존 JWT — realtime.messages 자기 세션 topic 0행(RLS) · 직접 SELECT profile_cards 0행",
                (rm_old or 0) == 0 and (rls_old or 0) == 0, (rm_old, rls_old))

        # 즉시 파기 — H 명함·연락처·알레르기·멤버십·팔로우·요청·차단 0행
        purge = {
            "profile_cards": "user_id=$1",
            "gathering_members": "user_id=$1",
            "follows": "follower_id=$1 or followee_id=$1",
            "follow_requests": "requester_id=$1 or target_id=$1",
            "blocks": "blocker_id=$1 or blocked_id=$1",
        }
        left = {t: cnt(db, "select count(*)::int as n from public.%s where %s" % (t, cond), [H]) for t, cond in purge.items()}
        left["cards"] = cnt(db, "select count(*)::int as n from public.cards where owner_id=$1", [H])
        left["card_contact"] = cnt(db, "select count(*)::int as n from public.card_contact where owner_id=$1", [H])
        left["card_allergy"] = cnt(db, "select count(*)::int as n from public.card_allergy where owner_id=$1", [H])
        r.check("E5 삭제 즉시 파기 — H 프로필·모임명함·연락처·알레르기·멤버십·팔로우·요청·차단 0행",
                all(v == 0 for v in left.values()), left)

        # 보존 정책(무변경) — 타인 A 가 H 에게 쓴 비공개 메모는 내용 그대로 · 삭제 H 의 프로필은 not_found
        set_claims(db, A)
        gn55 = result(db.rpc("tastecard_v3_get_note", {"p_user": H}))
        gs55 = db.rpc("tastecard_v3_get_shared_profile", {"p_user": H})
        db.as_owner()
        r.check("E6 보존 메모 정책 유지 — A→H 비공개 메모 내용 그대로(get_note) · 삭제 계정 프로필 not_found",
                gn55.get("note") == "A가 H에게 남긴 메모" and err_hint(gs55) == "not_found", (gn55, err_hint(gs55)))

        # 동일 이메일 재가입 → 새 UID(H2). 이전 H 와 자동 연결 0
        H2 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        db.as_perm(H2, MAIL[H])
        db.as_owner()
        r.check("E7 동일 이메일 재가입 — 새 auth.users 행(H2) 생성 · H2 ≠ H · 이메일 동일",
                cnt(db, "select count(*)::int as n from auth.users where id=$1 and email=$2", [H2, MAIL[H]]) == 1 and H2 != H,
                (H2, MAIL[H]))
        set_claims(db, H2)
        sa2 = one(db.q("select public.tastecard_v3_session_alive() as v")).get("v")
        prof2 = result(db.rpc("tastecard_v3_get_my_profile", {}))
        gl2 = result(db.rpc("tastecard_v3_list_gatherings", {"p_limit": 50}))
        note2 = result(db.rpc("tastecard_v3_get_note", {"p_user": A}))
        db.as_owner()
        prof_txt = json.dumps(prof2, ensure_ascii=False)
        r.check("E8 재가입 새 UID 프로필 — session_alive true · 새 계정은 빈 상태(이전 핸들·명함·모임 0 · A 메모 비연결)",
                sa2 is True
                and HANDLE[H] not in prof_txt
                and (prof2.get("exists") is False or not (prof2.get("card") or {}).get("nameKo"))
                and len(gl2.get("items") or []) == 0
                and (note2.get("note") in (None, ""))
                and cnt(db, "select count(*)::int as n from public.personal_notes where followee_id=$1", [H2]) == 0,
                (sa2, prof_txt[:160], len(gl2.get("items") or []), note2))
        set_claims(db, H2)
        old_prof = db.rpc("tastecard_v3_get_shared_profile", {"p_user": H})
        old_note = result(db.rpc("tastecard_v3_get_note", {"p_user": H}))
        db.as_owner()
        r.check("E9 재가입 계정은 이전 UID 데이터와 연결되지 않는다 — 옛 H 프로필 not_found · H2→H 메모 0 · H2 팔로우 0",
                err_hint(old_prof) == "not_found"
                and (old_note.get("note") in (None, ""))
                and cnt(db, "select count(*)::int as n from public.follows where follower_id=$1 or followee_id=$1", [H2]) == 0,
                (err_hint(old_prof), old_note))
        # 삭제 계정 토큰은 재가입 뒤에도 차단 유지
        set_claims(db, H, H)
        sa_old2 = one(db.q("select public.tastecard_v3_session_alive() as v")).get("v")
        mp_old2 = db.rpc("tastecard_v3_get_my_profile", {})
        db.as_owner()
        r.check("E10 동일 이메일 재가입 뒤에도 삭제 계정(H) 기존 토큰은 계속 차단 — session_alive false · 403 session_expired",
                sa_old2 is False and err_hint(mp_old2) == "session_expired", (sa_old2, err_hint(mp_old2)))

        # ============================================================
        r.section("F. verify.sql §22")
        verify_sql = db.p.evaluate("fetch('/migrations/v3.0/verify.sql').then(r => r.text())")
        r.check("F1 verify.sql 에 §22 Stage 5.5 확인이 있다(stage55_realtime_session_topic · stage55_session_topic_policy)",
                "stage55_realtime_session_topic" in verify_sql and "stage55_session_topic_policy" in verify_sql, None)

        browser.close()

    print("\n" + "=" * 64)
    print("Stage 5.5 SQL 검증: 통과 %d · 실패 %d" % (len(r.passed), len(r.failed)))
    print("=" * 64)
    for name, detail in r.failed:
        print("  FAIL", name, str(detail)[:300])
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
