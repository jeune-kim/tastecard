#!/usr/bin/env python3
"""TasteCard v3.0 Stage 5.4.2 — P0 계정 삭제 보안 보완 · 모임 날짜·설명 DTO 검증 (PGlite · 실제 PostgreSQL).

흐름: v2.4 베이스라인 + v3/schema_v3.sql → Stage 4B.3 초안 → Stage 5.4.2 마이그레이션 2개
     (= 실환경 tastecard-seoul-v3 와 같은 층) → 멱등 재적용 확인 → 동작 검증.

확인하는 것
  A. 스키마·시그니처: gatherings.date/date_tbd/description · CHECK 2개 · 정규화 트리거 ·
     tastecard_create_gathering 7인자 단일 시그니처(4인자 오버로드 0) · 권한(anon/public 차단) ·
     archive_entries.subject_id 의 auth.users FK 제거 · Stage 5.4.2 감사 ok
  B. 모임 날짜·설명 DTO: 4인자 호환 · 날짜 지정/미정 · 정규화 · 설명 정제(HTML 제거·300자) ·
     list_gatherings 키(date·dateTbd·description·myCardColor) · 호스트만 수정 · 종료·만료 거부 ·
     날짜와 expires_at 분리(날짜 경과만으로 종료 안 됨) · CHECK 위반 직접 INSERT 거부
  C. 계정 삭제(P0): 호스트 모임 종료·초대 토큰 무효화·참석자 민감정보 삭제·호스트 승계 없음 ·
     참석 모임 전부 탈퇴(모임 카드·연락처·알레르기·멤버십) · v3 데이터 정리 · Archive purged 보존 ·
     동의 이력·감사 보존 · Auth 세션/Refresh Token/계정 행 삭제 · 멱등 재시도 ·
     기존 JWT 차단 행렬(명함 재생성·모임 생성/수정·재입장·팔로우·차단·메모·RPC 전부 거부, RLS 0행) ·
     익명 계정 삭제 거부

실행:
    python3 -m http.server 8811 --bind 127.0.0.1   (tastecard-web 루트)
    python3 tests/sql/run_v3_stage542_tests.py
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
D = "44444444-4444-4444-8444-444444444444"   # 제3자
E = "55555555-5555-4555-8555-555555555555"   # 게스트만 있는 계정 — 삭제 대상
F = "66666666-6666-4666-8666-666666666666"   # E 의 호스트
G = "77777777-7777-4777-8777-777777777777"   # 익명 게스트
Z = "88888888-8888-4888-8888-888888888888"   # auth.users 에 없는 uid(가짜 JWT)
MAIL = {H: "h542@example.com", A: "a542@example.com", B: "b542@example.com", D: "d542@example.com",
        E: "e542@example.com", F: "f542@example.com"}
HANDLE = {H: "host542", A: "alpha542", B: "bravo542", D: "delta542", E: "echo542", F: "foxtrot542"}


def rows(res):
    return (res or {}).get("rows") or []


def one(res):
    r = rows(res)
    return r[0] if r else {}


def ok(res):
    return (res or {}).get("ok") is True


def make_profile(db, uid, handle, name):
    db.as_perm(uid, MAIL[uid])
    return db.rpc("tastecard_v3_save_profile_card", {
        "p_card": card_payload(nameKo=name, nameEn=handle),
        "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": handle,
    })


def act_as(db, uid):
    """auth.users 행을 건드리지 않고 JWT claims 만 바꿉니다(삭제된 계정의 기존 JWT 재현)."""
    db.exec("reset role")
    db.exec("select set_config('request.jwt.claims', '%s', false);" % json.dumps({"sub": uid, "role": "authenticated"}))
    return db.exec("set role authenticated;")


def clear_rate(db):
    db.as_owner()
    db.exec("delete from public.tastecard_events")


def create_gathering(db, uid, title, **kw):
    args = {"p_title": title, "p_default_region": "", "p_max_members": 30, "p_adult_confirmed": True}
    args.update(kw)
    res = db.rpc("tastecard_create_gathering", args)
    return result(res), res


def join(db, uid, slug, token):
    db.as_perm(uid, MAIL.get(uid))
    att = result(db.rpc("tastecard_begin_join_attempt", {"p_slug": slug}))
    return db.rpc("tastecard_join_gathering", {
        "p_slug": slug, "p_invite_token": token, "p_consent": True, "p_contact_consent": True,
        "p_allergy_consent": True, "p_attempt_id": att.get("attempt_id"), "p_allergy_collect": True,
        "p_adult_confirmed": True,
    })


def save_card(db, uid, gid, name, contact="", allergy=None):
    p = {"name_ko": name, "name_en": name, "likes": ["한식"], "avoids": ["고수"], "notes": ["조용한 자리"],
         "into": ["골프"], "regions": ["서울"], "drink_preferences": ["와인"], "no_alcohol": False, "role": "",
         "contact": contact, "allergies": allergy or [], "allergy_none": (allergy is None), "theme": "ivory"}
    return db.rpc("tastecard_save_card", {
        "p_gathering": gid, "p_payload": p, "p_consent": True,
        "p_contact_consent": bool(contact), "p_allergy_consent": bool(allergy), "p_allergy_collect": bool(allergy),
    })


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        db = Db(page)

        # ============================================================
        r.section("A. 부트 · Stage 4B.3 초안 + Stage 5.4.2 마이그레이션 적용 · 스키마")
        boot = db.boot()
        r.check("A1 v2.4 + v3 스키마 부트", boot.get("ok") is True, json.dumps(boot, ensure_ascii=False)[:300])
        for path in ("/migrations/v3.0/stage4b3_theme_color_draft.sql",
                     "/migrations/v3.0/stage542_account_deletion_security.sql",
                     "/migrations/v3.0/stage542_gathering_datetime_dto.sql",
                     "/migrations/v3.0/stage543_final_security.sql"):
            sql = page.evaluate("async (p) => await (await fetch(p)).text()", path)
            res = page.evaluate("(s) => window.TC.exec(s)", sql)
            r.check("A2 적용 %s" % os.path.basename(path), ok(res), json.dumps((res or {}).get("error"), ensure_ascii=False)[:300])
        # 멱등 재적용
        sql2 = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage542_account_deletion_security.sql")
        sql3 = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage542_gathering_datetime_dto.sql")
        r.check("A3 마이그레이션 재적용(멱등) — 계정 삭제", ok(page.evaluate("(s) => window.TC.exec(s)", sql2)))
        r.check("A4 마이그레이션 재적용(멱등) — DTO", ok(page.evaluate("(s) => window.TC.exec(s)", sql3)))
        # Stage 5.4.3 — 542 재적용이 덮어쓴 관문을 다시 최종(543)으로 (실환경 순서 542 → 543 재적용 멱등 확인)
        sql4 = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage543_final_security.sql")
        r.check("A4b 마이그레이션 재적용(멱등) — Stage 5.4.3 최종 보안", ok(page.evaluate("(s) => window.TC.exec(s)", sql4)))

        cols = {x["column_name"]: x for x in rows(db.q(
            "select column_name, data_type, is_nullable, coalesce(column_default,'') as d from information_schema.columns "
            "where table_schema='public' and table_name='gatherings'"))}
        r.check("A5 gatherings.date (date, nullable)", cols.get("date", {}).get("data_type") == "date" and cols.get("date", {}).get("is_nullable") == "YES", cols.get("date"))
        r.check("A6 gatherings.date_tbd boolean not null default false",
                cols.get("date_tbd", {}).get("data_type") == "boolean" and cols.get("date_tbd", {}).get("is_nullable") == "NO"
                and "false" in cols.get("date_tbd", {}).get("d", ""), cols.get("date_tbd"))
        r.check("A7 gatherings.description text not null default ''",
                cols.get("description", {}).get("data_type") == "text" and cols.get("description", {}).get("is_nullable") == "NO", cols.get("description"))

        cons = {x["conname"]: x["def"] for x in rows(db.q(
            "select conname, pg_get_constraintdef(oid) as def from pg_constraint where conrelid='public.gatherings'::regclass"))}
        dcon = cons.get("gatherings_date_tbd_consistency", "")
        r.check("A8 CHECK date_tbd 일관성 ((date_tbd AND date IS NULL) OR (NOT date_tbd))",
                ("date_tbd" in dcon and "date IS NULL" in dcon and "NOT date_tbd" in dcon), dcon)
        dlen = cons.get("gatherings_description_len", "")
        r.check("A9 CHECK 설명 길이 ≤ 300", ("char_length(description)" in dlen and "300" in dlen), dlen)
        trg = rows(db.q("select tgname from pg_trigger where tgrelid='public.gatherings'::regclass and not tgisinternal and tgname='tastecard_v3_gatherings_normalize_trg'"))
        r.check("A10 date/date_tbd 정규화 BEFORE 트리거 존재", len(trg) == 1, trg)

        sigs_pg = rows(db.q("select pg_get_function_identity_arguments(p.oid) as args from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname='tastecard_create_gathering'"))
        r.check("A11 tastecard_create_gathering 시그니처 1개(오버로드 0) — 7인자(뒤 3개 기본값)",
                len(sigs_pg) == 1 and "p_date" in sigs_pg[0]["args"] and "p_description" in sigs_pg[0]["args"], sigs_pg)
        r.check("A12 구 4인자 시그니처는 남아 있지 않다",
                rows(db.q("select 1 from pg_proc where proname='tastecard_create_gathering' and pg_get_function_identity_arguments(oid)='p_title text, p_default_region text, p_max_members integer, p_adult_confirmed boolean'")) == [])
        priv = one(db.q("""select has_function_privilege('authenticated', 'public.tastecard_create_gathering(text,text,int,boolean,date,boolean,text)', 'execute') as auth_ok,
                                  has_function_privilege('anon', 'public.tastecard_create_gathering(text,text,int,boolean,date,boolean,text)', 'execute') as anon_ok,
                                  has_function_privilege('authenticated', 'public.tastecard_v3_update_gathering_details(uuid,date,boolean,text)', 'execute') as upd_auth,
                                  has_function_privilege('anon', 'public.tastecard_v3_update_gathering_details(uuid,date,boolean,text)', 'execute') as upd_anon,
                                  has_function_privilege('authenticated', 'public.tastecard_v3_clean_description(text,int)', 'execute') as clean_auth,
                                  has_function_privilege('authenticated', 'public.tastecard_require_uid()', 'execute') as ru_auth,
                                  has_function_privilege('authenticated', 'public.tastecard_is_host(uuid)', 'execute') as host_auth,
                                  has_function_privilege('anon', 'public.tastecard_is_host(uuid)', 'execute') as host_anon"""))
        r.check("A13 권한 — create_gathering/update_details authenticated 만",
                priv.get("auth_ok") is True and priv.get("anon_ok") is False and priv.get("upd_auth") is True and priv.get("upd_anon") is False, priv)
        r.check("A14 권한 — clean_description·require_uid 내부 차단 · is_host authenticated 만",
                priv.get("clean_auth") is False and priv.get("ru_auth") is False and priv.get("host_auth") is True and priv.get("host_anon") is False, priv)
        aud = result(db.rpc("tastecard_v3_audit_function_privileges"))
        r.check("A15 v3 권한 감사 ok · 내부 헬퍼 누수 0 · 공개 RPC 누락 0",
                aud.get("ok") is True and aud.get("internal_helpers_executable") == [] and aud.get("public_rpc_missing_grant") == [], aud)
        fk = rows(db.q("""select conname from pg_constraint where conrelid='public.archive_entries'::regclass and contype='f'
                           and pg_get_constraintdef(oid) like '%auth.users%'"""))
        r.check("A16 archive_entries — subject_id 의 auth.users FK 제거(owner_id FK 만 유지)",
                len(fk) == 1 and fk[0]["conname"].endswith("owner_id_fkey"), fk)

        # ============================================================
        r.section("B. 모임 날짜·설명 DTO 동작")
        db.as_owner()
        for uid, h, n in ((H, HANDLE[H], "가상호스트"), (A, HANDLE[A], "가상알파"), (B, HANDLE[B], "가상브라보"),
                          (D, HANDLE[D], "가상델타"), (E, HANDLE[E], "가상에코"), (F, HANDLE[F], "가상폭스")):
            db.exec("insert into auth.users (id, email, is_anonymous) values ('%s','%s',false) on conflict (id) do nothing" % (uid, MAIL[uid]))
            db.exec("""insert into public.profile_cards (user_id, handle, name_ko, name_en, version, adult_confirmed)
                        values ('%s','%s','%s','%s',1,true)
                        on conflict (user_id) do update set handle=excluded.handle, name_ko=excluded.name_ko""" % (uid, h, n, h))
        db.as_perm(H, MAIL[H])
        # B1 기존 4인자 호출 호환(날짜·설명 생략) → 날짜 미정
        g_legacy, res_legacy = create_gathering(db, H, "레거시 4인자 모임")
        r.check("B1 4인자 호출 호환 — 생성 성공 · 날짜 미정(date null·date_tbd true) · 설명 ''",
                bool(g_legacy.get("id")) and g_legacy.get("date") is None and g_legacy.get("date_tbd") is True and g_legacy.get("description") == "", g_legacy)
        # B2 날짜 지정 + 설명
        g_dated, res_dated = create_gathering(db, H, "날짜 지정 모임", p_date="2027-02-06", p_date_tbd=False,
                                              p_description="가상 설명 <script>alert(1)</script> 첫 줄\n둘째 줄")
        r.check("B2 날짜 지정 생성 — date 저장 · date_tbd false · 설명은 HTML 태그 제거·줄바꿈 유지",
                g_dated.get("date") == "2027-02-06" and g_dated.get("date_tbd") is False
                and g_dated.get("description") == "가상 설명 alert(1) 첫 줄\n둘째 줄", g_dated)
        # B3 date_tbd=true 우선(날짜 무시)
        g_tbd, _ = create_gathering(db, H, "미정 모임", p_date="2027-03-01", p_date_tbd=True, p_description="")
        r.check("B3 p_date_tbd=true → 날짜 미정(date null)", g_tbd.get("date") is None and g_tbd.get("date_tbd") is True, g_tbd)
        # B4 같은 날 A 호스트 모임(테스트용)
        clear_rate(db)
        db.as_perm(A, MAIL[A])
        g_a, _ = create_gathering(db, A, "알파 모임", p_date="2027-04-01", p_description="A 모임")
        r.check("B4 다른 호스트 모임 생성(date)", g_a.get("date") == "2027-04-01" and g_a.get("date_tbd") is False, g_a)

        db.as_perm(H, MAIL[H])
        lst = result(db.rpc("tastecard_v3_list_gatherings", {"p_limit": 50}))
        items = {x["slug"]: x for x in (lst.get("items") or [])}
        it_leg = items.get(g_legacy.get("slug"), {})
        it_dat = items.get(g_dated.get("slug"), {})
        r.check("B5 list_gatherings — date·dateTbd·description·myCardColor 키",
                it_leg.get("date") is None and it_leg.get("dateTbd") is True and it_dat.get("date") == "2027-02-06"
                and it_dat.get("dateTbd") is False and it_dat.get("description", "").startswith("가상 설명")
                and "myCardColor" in it_dat, (it_leg, it_dat))
        # B6 설명 300자 경계·초과
        res300 = db.rpc("tastecard_create_gathering", {"p_title": "300자 모임", "p_adult_confirmed": True, "p_description": "가" * 300})
        res301 = db.rpc("tastecard_create_gathering", {"p_title": "301자 모임", "p_adult_confirmed": True, "p_description": "가" * 301})
        r.check("B6 설명 300자 허용 · 301자 거부(too_long)", result(res300).get("description") == "가" * 300 and err_hint(res301) == "too_long", err_hint(res301))
        # B7 update — 호스트 수정 (날짜·설명)
        upd = result(db.rpc("tastecard_v3_update_gathering_details", {
            "p_gathering": g_legacy.get("id"), "p_date": "2027-05-20", "p_date_tbd": False, "p_description": "수정된 설명"}))
        r.check("B7 호스트 날짜·설명 수정", upd.get("ok") is True and upd.get("date") == "2027-05-20" and upd.get("dateTbd") is False
                and upd.get("description") == "수정된 설명", upd)
        # B8 수정 — 날짜 미정으로 되돌리기
        upd2 = result(db.rpc("tastecard_v3_update_gathering_details", {
            "p_gathering": g_legacy.get("id"), "p_date": None, "p_date_tbd": True, "p_description": ""}))
        r.check("B8 update p_date_tbd=true → 미정 · 설명 ''", upd2.get("date") is None and upd2.get("dateTbd") is True and upd2.get("description") == "", upd2)
        # B9 부분 수정 — 날짜 인자 생략(둘 다 null) → 기존 날짜 유지, 설명만 변경
        upd3 = result(db.rpc("tastecard_v3_update_gathering_details", {"p_gathering": g_dated.get("id"), "p_description": "설명만 변경"}))
        r.check("B9 설명만 수정(날짜 인자 생략) → 기존 날짜 유지", upd3.get("date") == "2027-02-06" and upd3.get("dateTbd") is False
                and upd3.get("description") == "설명만 변경", upd3)
        # B10 비호스트(멤버) 수정 거부
        att = result(db.rpc("tastecard_begin_join_attempt", {"p_slug": g_dated.get("slug")}))
        tok = result(db.rpc("tastecard_get_invite_token", {"p_gathering": g_dated.get("id")})).get("invite_token")
        jr = join(db, A, g_dated.get("slug"), tok)
        r.check("B10a A 가 H 모임에 참석", result(jr).get("id") == g_dated.get("id"), err_hint(jr))
        db.as_perm(A, MAIL[A])
        bad = db.rpc("tastecard_v3_update_gathering_details", {"p_gathering": g_dated.get("id"), "p_description": "남이 수정"})
        r.check("B10 비호스트 수정 → not_host(42501)", err_hint(bad) == "not_host" and err_code(bad) == "42501", (err_code(bad), err_hint(bad)))
        # B11 종료된 모임 수정 거부
        db.as_perm(H, MAIL[H])
        r.check("B11a H 가 모임 종료", result(db.rpc("tastecard_close_gathering", {"p_gathering": g_legacy.get("id")})).get("status") == "closed")
        closed_upd = db.rpc("tastecard_v3_update_gathering_details", {"p_gathering": g_legacy.get("id"), "p_description": "종료 후"})
        r.check("B11 종료된 모임 수정 → gathering_closed", err_hint(closed_upd) == "gathering_closed", err_hint(closed_upd))
        # B12 날짜와 expires_at 분리 — 과거 날짜로 만들어도 모임은 active 이고 카드 저장 가능
        clear_rate(db)
        db.as_perm(H, MAIL[H])
        g_past, _ = create_gathering(db, H, "날짜 지난 모임", p_date="2020-01-01")
        sc = save_card(db, H, g_past.get("id"), "가상호스트", contact="h@example.com")
        row_g = one(db.q("select status, (expires_at > now()) as future from public.gatherings where id=$1", [g_past.get("id")]))
        r.check("B12 날짜 경과만으로 종료되지 않음 — status active · expires_at 미래 · 카드 저장 200",
                row_g.get("status") == "active" and row_g.get("future") is True and ok(sc), (row_g, err_hint(sc) if not ok(sc) else "ok"))
        # B13 CHECK 위반 직접 INSERT 거부(트리거를 잠시 끄고 제약만 검사)
        db.as_owner()
        r.check("B13a session_replication_role=replica 로 트리거 우회 설정", ok(db.exec("set session_replication_role = replica;")))
        bad_ins = db.exec("insert into public.gatherings (slug, title, owner_id, date, date_tbd) values ('bad-date-1','제약위반','%s'::uuid, date '2027-01-01', true)" % H)
        r.check("B13 CHECK 위반(date 있음 + date_tbd true) 직접 INSERT → 23514 거부",
                bad_ins.get("ok") is False and str((bad_ins.get("error") or {}).get("code")) == "23514", bad_ins.get("error"))
        bad_len = db.exec("insert into public.gatherings (slug, title, owner_id, description) values ('bad-len-1','길이위반','%s'::uuid, repeat('가',301))" % H)
        r.check("B14 CHECK 설명 301자 직접 INSERT → 23514 거부",
                bad_len.get("ok") is False and str((bad_len.get("error") or {}).get("code")) == "23514", bad_len.get("error"))
        db.exec("reset session_replication_role")
        # B15 정규화 트리거 — date 없이 insert 하면 date_tbd=true 자동
        db.as_owner()
        trig_ins = db.exec("insert into public.gatherings (slug, title, owner_id) values ('legacy-row-1','직접삽입 오래된 앱','%s'::uuid) returning date_tbd" % H)
        row_t = one(db.q("select date_tbd from public.gatherings where slug='legacy-row-1'"))
        r.check("B15 날짜 없이 직접 INSERT → date_tbd 자동 true(정규화 트리거 · 구 앱 호환)", row_t.get("date_tbd") is True, row_t)
        db.exec("delete from public.gatherings where slug in ('legacy-row-1')")
        # B16 PostgREST 는 STABLE RPC 를 읽기 전용 트랜잭션에서 실행 — FOR SHARE 가 읽기 전용에서 오류가 나면 안 됨
        db.as_perm(H, MAIL[H])
        db.exec("set default_transaction_read_only = on;")
        ro_l = db.rpc("tastecard_v3_list_gatherings", {"p_limit": 50})
        ro_p = db.rpc("tastecard_v3_get_my_profile", {})
        ro_r = db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": g_dated.get("id")})
        db.as_owner()
        db.exec("set default_transaction_read_only = off;")
        r.check("B16 읽기 전용 트랜잭션에서 STABLE 조회 RPC(list_gatherings·get_my_profile·get_gathering_roster) 정상",
                (ro_l.get("ok") is True and len(rows(ro_l)) == 1) and (ro_p.get("ok") is True and len(rows(ro_p)) == 1)
                and (ro_r.get("ok") is True and len(rows(ro_r)) == 1),
                (err_code(ro_l), err_msg(ro_l)[:120], err_code(ro_p), err_msg(ro_p)[:120], err_code(ro_r), err_msg(ro_r)[:120]))

        # ============================================================
        r.section("C. P0 계정 삭제 보안 보완 — 호스트 H 삭제")
        db.as_owner()
        db.exec("delete from public.tastecard_events")
        # --- 준비: H 가 G1·G2 호스트, A 가 G3 호스트(H 게스트) · G4(A 호스트, H·B 참석)
        db.as_perm(H, MAIL[H])
        g1, _ = create_gathering(db, H, "H 호스트 모임 1", p_date="2027-06-01", p_description="G1")
        g2, _ = create_gathering(db, H, "H 호스트 모임 2(미정)", p_date_tbd=True)
        g1_id, g2_id = g1["id"], g2["id"]
        tok1 = result(db.rpc("tastecard_get_invite_token", {"p_gathering": g1_id})).get("invite_token")
        tok2 = result(db.rpc("tastecard_get_invite_token", {"p_gathering": g2_id})).get("invite_token")
        clear_rate(db)
        db.as_perm(A, MAIL[A])
        g3, _ = create_gathering(db, A, "A 호스트 모임 3", p_date="2027-07-01")
        g3_id = g3["id"]
        tok3 = result(db.rpc("tastecard_get_invite_token", {"p_gathering": g3_id})).get("invite_token")
        db.as_perm(A, MAIL[A])
        g4, _ = create_gathering(db, A, "A 호스트 모임 4", p_date_tbd=True)
        g4_id = g4["id"]
        tok4 = result(db.rpc("tastecard_get_invite_token", {"p_gathering": g4_id})).get("invite_token")
        # 참석: G1 ← A, B, D / G2 ← B / G3 ← H / G4 ← H, B
        for uid, slug, tok in ((A, g1["slug"], tok1), (B, g1["slug"], tok1), (D, g1["slug"], tok1),
                               (B, g2["slug"], tok2), (H, g3["slug"], tok3), (H, g4["slug"], tok4), (B, g4["slug"], tok4)):
            jr = join(db, uid, slug, tok)
            if not result(jr).get("id"):
                r.check("C0 join 실패 %s %s %s" % (uid[:4], slug, err_hint(jr)), False, err_hint(jr))
        # 카드·민감정보
        for uid, gid, nm in ((H, g1_id, "가상호스트"), (A, g1_id, "가상알파"), (B, g1_id, "가상브라보"), (D, g1_id, "가상델타"),
                             (H, g2_id, "가상호스트"), (B, g2_id, "가상브라보"),
                             (A, g3_id, "가상알파"), (H, g3_id, "가상호스트"),
                             (A, g4_id, "가상알파"), (H, g4_id, "가상호스트"), (B, g4_id, "가상브라보")):
            db.as_perm(uid, MAIL[uid])
            sc = save_card(db, uid, gid, nm, contact="%s@example.com" % uid[:4], allergy=["갑각류"] if uid in (H, A, B) else None)
            if not ok(sc):
                r.check("C0 card 실패 %s %s %s" % (uid[:4], gid[:4], err_hint(sc)), False, err_hint(sc))
        # v3 관계 데이터: H↔A 팔로우(양방향), H↔B 팔로우, A→B 요청, H가 B 차단, 메모/그룹/Archive/동의
        db.as_owner()
        db.exec("""insert into public.follows (follower_id, followee_id) values
                   ('{h}','{a}'), ('{a}','{h}'), ('{h}','{b}'), ('{b}','{h}'), ('{a}','{b}')
                   on conflict do nothing""".format(h=H, a=A, b=B))
        db.exec("""insert into public.follow_permissions (follower_id, followee_id, contact_shared, allergy_shared)
                   values ('{a}','{h}',true,true) on conflict do nothing""".format(a=A, h=H))
        db.exec("""insert into public.follow_requests (requester_id, target_id, status) values ('{d}','{h}','pending')""".format(d=D, h=H))
        db.exec("""insert into public.blocks (blocker_id, blocked_id) values ('{h}','{b}') on conflict do nothing""".format(h=H, b=B))
        db.exec("""insert into public.personal_notes (owner_id, followee_id, note) values
                   ('{h}','{a}','H 가 A 에 쓴 메모'), ('{a}','{h}','A 가 H 에 쓴 메모'), ('{a}','{b}','A 가 B 에 쓴 메모(제3자)'),
                   ('{d}','{a}','D 가 A 에 쓴 메모(무관)')
                   on conflict (owner_id, followee_id) do update set note = excluded.note""".format(h=H, a=A, b=B, d=D))
        db.exec("""insert into public.contact_groups (id, owner_id, name) values
                   ('aaaaaaaa-0000-4000-8000-000000000001','{h}','H 그룹'), ('aaaaaaaa-0000-4000-8000-000000000002','{a}','A 그룹')""".format(h=H, a=A))
        db.exec("""insert into public.contact_group_members (group_id, followee_id, owner_id) values
                   ('aaaaaaaa-0000-4000-8000-000000000001','{a}','{h}'), ('aaaaaaaa-0000-4000-8000-000000000002','{h}','{a}'), ('aaaaaaaa-0000-4000-8000-000000000002','{b}','{a}')""".format(h=H, a=A, b=B))
        db.exec("""insert into public.archive_consents (user_id, allow_archive, policy_version, consented_at) values ('{h}', true, '2026-12-v3.0', now())
                   on conflict (user_id) do update set allow_archive=true""".format(h=H))
        db.exec("""insert into public.archive_entries (owner_id, subject_id, reason, card, handle, name_ko, name_en, card_updated_at, card_status, consent_version)
                   values ('{a}','{h}','unfollowed','{{"nameKo":"가상호스트","theme":"ivory","cardColor":"Ivory"}}'::jsonb,'host542','가상호스트','host542',now(),'preserved','2026-12-v3.0'),
                          ('{h}','{b}','unfollowed','{{"nameKo":"가상브라보","theme":"ivory","cardColor":"Sand"}}'::jsonb,'bravo542','가상브라보','bravo542',now(),'preserved','2026-12-v3.0'),
                          ('{d}','{a}','unfollowed','{{"nameKo":"가상알파","theme":"ivory","cardColor":"Sage"}}'::jsonb,'alpha542','가상알파','alpha542',now(),'preserved','2026-12-v3.0')""".format(h=H, a=A, b=B, d=D))
        db.exec("""insert into public.account_recovery_codes (user_id, code_hash, salt) values ('{h}','x','y') on conflict (user_id) do nothing""".format(h=H))
        db.exec("""insert into public.recovery_tickets (user_id, ticket_hash, salt, expires_at) values ('{h}','t','s', now() + interval '10 minutes')""".format(h=H))
        db.exec("""insert into public.gathering_bans (gathering_id, user_id, banned_by) values ('{g1}','{d}','{h}') on conflict do nothing""".format(g1=g1_id, d=D, h=H))
        db.exec("""insert into public.tastecard_consent_events (gathering_id, user_id, action, field, from_value, to_value, policy_version)
                   values ('{g1}','{h}','join','shared',null,true,'2026-12-v2.4')""".format(g1=g1_id, h=H))
        # Auth 세션·refresh token (실제 Supabase auth 스키마 모양)
        db.exec("""insert into auth.sessions (id, user_id) values ('bbbbbbbb-0000-4000-8000-000000000001','{h}'), ('bbbbbbbb-0000-4000-8000-000000000002','{a}')""".format(h=H, a=A))
        db.exec("""insert into auth.refresh_tokens (token, user_id, session_id) values
                   ('rt_h_1','{h}','bbbbbbbb-0000-4000-8000-000000000001'), ('rt_a_1','{a}','bbbbbbbb-0000-4000-8000-000000000002')""".format(h=H, a=A))
        # 스냅샷: 삭제 전 상태
        def cnt(sql, params=None):
            return (one(db.q(sql, params)) or {}).get("n")
        pre = {
            "members_h": cnt("select count(*)::int as n from public.gathering_members where user_id=$1", [H]),
            "cards_h": cnt("select count(*)::int as n from public.cards where owner_id=$1", [H]),
            "host_h": cnt("select count(*)::int as n from public.gatherings where owner_id=$1", [H]),
        }
        r.check("C1 준비 — H 멤버십 %d개 · 모임 카드 %d장 · 호스트 모임 %d개(앞선 B 구간 포함)" % (pre["members_h"], pre["cards_h"], pre["host_h"]), pre["members_h"] >= 4 and pre["cards_h"] >= 4 and pre["host_h"] >= 2, pre)

        # --- 삭제 실행 (H 의 기존 JWT)
        db.as_perm(H, MAIL[H])
        delres = result(db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True}))
        r.check("C2 삭제 응답 — ok·deleted·authAccountDeleted · H 호스트 모임 전부 종료 · 멤버십/카드 전부 정리 · 세션 폐기",
                delres.get("ok") is True and delres.get("deleted") is True and delres.get("authAccountDeleted") is True
                and delres.get("gatheringsClosed") == pre["host_h"] and delres.get("gatheringsLeft") == pre["members_h"]
                and delres.get("cardsDeleted") == pre["cards_h"] and (delres.get("sessionsRevoked") or 0) >= 1, delres)

        db.as_owner()
        # Auth
        r.check("C3 auth.users H 행 삭제", cnt("select count(*)::int as n from auth.users where id=$1", [H]) == 0)
        r.check("C4 auth.sessions H 세션 폐기 · 다른 사용자(A) 세션 유지",
                cnt("select count(*)::int as n from auth.sessions where user_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from auth.sessions where id='bbbbbbbb-0000-4000-8000-000000000002'::uuid and user_id=$1", [A]) == 1
                and cnt("select count(*)::int as n from auth.sessions where user_id=$1", [A]) >= 1)
        r.check("C5 auth.refresh_tokens H 토큰 폐기 · A 토큰 유지",
                cnt("select count(*)::int as n from auth.refresh_tokens where user_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from auth.refresh_tokens where user_id=$1", [A]) == 1)
        # 호스트 모임 종료·초대 무효화·민감정보·다른 참석자 보존
        st = rows(db.q("select id, status from public.gatherings where id in ($1,$2,$3,$4) order by id", [g1_id, g2_id, g3_id, g4_id]))
        by = {x["id"]: x["status"] for x in st}
        r.check("C6 H 호스트 모임 G1·G2 closed · A 호스트 모임 G3·G4 active 유지",
                by[g1_id] == "closed" and by[g2_id] == "closed" and by[g3_id] == "active" and by[g4_id] == "active", by)
        r.check("C7 종료 모임 초대 토큰 무효화 — G1·G2 gathering_invites 행 0 · G3·G4 토큰 유지",
                cnt("select count(*)::int as n from public.gathering_invites where gathering_id in ($1,$2)", [g1_id, g2_id]) == 0
                and cnt("select count(*)::int as n from public.gathering_invites where gathering_id in ($1,$2)", [g3_id, g4_id]) == 2)
        r.check("C8 종료 모임(G1·G2) 다른 참석자 sensitive 삭제 — card_contact·card_allergy 0행",
                cnt("select count(*)::int as n from public.card_contact where gathering_id=$1", [g1_id]) == 0
                and cnt("select count(*)::int as n from public.card_allergy where gathering_id=$1", [g1_id]) == 0
                and cnt("select count(*)::int as n from public.card_contact where gathering_id=$1", [g2_id]) == 0)
        r.check("C9 종료 모임 참석자 민감 동의 해제(contact·allergy collect/share false) · 기본 공유·멤버십·카드는 유지",
                cnt("select count(*)::int as n from public.gathering_members where gathering_id=$1 and (consent_contact or allergy_collect_consent or allergy_share_consent)", [g1_id]) == 0
                and cnt("select count(*)::int as n from public.gathering_members where gathering_id=$1", [g1_id]) == 3
                and cnt("select count(*)::int as n from public.cards where gathering_id=$1", [g1_id]) == 3)
        r.check("C10 호스트 승계 없음 — G1·G2 멤버 중 role='host' 0명 · owner_id 는 삭제 전 호스트 그대로(자동 승계 없음)",
                cnt("select count(*)::int as n from public.gathering_members where gathering_id in ($1,$2) and role='host'", [g1_id, g2_id]) == 0
                and cnt("select count(*)::int as n from public.gatherings where id=$1 and owner_id=$2", [g1_id, H]) == 1)
        # 탈퇴(게스트) — G3·G4
        r.check("C11 참석 모임(G3·G4)에서 H 탈퇴 — 멤버십 0 · H 카드 0 · 다른 참석자/카드 유지",
                cnt("select count(*)::int as n from public.gathering_members where user_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.cards where owner_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.cards where gathering_id=$1", [g3_id]) == 1
                and cnt("select count(*)::int as n from public.gathering_members where gathering_id=$1", [g4_id]) == 2)
        r.check("C12 H 의 모임 카드·연락처·알레르기 행 전부 정리(owner_id=H)",
                cnt("select count(*)::int as n from public.card_contact where owner_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.card_allergy where owner_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.cards where owner_id=$1", [H]) == 0)
        r.check("C13 H 관련 강제퇴장 기록 정리(user_id=H or banned_by=H)", cnt("select count(*)::int as n from public.gathering_bans where user_id=$1 or banned_by=$1", [H]) == 0)
        # v3 데이터
        r.check("C14 H 프로필·민감정보 삭제 · A 프로필은 유지",
                cnt("select count(*)::int as n from public.profile_cards where user_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.profile_sensitive where user_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.profile_cards where user_id=$1", [A]) == 1)
        r.check("C15 H 양방향 팔로우·팔로우 요청·차단 삭제 · 무관한 A→B 팔로우는 유지",
                cnt("select count(*)::int as n from public.follows where follower_id=$1 or followee_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.follows where follower_id=$1 and followee_id=$2", [A, B]) == 1
                and cnt("select count(*)::int as n from public.follow_requests where requester_id=$1 or target_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.blocks where blocker_id=$1 or blocked_id=$1", [H]) == 0)
        r.check("C16 개인 메모 — H가 쓴 메모 삭제 · A→H(타인이 삭제자에게 쓴 비공개 메모) 보존 · 제3자 메모(A→B)·D→A 보존(Stage 5.4.3 PO 승인)",
                cnt("select count(*)::int as n from public.personal_notes where owner_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [A, H]) == 1
                and cnt("select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [A, B]) == 1
                and cnt("select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [D, A]) == 1,
                {"h_owned": cnt("select count(*)::int as n from public.personal_notes where owner_id=$1", [H]),
                 "a_to_h": cnt("select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [A, H]),
                 "a_to_b": cnt("select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [A, B]),
                 "d_to_a": cnt("select count(*)::int as n from public.personal_notes where owner_id=$1 and followee_id=$2", [D, A]),
                 "all": one(db.q("select count(*)::int as n from public.personal_notes"))})
        r.check("C17 그룹 — H 그룹 삭제 · H 의 A 그룹 소속/ H 그룹 소속 정리 · A 의 B 소속 유지",
                cnt("select count(*)::int as n from public.contact_groups where owner_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.contact_group_members where owner_id=$1 or followee_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.contact_group_members where group_id='aaaaaaaa-0000-4000-8000-000000000002' and followee_id=$1", [B]) == 1)
        ar = one(db.q("select card_status, card, handle, name_ko, name_en, card_updated_at from public.archive_entries where owner_id=$1 and subject_id=$2", [A, H]))
        r.check("C18 Archive — A 가 보관하던 H 스냅샷은 purged(카드·색·이름·핸들 null) 로 보존",
                ar.get("card_status") == "purged" and ar.get("card") is None and ar.get("handle") is None
                and ar.get("name_ko") is None and ar.get("name_en") is None and ar.get("card_updated_at") is None, ar)
        r.check("C19 Archive — H 가 보관하던 사본(owner=H) 삭제 · 무관한 D→A 스냅샷 유지 · H 보관 동의 행 삭제",
                cnt("select count(*)::int as n from public.archive_entries where owner_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.archive_entries where owner_id=$1 and subject_id=$2", [D, A]) == 1
                and cnt("select count(*)::int as n from public.archive_consents where user_id=$1", [H]) == 0)
        r.check("C20 복구 코드·티켓 삭제",
                cnt("select count(*)::int as n from public.account_recovery_codes where user_id=$1", [H]) == 0
                and cnt("select count(*)::int as n from public.recovery_tickets where user_id=$1", [H]) == 0)
        r.check("C21 보존 정책 — 동의 이력(tastecard_consent_events) 유지 · 감사(account_data_deleted) 기록",
                cnt("select count(*)::int as n from public.tastecard_consent_events where user_id=$1", [H]) >= 1
                and cnt("select count(*)::int as n from public.network_events where kind='audit' and action='account_data_deleted' and actor=$1", [H]) == 1)

        # --- 멱등 재시도 (이미 삭제된 계정의 기존 JWT)
        act_as(db, H)
        again = result(db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True}))
        r.check("C22 멱등 재시도 — alreadyDeleted true 로 성공, 상태 변화 없음",
                again.get("ok") is True and again.get("deleted") is True and again.get("alreadyDeleted") is True, again)

        # --- 기존 JWT 차단 행렬 (auth.users 행이 없는 H claims)
        def denied(name, args, expect_hints):
            res = db.rpc(name, args)
            rows_ = rows(res)
            errored = (res or {}).get("ok") is False
            hint = err_hint(res)
            return (errored and (not expect_hints or hint in expect_hints), (res.get("error") or {}).get("hint"), (res.get("error") or {}).get("code"))
        act_as(db, H)
        checks = [
            ("save_profile_card(명함 재생성)", "tastecard_v3_save_profile_card",
             {"p_card": card_payload(nameKo="부활시도", nameEn="revive"), "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": "revive542"}, {"auth_required"}),
            ("import_local_card", "tastecard_v3_import_local_card", {"p_card": card_payload(nameKo="부활", nameEn="revive")}, {"auth_required", "session_expired"}),
            ("get_my_profile", "tastecard_v3_get_my_profile", {}, {"auth_required", "session_expired"}),
            ("account_state", "tastecard_v3_account_state", {}, {"auth_required", "session_expired"}),
            ("list_gatherings", "tastecard_v3_list_gatherings", {}, {"session_expired"}),
            ("get_gathering_roster", "tastecard_v3_get_gathering_roster", {"p_gathering": g3_id}, {"session_expired"}),
            ("send_follow_request", "tastecard_v3_send_follow_request", {"p_target": A}, {"auth_required"}),
            ("block_user", "tastecard_v3_block_user", {"p_target": A}, {"auth_required"}),
            ("save_note", "tastecard_v3_save_note", {"p_user": A, "p_note": "부활 메모"}, {"auth_required"}),
            ("set_profile_sensitive", "tastecard_v3_set_profile_sensitive", {"p_contact": "x@example.com"}, {"auth_required"}),
            ("set_archive_consent", "tastecard_v3_set_archive_consent", {"p_allow": True}, {"auth_required"}),
            ("create_gathering", "tastecard_create_gathering", {"p_title": "부활 모임", "p_adult_confirmed": True}, {"session_expired"}),
            ("save_card(G3 기존 모임)", "tastecard_save_card", {"p_gathering": g3_id, "p_payload": {"name_ko": "부활"}, "p_consent": True}, {"session_expired", "not_member"}),
            ("join_gathering(기존 토큰으로 재입장)", "tastecard_join_gathering", {"p_slug": g3["slug"], "p_invite_token": tok3, "p_consent": True, "p_adult_confirmed": True}, {"session_expired"}),
            ("begin_join_attempt", "tastecard_begin_join_attempt", {"p_slug": g3["slug"]}, {"session_expired"}),
            ("get_invite_token", "tastecard_get_invite_token", {"p_gathering": g1_id}, {"session_expired"}),
            ("update_gathering_details", "tastecard_v3_update_gathering_details", {"p_gathering": g1_id, "p_description": "부활"}, {"auth_required", "session_expired"}),
            ("rotate_invite_token", "tastecard_rotate_invite_token", {"p_gathering": g1_id}, {"session_expired"}),
        ]
        for label, fn, args, hints in checks:
            act_as(db, H)
            good, hint, code = denied(fn, args, hints)
            r.check("C23 기존 JWT 차단 — %s → %s" % (label, "/".join(sorted(hints))), good, (hint, code))

        # 직접 REST(RLS) 읽기 — 0행 / 방장 권한 없음
        act_as(db, H)
        r.check("C24 기존 JWT RLS — cards_view 0행", len(rows(db.q("select * from public.cards_view"))) == 0, rows(db.q("select count(*) as n from public.cards_view")))
        r.check("C25 기존 JWT RLS — gathering_members 0행(호스트 권한 소멸)", len(rows(db.q("select * from public.gathering_members"))) == 0)
        r.check("C26 기존 JWT RLS — gathering_invites 0행 · profile_cards 0행 · personal_notes 0행",
                len(rows(db.q("select * from public.gathering_invites"))) == 0
                and len(rows(db.q("select * from public.profile_cards"))) == 0
                and len(rows(db.q("select * from public.personal_notes"))) == 0)
        ihost = one(db.q("select public.tastecard_is_host($1::uuid) as v", [g1_id]))
        r.check("C27 tastecard_is_host(G1) as 삭제된 H → false", ihost.get("v") is False, ihost)
        # 다른 사용자(A)는 계속 정상 — G3 모임방·종료된 G1 처리
        db.as_perm(A, MAIL[A])
        my_g = result(db.rpc("tastecard_v3_list_gatherings", {"p_limit": 50}))
        byslug = {x["slug"]: x for x in (my_g.get("items") or [])}
        r.check("C28 A 는 정상 — G3 active · G1 closed(멤버십 유지) · G1 초대 코드 조회 null(토큰 무효)",
                byslug.get(g3["slug"], {}).get("status") == "active" and byslug.get(g1["slug"], {}).get("status") == "closed", list(byslug.keys()))
        a_tok = db.rpc("tastecard_get_invite_token", {"p_gathering": g1_id})
        r.check("C29 종료 모임 G1 초대 토큰 조회 — 토큰 없음(무효화)", (result(a_tok).get("invite_token") in (None, "")) or (a_tok.get("ok") is False), (result(a_tok), err_hint(a_tok)))

        # --- 게스트만 있던 E 삭제 (호스트 F 의 모임은 계속 active · 초대 토큰 유지)
        r.section("D. 게스트 계정 E 삭제 — 모임은 유지")
        clear_rate(db)
        db.as_owner(); db.exec("delete from public.tastecard_events")
        db.as_perm(F, MAIL[F])
        gf, _ = create_gathering(db, F, "F 호스트 모임", p_date="2027-08-01")
        tokf = result(db.rpc("tastecard_get_invite_token", {"p_gathering": gf["id"]})).get("invite_token")
        join(db, E, gf["slug"], tokf)
        join(db, D, gf["slug"], tokf)
        db.as_perm(F, MAIL[F]); save_card(db, F, gf["id"], "가상폭스", contact="f@example.com")
        db.as_perm(E, MAIL[E]); save_card(db, E, gf["id"], "가상에코", contact="e@example.com", allergy=["땅콩"])
        db.as_perm(D, MAIL[D]); save_card(db, D, gf["id"], "가상델타", contact="d@example.com")
        db.as_owner()
        db.exec("insert into auth.sessions (id, user_id) values ('bbbbbbbb-0000-4000-8000-000000000003','%s')" % E)
        db.as_perm(E, MAIL[E])
        e_del = result(db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True}))
        db.as_owner()
        r.check("D1 E 삭제 — 탈퇴 1 · 카드 1 · 호스트 모임 종료 0", e_del.get("deleted") is True and e_del.get("gatheringsLeft") == 1
                and e_del.get("cardsDeleted") == 1 and e_del.get("gatheringsClosed") == 0, e_del)
        r.check("D2 F 모임 active 유지 · 초대 토큰 유지 · 남은 참석자(F·D) 카드·연락처 유지",
                one(db.q("select status from public.gatherings where id=$1", [gf["id"]])).get("status") == "active"
                and cnt("select count(*)::int as n from public.gathering_invites where gathering_id=$1", [gf["id"]]) == 1
                and cnt("select count(*)::int as n from public.cards where gathering_id=$1", [gf["id"]]) == 2
                and cnt("select count(*)::int as n from public.card_contact where gathering_id=$1", [gf["id"]]) == 2)
        r.check("D3 E 카드·연락처·알레르기·멤버십 0 · auth.users E 0",
                cnt("select count(*)::int as n from public.cards where owner_id=$1", [E]) == 0
                and cnt("select count(*)::int as n from public.card_contact where owner_id=$1", [E]) == 0
                and cnt("select count(*)::int as n from public.card_allergy where owner_id=$1", [E]) == 0
                and cnt("select count(*)::int as n from public.gathering_members where user_id=$1", [E]) == 0
                and cnt("select count(*)::int as n from auth.users where id=$1", [E]) == 0)

        # --- 익명 계정 · 없는 uid JWT
        r.section("E. 익명 계정 삭제 거부 · auth.users 에 없는 JWT")
        db.as_owner()
        db.exec("insert into auth.users (id, is_anonymous) values ('%s', true) on conflict (id) do update set is_anonymous=true" % G)
        db.exec("""insert into public.gathering_members (gathering_id, user_id, role) values ('%s','%s','guest') on conflict do nothing""" % (gf["id"], G))
        act_as(db, G)
        gdel = db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
        db.as_owner()
        r.check("E1 익명 계정 삭제 → identity_required · auth.users 행 유지",
                err_hint(gdel) == "identity_required" and cnt("select count(*)::int as n from auth.users where id=$1", [G]) == 1, err_hint(gdel))
        act_as(db, Z)
        z1 = db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="가짜", nameEn="fake"), "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": "fake542"})
        act_as(db, Z)
        z2 = db.rpc("tastecard_create_gathering", {"p_title": "가짜 모임", "p_adult_confirmed": True})
        r.check("E2 auth.users 에 없는 uid JWT — 명함 생성·모임 생성 모두 거부",
                z1.get("ok") is False and err_hint(z1) in ("auth_required", "session_expired") and z2.get("ok") is False and err_hint(z2) == "session_expired",
                (err_hint(z1), err_hint(z2)))
        act_as(db, Z)
        zm = db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
        r.check("E3 없는 uid(삭제 기록 없음)의 삭제 호출 → auth_required", zm.get("ok") is False and err_hint(zm) == "auth_required", err_hint(zm))

        db.as_owner()
        aud2 = result(db.rpc("tastecard_v3_audit_function_privileges"))
        r.check("F1 마무리 권한 감사 ok", aud2.get("ok") is True, aud2)

        print("\n" + "=" * 64)
        print("Stage 5.4.2 SQL 검증(PGlite): 통과 %d · 실패 %d" % (len(r.passed), len(r.failed)))
        print("=" * 64)
        browser.close()
        sys.exit(1 if r.failed else 0)


if __name__ == "__main__":
    main()
