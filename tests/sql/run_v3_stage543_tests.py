#!/usr/bin/env python3
"""TasteCard v3.0 Stage 5.4.3 — 최종 보안 보완(세션 생존 검증 전면 적용 · 메모 보존 · roster handle) 검증 (PGlite).

흐름: v2.4 베이스라인 + v3/schema_v3.sql → Stage 4B.3 초안 → Stage 5.4.2 마이그레이션 2개 → Stage 5.4.3 마이그레이션
     (= 실환경 tastecard-seoul-v3 와 같은 층) → 동작 검증.

확인하는 것
  A. 스키마·정책: session_alive(authenticated 전용) · v3 SELECT 정책 12개 + v2.4 정책 2개에 세션 확인 ·
     can_read_card/contact/allergy·is_host·require_* 관문에 세션 확인 · personal_notes followee_id FK 제거(owner FK 만) ·
     delete_my_profile(내가 쓴 메모만 삭제·세션 확인) · roster handle
  B. 세션 생존 동작: 읽기 전용 트랜잭션 호환 · 로그아웃(세션 삭제) 뒤 보호 RPC 읽기/쓰기·v2.4 RPC·직접 REST/RLS 전부 차단 ·
     session_id claim 누락 차단 · 멀티기기(다른 세션) 유지 · 익명 세션 정상 참여·로그아웃 차단
  C. 계정 삭제 뒤 개인 메모 보존(PO 추가 승인): H→A 삭제 · A→H 보존 · A→B·B→A 제3자 보존 · D→A 보존 ·
     A 가 get_note/get_archive/list_archive 로 A→H 메모 접근 · 기존 JWT 차단·멱등 · 로그아웃 토큰 삭제 거부

실행:
    python3 -m http.server 8811 --bind 127.0.0.1   (tastecard-web 루트)
    python3 tests/sql/run_v3_stage543_tests.py
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_v3_sql_tests import Db, Runner, card_payload, err_code, err_hint, err_msg, result

H = "11111111-1111-4111-8111-111111111111"   # 호스트 — 계정 삭제 대상
A = "22222222-2222-4222-8222-222222222222"   # 참석자(다른 모임 호스트)
B = "33333333-3333-4333-8333-333333333333"   # 참석자
D = "44444444-4444-4444-8444-444444444444"   # 제3자(삭제 안 함)
G = "77777777-7777-4777-8777-777777777777"   # 익명 게스트
S2 = "99999999-9999-4999-8999-999999999999"  # A 의 두 번째 기기 세션
MAIL = {H: "h543@example.com", A: "a543@example.com", B: "b543@example.com", D: "d543@example.com"}
HANDLE = {H: "host543", A: "alpha543", B: "bravo543", D: "delta543"}
V3_TABLES = ["profile_cards", "profile_sensitive", "follows", "follow_permissions", "follow_requests",
             "follow_request_intros", "personal_notes", "contact_groups", "contact_group_members",
             "blocks", "archive_consents", "archive_entries"]
V24_TABLES = ["gatherings", "gathering_members", "cards", "card_contact", "card_allergy",
              "gathering_invites", "gathering_bans", "cards_view"]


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
    """JWT claims 설정(계정 행은 건드리지 않음). session_id='__auto__' 면 생략 → harness auth.jwt 가 uid 로 채움.
    session_id=None 이면 claim 키를 null 로 넣어 'session_id 누락' 토큰을 재현합니다."""
    db.exec("reset role")
    claims = {"sub": uid, "role": "authenticated"}
    if session_id != "__auto__":
        claims["session_id"] = session_id
    db.exec("select set_config('request.jwt.claims', '%s', false);" % json.dumps(claims))
    return db.exec("set role authenticated;")


def logout_uid(db, uid):
    """해당 사용자의 모든 세션 행 삭제(로그아웃 재현)."""
    db.as_owner()
    return db.exec("delete from auth.sessions where user_id='%s'::uuid" % uid)


def make_profile(db, uid):
    db.as_perm(uid, MAIL[uid])
    return db.rpc("tastecard_v3_save_profile_card", {
        "p_card": card_payload(nameKo="가상" + HANDLE[uid][:5], nameEn=HANDLE[uid]), "p_expected_version": 0,
        "p_adult_confirmed": True, "p_handle": HANDLE[uid]})


def save_card_payload(name):
    return {"name_ko": name, "name_en": name, "likes": ["한식"], "avoids": ["고수"], "notes": ["조용한 자리"],
            "into": ["골프"], "regions": ["서울"], "drink_preferences": ["와인"], "no_alcohol": False, "role": "",
            "contact": "", "allergies": [], "allergy_none": True, "theme": "ivory"}


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        db = Db(page)

        # ============================================================
        r.section("A. 부트 · Stage 5.4.3 마이그레이션 적용 · 스키마/정책")
        boot = db.boot()
        r.check("A1 v2.4 + v3 스키마 부트", boot.get("ok") is True, json.dumps(boot, ensure_ascii=False)[:300])
        for path in ("/migrations/v3.0/stage4b3_theme_color_draft.sql",
                     "/migrations/v3.0/stage542_account_deletion_security.sql",
                     "/migrations/v3.0/stage542_gathering_datetime_dto.sql",
                     "/migrations/v3.0/stage543_final_security.sql"):
            sql = page.evaluate("async (p) => await (await fetch(p)).text()", path)
            res = page.evaluate("(s) => window.TC.exec(s)", sql)
            r.check("A2 적용 %s" % os.path.basename(path), ok(res), json.dumps((res or {}).get("error"), ensure_ascii=False)[:300])
        sql543 = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage543_final_security.sql")
        r.check("A3 Stage 5.4.3 마이그레이션 재적용(멱등)", ok(page.evaluate("(s) => window.TC.exec(s)", sql543)))

        priv = one(db.q("""select has_function_privilege('authenticated', 'public.tastecard_v3_session_alive()', 'execute') as auth_ok,
                                  has_function_privilege('anon', 'public.tastecard_v3_session_alive()', 'execute') as anon_ok,
                                  has_function_privilege('public', 'public.tastecard_v3_session_alive()', 'execute') as pub_ok"""))
        r.check("A4 tastecard_v3_session_alive — authenticated 만 실행 가능(anon/public 불가)",
                priv.get("auth_ok") is True and priv.get("anon_ok") is False and priv.get("pub_ok") is False, priv)
        aud = result(db.rpc("tastecard_v3_audit_function_privileges"))
        r.check("A5 v3 권한 감사 ok · 내부 헬퍼 누수 0 · 공개 RPC 누락 0",
                aud.get("ok") is True and aud.get("internal_helpers_executable") == [] and aud.get("public_rpc_missing_grant") == [], aud)

        fks = rows(db.q("select pg_get_constraintdef(oid) as d from pg_constraint where conrelid='public.personal_notes'::regclass and contype='f'"))
        r.check("A6 personal_notes FK — owner_id(auth.users) 1개만 유지 · followee_id FK 없음",
                len(fks) == 1 and "owner_id" in fks[0]["d"] and "followee_id" not in fks[0]["d"], fks)

        p3 = cnt(db, "select count(*)::int as n from pg_policies where schemaname='public' and cmd='SELECT' and tablename = any($1) and coalesce(qual,'') like '%tastecard_v3_session_alive%'", [V3_TABLES])
        r.check("A7 v3 SELECT 정책 12개 전부에 세션 생존 확인", p3 == 12, p3)
        p24 = cnt(db, "select count(*)::int as n from pg_policies where schemaname='public' and tablename in ('gatherings','gathering_members') and coalesce(qual,'') like '%tastecard_v3_session_alive%'")
        r.check("A8 v2.4 gatherings·gathering_members 정책에도 세션 생존 확인", p24 == 2, p24)

        del_src = pro_src(db, "tastecard_v3_delete_my_profile", "p_confirm boolean")
        r.check("A9 delete_my_profile — 세션 확인 + 내가 쓴 메모만 삭제(양방향 삭제 제거)",
                ("tastecard_v3_session_alive" in del_src) and ("delete from public.personal_notes where owner_id = v_uid;" in del_src)
                and ("personal_notes where owner_id = v_uid or followee_id" not in del_src), del_src[:0])
        ro_src = pro_src(db, "tastecard_v3_get_gathering_roster", "p_gathering uuid")
        r.check("A10 roster RPC — visible 항목에 handle 포함", "'handle', v_handle" in ro_src, len(ro_src))

        helpers = {n: pro_src(db, n, "p_gathering uuid, p_owner uuid") for n in ("tastecard_can_read_card", "tastecard_can_read_contact", "tastecard_can_read_allergy")}
        hs = pro_src(db, "tastecard_is_host", "p_gathering uuid")
        r.check("A11 v2.4 RLS 헬퍼(can_read_card/contact/allergy) · is_host 에 세션 생존 확인",
                all("tastecard_v3_session_alive" in v for v in helpers.values()) and "tastecard_v3_session_alive" in hs,
                [k for k, v in helpers.items() if "tastecard_v3_session_alive" not in v] + ([] if "tastecard_v3_session_alive" in hs else ["is_host"]))
        g = {n: pro_src(db, n, a) for n, a in (("tastecard_v3_require_uid", ""), ("tastecard_v3_require_permanent", ""), ("tastecard_require_uid", ""))}
        r.check("A12 RPC 관문(v3 require_uid·require_permanent · v2.4 require_uid)에 세션 생존 확인",
                all("tastecard_v3_session_alive" in v for v in g.values()), [k for k, v in g.items() if "tastecard_v3_session_alive" not in v])

        # ============================================================
        r.section("B. 세션 생존 동작 — 로그아웃 차단 · 읽기 전용 트랜잭션 · 멀티기기 · 익명")
        db.as_owner()
        for uid in (H, A, B, D):
            db.exec("insert into auth.users (id, email, is_anonymous) values ('%s','%s',false) on conflict (id) do nothing" % (uid, MAIL[uid]))
        for uid in (H, A, B, D):
            res = make_profile(db, uid)
            if not ok(res):
                r.check("B0 프로필 저장 실패 %s %s" % (uid[:4], err_hint(res)), False, err_hint(res))
        # 익명 게스트
        db.as_anon_user(G)
        r.check("B0b 익명 게스트 세션 준비", ok(db.as_anon_user(G)))

        # G1: H 호스트 · A·B·G 참석 / G2: A 호스트 · H 참석
        db.as_perm(H, MAIL[H])
        g1 = result(db.rpc("tastecard_create_gathering", {"p_title": "Stage543 호스트 모임", "p_adult_confirmed": True, "p_date": "2027-04-01", "p_description": "검증"}))
        g1id, g1slug = g1.get("id"), g1.get("slug")
        tok1 = result(db.rpc("tastecard_get_invite_token", {"p_gathering": g1id})).get("invite_token")
        res = db.rpc("tastecard_save_card", {"p_gathering": g1id, "p_payload": save_card_payload("가상호스트"), "p_consent": True})
        r.check("B1 H 모임 생성 + 카드 저장", bool(g1id) and ok(res), (g1.get("id"), err_hint(res)))
        for uid, nm in ((A, "가상알파"), (B, "가상브라보")):
            db.as_perm(uid, MAIL[uid])
            att = result(db.rpc("tastecard_begin_join_attempt", {"p_slug": g1slug}))
            jr = db.rpc("tastecard_join_gathering", {"p_slug": g1slug, "p_invite_token": tok1, "p_consent": True,
                                                    "p_contact_consent": True, "p_allergy_consent": True, "p_allergy_collect": True,
                                                    "p_attempt_id": att.get("attempt_id"), "p_adult_confirmed": True})
            sc = db.rpc("tastecard_save_card", {"p_gathering": g1id, "p_payload": save_card_payload(nm), "p_consent": True})
            if not (result(jr).get("id") and ok(sc)):
                r.check("B1 참석 실패 %s %s %s" % (uid[:4], err_hint(jr), err_hint(sc)), False, (err_hint(jr), err_hint(sc)))
        set_claims(db, G)   # 익명 게스트(세션 claim 은 harness 가 uid 로 채움)
        att = result(db.rpc("tastecard_begin_join_attempt", {"p_slug": g1slug}))
        jg = db.rpc("tastecard_join_gathering", {"p_slug": g1slug, "p_invite_token": tok1, "p_consent": True,
                                                "p_attempt_id": att.get("attempt_id"), "p_adult_confirmed": True})
        scg = db.rpc("tastecard_save_card", {"p_gathering": g1id, "p_payload": save_card_payload("익명게스트"), "p_consent": True})
        r.check("B1b 익명 게스트 정상 참여 + 카드 저장(v2.4 흐름)", bool(result(jg).get("id")) and ok(scg), (result(jg).get("id"), err_hint(scg)))
        db.as_perm(A, MAIL[A])
        g2 = result(db.rpc("tastecard_create_gathering", {"p_title": "Stage543 알파 모임", "p_adult_confirmed": True, "p_date_tbd": True}))
        g2id, g2slug = g2.get("id"), g2.get("slug")
        tok2 = result(db.rpc("tastecard_get_invite_token", {"p_gathering": g2id})).get("invite_token")
        db.rpc("tastecard_save_card", {"p_gathering": g2id, "p_payload": save_card_payload("가상알파"), "p_consent": True})
        db.as_perm(H, MAIL[H])
        att = result(db.rpc("tastecard_begin_join_attempt", {"p_slug": g2slug}))
        db.rpc("tastecard_join_gathering", {"p_slug": g2slug, "p_invite_token": tok2, "p_consent": True,
                                           "p_attempt_id": att.get("attempt_id"), "p_adult_confirmed": True})
        db.rpc("tastecard_save_card", {"p_gathering": g2id, "p_payload": save_card_payload("가상호스트"), "p_consent": True})

        # 팔로우·Archive 시드
        db.as_owner()
        db.exec("insert into public.follows (follower_id, followee_id) values ('{a}','{h}'),('{h}','{a}'),('{a}','{b}'),('{b}','{a}') on conflict do nothing".format(a=A, h=H, b=B))
        db.exec("insert into public.archive_consents (user_id, allow_archive, policy_version, consented_at) values ('{h}', true, '2026-12-v3.0', now()) on conflict (user_id) do update set allow_archive=true".format(h=H))
        db.exec("insert into public.archive_entries (owner_id, subject_id, reason, card, handle, name_ko, name_en, card_updated_at, card_status, consent_version) values "
                "('{a}','{h}','unfollowed','{{\"nameKo\":\"가상호스트\",\"theme\":\"ivory\",\"cardColor\":\"Ivory\"}}'::jsonb,'host543','가상호스트','host543',now(),'preserved','2026-12-v3.0') on conflict (owner_id, subject_id) do nothing".format(a=A, h=H))

        # ---- 읽기 전용 트랜잭션(PostgREST STABLE RPC) 호환
        db.as_perm(A, MAIL[A])
        db.exec("set default_transaction_read_only = on;")
        ro_l = db.rpc("tastecard_v3_list_gatherings", {"p_limit": 50})
        ro_p = db.rpc("tastecard_v3_get_my_profile", {})
        ro_r = db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": g1id})
        ro_n = db.rpc("tastecard_v3_get_note", {"p_user": H})
        db.as_owner()
        db.exec("set default_transaction_read_only = off;")
        r.check("B2 읽기 전용 트랜잭션에서 STABLE 조회 RPC(list_gatherings·get_my_profile·roster·get_note) 정상(세션 확인 포함)",
                boollike(ro_l) and boollike(ro_p) and boollike(ro_r) and boollike(ro_n),
                (err_code(ro_l), err_msg(ro_l)[:100], err_code(ro_r), err_msg(ro_r)[:100]))

        # ---- live 세션 기준선
        db.as_perm(A, MAIL[A])
        al = one(db.q("select public.tastecard_v3_session_alive() as v"))
        r.check("B3 살아 있는 세션 — session_alive true · get_my_profile 200", al.get("v") is True and one(db.rpc("tastecard_v3_get_my_profile", {})).get("result", {}).get("ok") is True, al)

        # ---- roster handle
        rr = result(db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": g1id}))
        items = rr.get("items") or []
        by = {}
        for it in items:
            by[it.get("userId")] = it
        r.check("B4 roster — visible 항목 handle 포함(H·A·B) · 개인 명함 없는 익명 참석자는 handle null",
                by.get(H, {}).get("handle") == "host543" and by.get(A, {}).get("handle") == "alpha543"
                and by.get(B, {}).get("handle") == "bravo543" and G in by and by.get(G, {}).get("handle") is None
                and "handle" in by.get(G, {}), [(it.get("displayName"), it.get("handle")) for it in items])

        # ---- 익명 세션 정상 (살아 있음)
        set_claims(db, G)
        ag = one(db.q("select public.tastecard_v3_session_alive() as v"))
        agl = db.rpc("tastecard_v3_list_gatherings", {"p_limit": 50})
        agc = db.rpc("tastecard_v3_get_my_gathering_card", {"p_gathering": g1id})
        ags = db.rpc("tastecard_save_card", {"p_gathering": g1id, "p_payload": save_card_payload("익명게스트"), "p_consent": True})
        r.check("B5 익명 세션 — session_alive true · list_gatherings·내 모임 카드·save_card 정상(정식 참여 흐름 유지)",
                ag.get("v") is True and boollike(agl) and boollike(agc) and ok(ags),
                (ag, err_hint(agl), err_hint(agc), err_hint(ags)))

        # ---- 멀티기기: A 두 번째 세션 S2 추가
        db.as_owner()
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (S2, A))
        set_claims(db, A, S2)
        m2 = one(db.q("select public.tastecard_v3_session_alive() as v"))
        m2p = db.rpc("tastecard_v3_get_my_profile", {})
        r.check("B6 멀티기기 — 두 번째 기기 세션(S2)으로 정상 조회", m2.get("v") is True and boollike(m2p), (m2, err_hint(m2p)))

        # ---- 기기1(세션 id = uid) 로그아웃 → 기존 토큰 차단
        db.as_owner()
        db.exec("delete from auth.sessions where id='%s'::uuid" % A)
        set_claims(db, A, A)   # 이 기기의 기존 access JWT claims (session_id=A)
        r.check("B7 로그아웃된 기기1 토큰 — session_alive false", one(db.q("select public.tastecard_v3_session_alive() as v")).get("v") is False)
        denied_rpc = [("tastecard_v3_get_my_profile", {}), ("tastecard_v3_account_state", {}), ("tastecard_v3_list_gatherings", {}),
                      ("tastecard_v3_get_gathering_roster", {"p_gathering": g1id}), ("tastecard_v3_get_note", {"p_user": H}),
                      ("tastecard_v3_list_archive", {}), ("tastecard_v3_get_shared_profile", {"p_user": H}),
                      ("tastecard_v3_save_note", {"p_user": B, "p_note": "로그아웃 시도"}), ("tastecard_v3_block_user", {"p_target": B}),
                      ("tastecard_v3_set_profile_sensitive", {"p_contact": "x@example.com"}),
                      ("tastecard_v3_set_archive_consent", {"p_allow": True}),
                      ("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="부활"), "p_expected_version": 1, "p_adult_confirmed": True}),
                      ("tastecard_v3_update_gathering_details", {"p_gathering": g2id, "p_description": "로그아웃 시도"}),
                      ("tastecard_v3_set_handle", {"p_handle": "alpha543x"}),
                      ("tastecard_create_gathering", {"p_title": "로그아웃 모임", "p_adult_confirmed": True}),
                      ("tastecard_save_card", {"p_gathering": g1id, "p_payload": save_card_payload("로그아웃"), "p_consent": True}),
                      ("tastecard_begin_join_attempt", {"p_slug": g1slug}),
                      ("tastecard_get_invite_token", {"p_gathering": g2id}),
                      ("tastecard_rotate_invite_token", {"p_gathering": g2id}),
                      ("tastecard_close_gathering", {"p_gathering": g2id}),
                      ("tastecard_leave_gathering", {"p_gathering": g1id})]
        bad = []
        for name, args in denied_rpc:
            res = db.rpc(name, args)
            if not (res.get("ok") is False and err_hint(res) == "session_expired"):
                bad.append((name, err_hint(res), err_code(res)))
        r.check("B8 로그아웃 토큰 — 보호 RPC 읽기/쓰기·v2.4 모임 RPC 21개 전부 403 session_expired", not bad, bad[:5])
        ih = one(db.q("select public.tastecard_is_host($1::uuid) as v", [g2id]))
        r.check("B9 로그아웃 토큰 — tastecard_is_host false(세션 없음)", ih.get("v") is False, ih)

        # 직접 REST/RLS SELECT — 전부 0행
        rest_counts = {}
        for t in V3_TABLES + V24_TABLES:
            q = db.q("select count(*)::int as n from public.%s" % t)
            rest_counts[t] = (q.get("rows") or [{}])[0].get("n") if q.get("ok") else ("ERR", err_msg(q)[:60])
        nz = {k: v for k, v in rest_counts.items() if v != 0}
        r.check("B10 로그아웃 토큰 — 직접 REST/RLS SELECT v3 12테이블 + v2.4 8테이블/뷰 전부 0행(cards_view 포함)", not nz, nz)

        # ---- 기기2(S2)는 계속 정상 — 멀티기기 유지
        set_claims(db, A, S2)
        d2 = db.rpc("tastecard_v3_get_my_profile", {})
        d2n = db.q("select count(*)::int as n from public.profile_cards")
        d2note = db.q("select count(*)::int as n from public.personal_notes")
        r.check("B11 로그아웃하지 않은 다른 기기(S2)는 계속 정상 — get_my_profile · RLS 행 표시(멀티기기 유지)",
                boollike(d2) and (one(d2n).get("n") or 0) >= 1 and d2note.get("ok"), (err_hint(d2), d2n))

        # ---- 기기2도 로그아웃하면 차단
        db.as_owner()
        db.exec("delete from auth.sessions where id='%s'::uuid" % S2)
        set_claims(db, A, S2)
        d2x = db.rpc("tastecard_v3_get_my_profile", {})
        r.check("B12 두 번째 기기 세션도 삭제하면 차단(session_expired)", err_hint(d2x) == "session_expired", err_hint(d2x))

        # ---- session_id claim 이 없는 토큰은 세션이 있어도 차단
        db.as_owner()
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (A, A))
        set_claims(db, A, None)
        ns = one(db.q("select public.tastecard_v3_session_alive() as v"))
        nsr = db.rpc("tastecard_v3_get_my_profile", {})
        r.check("B13 session_id claim 이 없는 토큰 — 세션 행이 있어도 session_alive false · RPC 403",
                ns.get("v") is False and err_hint(nsr) == "session_expired", (ns, err_hint(nsr)))

        # ---- 다시 정상 로그인(새 세션) 후 계속 진행
        db.as_owner()
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (A, A))
        db.as_perm(A, MAIL[A])
        r.check("B14 다시 로그인(새 세션) — 정상 조회 복구", boollike(db.rpc("tastecard_v3_get_my_profile", {})))

        # ---- 익명 게스트 로그아웃 → 차단 · 재로그인 → 정상
        logout_uid(db, G)
        set_claims(db, G, G)
        go = db.rpc("tastecard_save_card", {"p_gathering": g1id, "p_payload": save_card_payload("익명게스트"), "p_consent": True})
        r.check("B15 익명 세션 로그아웃(세션 삭제) → save_card 403 session_expired · session_alive false",
                err_hint(go) == "session_expired" and one(db.q("select public.tastecard_v3_session_alive() as v")).get("v") is False, err_hint(go))
        db.as_owner()
        db.exec("insert into auth.sessions (id, user_id) values ('%s','%s') on conflict (id) do nothing" % (G, G))
        set_claims(db, G, G)
        go2 = db.rpc("tastecard_save_card", {"p_gathering": g1id, "p_payload": save_card_payload("익명게스트"), "p_consent": True})
        r.check("B16 익명 게스트 재로그인(새 세션) → save_card 정상", ok(go2), err_hint(go2))

        # ============================================================
        r.section("C. 계정 삭제(H 호스트) — 개인 메모 보존(PO 추가 승인) · 접근 권한 · 기존 JWT")
        db.as_owner()
        db.exec("""insert into public.personal_notes (owner_id, followee_id, note) values
                   ('{h}','{a}','H 가 A 에 쓴 메모'), ('{a}','{h}','A 가 H 에 쓴 비공개 메모'), ('{a}','{b}','A 가 B 에 쓴 메모(제3자)'),
                   ('{b}','{a}','B 가 A 에 쓴 메모(제3자)'), ('{d}','{a}','D 가 A 에 쓴 메모(무관)')
                   on conflict (owner_id, followee_id) do update set note = excluded.note""".format(h=H, a=A, b=B, d=D))
        pre = cnt(db, "select count(*)::int as n from public.personal_notes")
        r.check("C0 준비 — 개인 메모 5행(H→A · A→H · A→B · B→A · D→A)", pre == 5, pre)

        db.as_perm(H, MAIL[H])
        delres = result(db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True}))
        r.check("C1 H 삭제 응답 — ok · deleted · authAccountDeleted · 호스트 모임 1 종료 · 탈퇴 2(호스트 모임 멤버십 포함) · 카드 2",
                delres.get("ok") is True and delres.get("deleted") is True and delres.get("authAccountDeleted") is True
                and delres.get("gatheringsClosed") == 1 and delres.get("gatheringsLeft") == 2 and delres.get("cardsDeleted") == 2, delres)

        db.as_owner()
        r.check("C2 H 가 쓴 메모(H→A) 파기 — owner_id=H 0행", cnt(db, "select count(*)::int as n from public.personal_notes where owner_id=$1", [H]) == 0)
        r.check("C3 타인 A 가 H 에게 쓴 비공개 메모(A→H) 보존 — owner=A · followee=H 1행(내용 그대로)",
                cnt(db, "select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2 and note='A 가 H 에 쓴 비공개 메모'", [A, H]) == 1)
        r.check("C4 제3자 메모 보존 — A→B · B→A · D→A 각 1행",
                cnt(db, "select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [A, B]) == 1
                and cnt(db, "select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [B, A]) == 1
                and cnt(db, "select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [D, A]) == 1)
        r.check("C5 보존 메모 포함 4행(H→A 만 사라짐) · followee_id=H 인 행 1행",
                cnt(db, "select count(*)::int as n from public.personal_notes") == 4
                and cnt(db, "select count(*)::int as n from public.personal_notes where followee_id=$1", [H]) == 1)
        r.check("C6 H 계정·세션 삭제 · Archive 스냅샷 purged(카드·핸들·이름 null) 보존 · H 보관 동의 삭제",
                cnt(db, "select count(*)::int as n from auth.users where id=$1", [H]) == 0
                and cnt(db, "select count(*)::int as n from auth.sessions where user_id=$1", [H]) == 0
                and one(db.q("select card_status, card, handle, name_ko, name_en from public.archive_entries where owner_id=$1 and subject_id=$2", [A, H])).get("card_status") == "purged"
                and one(db.q("select card from public.archive_entries where owner_id=$1 and subject_id=$2", [A, H])).get("card") is None
                and cnt(db, "select count(*)::int as n from public.archive_consents where user_id=$1", [H]) == 0)
        r.check("C7 모임 불변식 유지 — G1 closed·초대 0·H 카드/멤버십 0 · G2 active·초대 1·H 카드 0·A 카드 1 · H 연락처/알레르기 0",
                one(db.q("select status from public.gatherings where id=$1", [g1id])).get("status") == "closed"
                and cnt(db, "select count(*)::int as n from public.gathering_invites where gathering_id=$1", [g1id]) == 0
                and cnt(db, "select count(*)::int as n from public.cards where owner_id=$1", [H]) == 0
                and cnt(db, "select count(*)::int as n from public.gathering_members where user_id=$1", [H]) == 0
                and one(db.q("select status from public.gatherings where id=$1", [g2id])).get("status") == "active"
                and cnt(db, "select count(*)::int as n from public.gathering_invites where gathering_id=$1", [g2id]) == 1
                and cnt(db, "select count(*)::int as n from public.cards where gathering_id=$1", [g2id]) == 1
                and cnt(db, "select count(*)::int as n from public.card_contact where owner_id=$1 or gathering_id=$2", [H, g1id]) == 0)

        # ---- 타인 A: A→H 메모 접근 경로 (get_note · list_archive · get_archive)
        db.as_perm(A, MAIL[A])
        gn = result(db.rpc("tastecard_v3_get_note", {"p_user": H}))
        ga_r = db.rpc("tastecard_v3_get_archive", {"p_subject": H})
        ga = result(ga_r)
        la = result(db.rpc("tastecard_v3_list_archive", {}))
        hit = [x for x in (la.get("items") or []) if x.get("userId") == H]
        r.check("C8 A 가 보존된 A→H 메모를 get_note 로 조회 — 내용 그대로(200)",
                gn.get("note") == "A 가 H 에 쓴 비공개 메모", gn)
        r.check("C9 A 의 Archive 상세 — purged(card·handle·displayName null) + 내 메모(A→H) 보존",
                boollike(ga_r) and ga.get("cardStatus") == "purged" and ga.get("card") is None and ga.get("handle") is None
                and ga.get("displayName") is None and ga.get("note") == "A 가 H 에 쓴 비공개 메모", ga)
        r.check("C10 A 의 Archive 목록에도 purged 항목 + 보존 메모 표시",
                len(hit) == 1 and hit[0].get("cardStatus") == "purged" and hit[0].get("note") == "A 가 H 에 쓴 비공개 메모", hit)
        gs = db.rpc("tastecard_v3_get_shared_profile", {"p_user": H})
        r.check("C11 삭제된 H 의 프로필은 조회 불가(not_found) — 식별 정보 0", err_hint(gs) == "not_found", err_hint(gs))
        rr2 = result(db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": g2id}))
        r.check("C12 A 모임(G2) 명단 — H 제거 · memberCount 1 · A handle 포함",
                rr2.get("memberCount") == 1 and len(rr2.get("items") or []) == 1 and (rr2.get("items") or [{}])[0].get("handle") == "alpha543", rr2)
        db.as_perm(B, MAIL[B])
        bn = result(db.rpc("tastecard_v3_get_note", {"p_user": A}))
        r.check("C13 B→A·A→B 제3자 메모는 당사자 조회 그대로 — B get_note(A) 정상",
                bn.get("note") == "B 가 A 에 쓴 메모(제3자)", bn)

        # ---- 삭제된 H 의 기존 JWT
        set_claims(db, H, H)
        old1 = db.rpc("tastecard_v3_get_my_profile", {})
        old2 = result(db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True}))
        old3 = db.rpc("tastecard_v3_save_note", {"p_user": A, "p_note": "부활 시도"})
        old4 = db.q("select count(*)::int as n from public.profile_cards")
        r.check("C14 삭제된 H 의 기존 JWT — get_my_profile 403 · save_note 403 · 직접 RLS 0행",
                err_hint(old1) in ("session_expired", "auth_required") and err_hint(old3) in ("auth_required", "session_expired")
                and (one(old4).get("n") or 0) == 0, (err_hint(old1), err_hint(old3), old4))
        r.check("C15 삭제된 H 의 기존 JWT 멱등 재시도 — alreadyDeleted true", old2.get("ok") is True and old2.get("alreadyDeleted") is True, old2)

        # ---- 로그아웃 토큰으로는 계정 삭제 불가 (계정 유지)
        db.as_perm(D, MAIL[D])
        logout_uid(db, D)
        set_claims(db, D, D)
        dd = db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
        db.as_owner()
        r.check("C16 로그아웃된 토큰의 delete_my_profile → 403 session_expired · 계정 유지",
                err_hint(dd) == "session_expired" and cnt(db, "select count(*)::int as n from auth.users where id=$1", [D]) == 1, err_hint(dd))

        aud2 = result(db.rpc("tastecard_v3_audit_function_privileges"))
        r.check("C17 마무리 권한 감사 ok", aud2.get("ok") is True, aud2)

        browser.close()

    print("\n" + "=" * 64)
    print("Stage 5.4.3 SQL 검증(PGlite): 통과 %d · 실패 %d" % (len(r.passed), len(r.failed)))
    print("=" * 64)
    return 0 if not r.failed else 1


def boollike(res):
    """RPC 응답이 오류 없이 결과 행을 돌려줬는지(세션 생존 확인을 통과했는지)."""
    return (res or {}).get("ok") is True and len(rows(res)) >= 1


if __name__ == "__main__":
    sys.exit(main())
