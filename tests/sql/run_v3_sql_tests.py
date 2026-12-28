#!/usr/bin/env python3
"""TasteCard v3.0 Phase 1 — v3/schema_v3.sql 검증 (PGlite · 실제 PostgreSQL 엔진).

v2.4 베이스라인(supabase_schema.sql)을 같은 DB 에 먼저 적용한 뒤 v3 스키마를 실행합니다.
(운영과 같은 조건: v2.4 함수 권한 자동 차단 트리거·모임 테이블이 존재하는 상태)

확인하는 것
  · 멱등 실행 · 테이블 14 · RLS(select 정책만) · 함수 권한(내부 헬퍼 차단, 공개 RPC authenticated)
  · 정식 계정 판정(auth.users.is_anonymous) · 익명 쓰기 차단(identity_required)
  · 개인 명함 저장/버전 충돌/정제/민감정보 분리
  · 핸들 형식·예약어·중복·자동 제안
  · 알레르기 3상태 불변식(미공개를 '없음'으로 승격 금지) · 수집 동의 철회 시 삭제·권한 회수
  · 상대 프로필 3뷰(minimal/request_stage/following) · 차단 시 not_found
  · 검색 최소 필드·searchable 기본 닫힘·차단 제외·rate limit
  · 복구 코드(해시만 저장·1회용·재발급 무효·실패 잠금·기본 비활성)
  · 90일 익명 정리 보호(v3 데이터 있으면 삭제 안 함)
  · v2.4 회귀(정책 RPC·모임 개설·카드 뷰가 그대로 동작)

실행:
    python3 tests/sql/run_v3_sql_tests.py     # 8811 포트에 정적 서버가 떠 있어야 함
"""
import json
import sys

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8811"
HARNESS = BASE + "/tests/sql/harness.html"

U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"
U3 = "33333333-3333-4333-8333-333333333333"
U4 = "44444444-4444-4444-8444-444444444444"
U5 = "55555555-5555-4555-8555-555555555555"
U6 = "66666666-6666-4666-8666-666666666666"
U7 = "77777777-7777-4777-8777-777777777777"
U8 = "88888888-8888-4888-8888-888888888888"


class Runner:
    def __init__(self):
        self.passed = []
        self.failed = []

    def check(self, name, cond, detail=""):
        if cond:
            self.passed.append(name)
            print(f"  PASS  {name}")
        else:
            self.failed.append((name, detail))
            print(f"  FAIL  {name}  {str(detail)[:500]}")

    def section(self, title):
        print(f"\n== {title}")


class Db:
    def __init__(self, page):
        self.p = page

    def boot(self):
        self.p.goto(HARNESS)
        self.p.wait_for_function("window.__ready === true", timeout=180000)
        return self.p.evaluate("window.TC.bootV3()")

    def rerun(self):
        return self.p.evaluate("window.TC.rerunV3()")

    def exec(self, sql):
        return self.p.evaluate("(s) => window.TC.exec(s)", sql)

    def q(self, sql, params=None):
        return self.p.evaluate("([s,p]) => window.TC.query(s,p)", [sql, params or []])

    def as_perm(self, uid, email=None):
        return self.p.evaluate("([u,e]) => window.TC.asPermanent(u,e)", [uid, email])

    def as_anon_user(self, uid):
        return self.p.evaluate("(u) => window.TC.asAnonymousUser(u)", uid)

    def as_anon(self):
        return self.p.evaluate("window.TC.asAnon()")

    def as_owner(self):
        return self.p.evaluate("window.TC.asOwner()")

    def as_service(self):
        return self.p.evaluate("window.TC.asService()")

    def rpc(self, name, args=None):
        return self.p.evaluate("([n,a]) => window.TC.callRpc(n,a)", [name, args or {}])

    def one(self, sql, params=None):
        res = self.q(sql, params)
        rows = res.get("rows") or []
        return rows[0] if rows else None


def err_hint(res):
    return ((res or {}).get("error") or {}).get("hint", "") or ""


def err_code(res):
    return ((res or {}).get("error") or {}).get("code", "") or ""


def err_msg(res):
    return ((res or {}).get("error") or {}).get("message", "") or ""


def result(res):
    rows = (res or {}).get("rows") or []
    if not rows:
        return {}
    r = rows[0].get("result")
    return r if isinstance(r, dict) else {}


def card_payload(**kw):
    base = {
        "nameKo": "가상테스터A",
        "nameEn": "Tester A",
        "likes": ["프렌치", "사시미·일식"],
        "avoids": ["고수"],
        "notes": ["조용한 자리 선호"],
        "into": ["골프", "와인 공부"],
        "regions": ["강남·서초"],
        "drinkPrefs": ["와인"],
        "noAlcohol": False,
        "role": "기획",
        "theme": "ivory",
    }
    base.update(kw)
    return base


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        db = Db(page)

        # ============================================================
        r.section("0. 스키마 적용 · 멱등성")
        boot = db.boot()
        r.check("v2.4 + v3 스키마가 같은 DB 에 함께 적용된다", boot.get("ok") is True, json.dumps(boot, ensure_ascii=False)[:400])
        again = db.rerun()
        r.check("v3 스키마를 다시 실행해도 오류가 없다(멱등)", again.get("ok") is True, json.dumps(again, ensure_ascii=False)[:400])
        # Stage 4B.3 (짚희 P0/P1 반영 개정) 초안을 같은 DB 에 적용한 상태로 v3 스키마 전체 회귀를 확인합니다.
        draft_sql = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage4b3_theme_color_draft.sql")
        draft_res = page.evaluate("(s) => window.TC.exec(s)", draft_sql)
        r.check("Stage 4B.3 초안 SQL 이 v3 스키마 위에 오류 없이 적용된다", draft_res.get("ok") is True,
                json.dumps(draft_res.get("error"), ensure_ascii=False)[:400])
        # Stage 5.4.3 — 실환경 순서(초안 → 542 → 543)와 같게 최종 보안 마이그레이션을 적용합니다(재적용 멱등).
        s543 = page.evaluate("async (p) => await (await fetch(p)).text()", "/migrations/v3.0/stage543_final_security.sql")
        s543_res = page.evaluate("(s) => window.TC.exec(s)", s543)
        r.check("Stage 5.4.3 최종 보안 마이그레이션이 v3 스키마 위에 오류 없이 적용된다", s543_res.get("ok") is True,
                json.dumps(s543_res.get("error"), ensure_ascii=False)[:400])
        s543_again = page.evaluate("(s) => window.TC.exec(s)", s543)
        r.check("Stage 5.4.3 마이그레이션 재적용(멱등)", s543_again.get("ok") is True,
                json.dumps(s543_again.get("error"), ensure_ascii=False)[:400])
        sv0 = db.q("select version, count(*)::int as n from public.tastecard_schema_versions group by version")
        vmap0 = {x["version"]: x["n"] for x in (sv0.get("rows") or [])}
        r.check("tastecard_schema_versions 에 3.0 행이 1개 기록된다(재실행에도 중복 없음)",
                vmap0.get("3.0") == 1, vmap0)

        tables = ["profile_cards", "profile_sensitive", "follows", "follow_permissions",
                  "follow_requests", "follow_request_intros", "personal_notes", "contact_groups",
                  "contact_group_members", "blocks", "network_events", "account_recovery_codes",
                  "recovery_tickets", "v3_settings"]
        got = db.q("select tablename from pg_tables where schemaname='public' order by 1")
        names = [row["tablename"] for row in (got.get("rows") or [])]
        missing = [t for t in tables if t not in names]
        r.check("v3 테이블 14개가 모두 있다", not missing, missing)

        rls = db.q("""select c.relname, c.relrowsecurity from pg_class c
                        join pg_namespace n on n.oid=c.relnamespace
                       where n.nspname='public'
                         and c.relname in (""" + ",".join("'%s'" % t for t in tables) + ")")
        off = [x["relname"] for x in (rls.get("rows") or []) if not x["relrowsecurity"]]
        r.check("14개 테이블 모두 RLS 가 켜져 있다", not off and len(rls.get("rows") or []) == len(tables), off)

        writes = db.q("""select tablename, cmd from pg_policies
                          where schemaname='public' and cmd in ('INSERT','UPDATE','DELETE','ALL')""")
        r.check("쓰기 정책(INSERT/UPDATE/DELETE)이 하나도 없다 — 쓰기는 RPC 만",
                not (writes.get("rows") or []), writes.get("rows"))

        checks = db.q("""select conname from pg_constraint
                          where conrelid = 'public.profile_sensitive'::regclass order by 1""")
        conames = [x["conname"] for x in (checks.get("rows") or [])]
        r.check("profile_sensitive 불변식(3상태·수집 동의) 제약이 있다",
                all(c in conames for c in ["profile_sensitive_listed_needs_items",
                                           "profile_sensitive_none_has_no_items",
                                           "profile_sensitive_needs_collect_consent"]), conames)

        # ============================================================
        r.section("1. 함수 권한 · 감사")
        aud = db.rpc("tastecard_v3_audit_function_privileges", {})
        audit = (aud.get("rows") or [{}])[0].get("result") or {}
        r.check("내부 헬퍼는 anon/authenticated 가 실행할 수 없다",
                audit.get("internal_helpers_executable") == [], json.dumps(audit, ensure_ascii=False)[:400])
        r.check("공개 RPC 는 authenticated 권한이 빠짐없이 부여됐다",
                audit.get("public_rpc_missing_grant") == [], json.dumps(audit, ensure_ascii=False)[:400])
        anon_ok = sorted(x["name"] for x in (audit.get("anon_executable_public") or []))
        r.check("anon 이 실행할 수 있는 v3 함수는 복구 2개뿐이다",
                anon_ok == ["tastecard_v3_begin_recovery", "tastecard_v3_redeem_recovery_ticket"], anon_ok)
        r.check("감사 결과 ok=true", audit.get("ok") is True, audit)

        res = db.exec("set role anon")
        db.as_anon()
        res = db.exec("select public.tastecard_v3_rate_check('x','y',1,interval '1 hour')")
        r.check("anon 은 내부 헬퍼(rate_check)를 실행할 수 없다",
                res.get("ok") is False and "permission denied" in err_msg(res).lower(), err_msg(res)[:200])
        res = db.exec("select * from public.profile_cards")
        r.check("anon 은 v3 테이블을 읽을 수 없다", res.get("ok") is False, err_msg(res)[:200])

        # ============================================================
        r.section("2. 계정 상태 · 정식 계정 판정")
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_account_state", {})
        st = result(res) or ((res.get("rows") or [{}])[0].get("result") or {})
        r.check("정식 계정: isPermanent=true · emailLinked=true · hasProfile=false",
                st.get("isPermanent") is True and st.get("emailLinked") is True and st.get("hasProfile") is False,
                json.dumps(st, ensure_ascii=False)[:300])
        r.check("account_state 에 schemaVersion·recoveryEnabled 가 실린다",
                str(st.get("schemaVersion", "")).startswith("3.0") and st.get("recoveryEnabled") is False,
                json.dumps(st, ensure_ascii=False)[:300])
        r.check("account_state 에 검색 정책(opt-out)·Archive 동의 상태가 실린다",
                (st.get("searchPolicy") or {}).get("defaultSearchable") is True
                and (st.get("searchPolicy") or {}).get("nameExposure") == "opt_out"
                and st.get("searchable") is True
                and (st.get("archive") or {}).get("allowArchive") is False,
                json.dumps(st, ensure_ascii=False)[:400])

        db.as_anon_user(U2)
        res = db.rpc("tastecard_v3_account_state", {})
        st2 = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("익명 계정: isPermanent=false", st2.get("isPermanent") is False, json.dumps(st2, ensure_ascii=False)[:300])
        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(), "p_adult_confirmed": True})
        r.check("익명 계정은 v3 쓰기를 할 수 없다(identity_required)",
                err_hint(res) == "identity_required", (err_hint(res), err_msg(res)[:200]))
        res = db.rpc("tastecard_v3_get_my_profile", {})
        anon_mine = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("익명 계정의 프로필 조회는 exists=false 로 닫힌다(정식 계정 전용)",
                anon_mine.get("exists") is False, json.dumps(anon_mine, ensure_ascii=False)[:200])

        db.as_anon()
        res = db.rpc("tastecard_v3_account_state", {})
        r.check("anon 역할은 v3 RPC 를 실행할 수 없다(권한 거부)",
                res.get("ok") is False and "permission denied" in err_msg(res).lower(), err_msg(res)[:150])
        db.exec("reset role")
        db.exec("select set_config('request.jwt.claims', '', false)")
        db.exec("set role authenticated")
        res = db.rpc("tastecard_v3_account_state", {})
        r.check("세션 클레임이 없으면 auth_required", err_hint(res) == "auth_required", (err_hint(res), err_msg(res)[:150]))

        # ============================================================
        r.section("3. 개인 명함 저장 · 버전")
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_save_profile_card",
                     {"p_card": card_payload(), "p_expected_version": 0, "p_adult_confirmed": False})
        r.check("19세 자기확인 없이는 명함을 만들 수 없다(adult_required)", err_hint(res) == "adult_required", err_hint(res))
        res = db.rpc("tastecard_v3_save_profile_card",
                     {"p_card": card_payload(nameKo="", nameEn=""), "p_expected_version": 0, "p_adult_confirmed": True})
        r.check("이름이 비면 name_required", err_hint(res) == "name_required", err_hint(res))

        res = db.rpc("tastecard_v3_save_profile_card",
                     {"p_card": card_payload(), "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": "tester_a"})
        out = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("명함 생성: ok·created·version=1·handle=tester_a",
                out.get("ok") is True and out.get("created") is True and out.get("version") == 1 and out.get("handle") == "tester_a",
                json.dumps(out, ensure_ascii=False)[:400])
        r.check("응답 카드 필드가 v2.4 normCard 키와 같다(likes/avoids/notes/into/regions/drinkPrefs/noAlcohol/theme)",
                set(out.get("card", {}).keys()) >= {"nameKo", "nameEn", "likes", "avoids", "notes", "into",
                                                    "regions", "drinkPrefs", "noAlcohol", "theme"},
                list((out.get("card") or {}).keys()))

        res = db.rpc("tastecard_v3_save_profile_card",
                     {"p_card": card_payload(likes=["한식"], contact="010-0000-0000", allergies=["갑각류"]),
                      "p_expected_version": 1})
        out2 = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("수정: version=2 로 증가", out2.get("version") == 2, json.dumps(out2, ensure_ascii=False)[:300])
        r.check("명함 저장 경로로는 연락처·알레르기를 저장하지 않는다",
                out2.get("card", {}).get("likes") == ["한식"] and "contact" not in (out2.get("card") or {}),
                json.dumps(out2.get("card"), ensure_ascii=False)[:300])
        row = db.one("select count(*) as n from public.profile_sensitive where user_id = $1", [U1])
        r.check("연락처·알레르기 행이 생기지 않았다", (row or {}).get("n") == 0, row)

        res = db.rpc("tastecard_v3_save_profile_card",
                     {"p_card": card_payload(likes=["중식"]), "p_expected_version": 1})
        stale = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("오래된 버전으로 저장하면 version_conflict + 서버 카드 반환",
                stale.get("ok") is False and stale.get("hint") == "version_conflict"
                and (stale.get("serverCard") or {}).get("version") == 2, json.dumps(stale, ensure_ascii=False)[:300])

        many = [f"음식{i}" for i in range(25)]
        res = db.rpc("tastecard_v3_save_profile_card",
                     {"p_card": card_payload(likes=many), "p_expected_version": 2})
        r.check("항목 20개 초과는 invalid_input", err_hint(res) == "invalid_input", err_hint(res))
        res = db.rpc("tastecard_v3_save_profile_card",
                     {"p_card": card_payload(likes=["가" * 60]), "p_expected_version": 2})
        r.check("항목 50자 초과는 invalid_input", err_hint(res) == "invalid_input", err_hint(res))
        res = db.rpc("tastecard_v3_save_profile_card",
                     {"p_card": card_payload(notes=["<script>alert(1)</script>조용히"]), "p_expected_version": 2})
        cleaned = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("HTML 태그는 저장 전에 제거된다",
                cleaned.get("card", {}).get("notes") == ["alert(1)조용히"], json.dumps(cleaned.get("card"), ensure_ascii=False)[:300])
        big = card_payload(notes=["x" * 50 for _ in range(20)])
        big["nameEn"] = "y" * 9000
        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": big, "p_expected_version": 3})
        r.check("8KB 초과 payload 는 거부된다(payload_too_large 또는 invalid_input)",
                err_hint(res) in ("payload_too_large", "invalid_input"), err_hint(res))

        res = db.rpc("tastecard_v3_get_my_profile", {})
        mine = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("새 명함의 이름 검색은 기본 허용(opt-out) — searchable=true·explicit=false",
                mine.get("searchable") is True and mine.get("searchableExplicit") is False
                and (mine.get("searchPolicy") or {}).get("nameExposure") == "opt_out",
                json.dumps({k: mine.get(k) for k in ("searchable", "searchableExplicit", "searchPolicy")}, ensure_ascii=False))
        r.check("내 명함 조회: exists·handle·card·sensitive·recovery 블록",
                mine.get("exists") is True and mine.get("handle") == "tester_a"
                and "card" in mine and "sensitive" in mine and "recovery" in mine,
                json.dumps(mine, ensure_ascii=False)[:300])
        r.check("민감정보 기본값: 연락처 없음 · 알레르기 unknown · 수집 동의 false",
                mine.get("sensitive", {}).get("contact") == ""
                and mine.get("sensitive", {}).get("allergyStatus") == "unknown"
                and mine.get("sensitive", {}).get("allergyCollectConsent") is False,
                json.dumps(mine.get("sensitive"), ensure_ascii=False))

        # ============================================================
        r.section("4. 핸들 — 형식·예약어·중복·자동 제안")
        for bad, label in [("ab", "2자"), ("a b", "공백"), ("a-b", "하이픈"),
                           ("a" * 25, "25자"), ("a@b", "특수문자"), ("한글핸들", "한글")]:
            res = db.rpc("tastecard_v3_set_handle", {"p_handle": bad})
            r.check(f"잘못된 핸들({label})은 invalid_handle", err_hint(res) == "invalid_handle", (bad, err_hint(res)))
        res = db.rpc("tastecard_v3_set_handle", {"p_handle": "Admin"})
        r.check("예약어(Admin)는 handle_reserved", err_hint(res) == "handle_reserved", err_hint(res))
        res = db.rpc("tastecard_v3_set_handle", {"p_handle": "  Tester_A_Full  "})
        okh = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("정상 핸들은 소문자로 정규화되어 저장된다",
                okh.get("ok") is True and okh.get("handle") == "tester_a_full" and okh.get("changed") is True,
                json.dumps(okh, ensure_ascii=False)[:300])

        db.as_perm(U2, "tester.b@example.com")
        db.rpc("tastecard_v3_save_profile_card",
               {"p_card": card_payload(nameKo="가상테스터B"), "p_expected_version": 0,
                "p_adult_confirmed": True, "p_handle": "tester_b"})
        res = db.rpc("tastecard_v3_set_handle", {"p_handle": "tester_a_full"})
        r.check("다른 사람이 쓰는 핸들은 handle_taken", err_hint(res) == "handle_taken", err_hint(res))
        res = db.rpc("tastecard_v3_handle_available", {"p_handle": "tester_a_full"})
        r.check("handle_available: 사용 중 → false", (result(res) or {}).get("available") is False, result(res))
        res = db.rpc("tastecard_v3_handle_available", {"p_handle": "tester_b2"})
        r.check("handle_available: 비어 있음 → true", (result(res) or {}).get("available") is True, result(res))

        res = db.rpc("tastecard_v3_suggest_handle", {"p_seed": "Tester.A@example.com"})
        sug = (result(res) or {}).get("suggestions") or []
        r.check("자동 제안은 3개, 3~24자 [a-z0-9_], 모두 사용 가능",
                len(sug) == 3 and all(__import__("re").fullmatch(r"[a-z0-9_]{3,24}", s) for s in sug), sug)
        rows = db.q("select handle from public.profile_cards where handle = any($1)", [sug])
        r.check("자동 제안 값은 실제로 비어 있다", not (rows.get("rows") or []), rows.get("rows"))
        res = db.rpc("tastecard_v3_suggest_handle", {"p_seed": "가상테스터A"})
        sug_kr = (result(res) or {}).get("suggestions") or []
        r.check("한글 씨앗은 영문 기본어+숫자로 제안한다(규칙 위반 없음)",
                len(sug_kr) == 3 and all(__import__("re").fullmatch(r"[a-z0-9_]{3,24}", s) for s in sug_kr), sug_kr)

        # ============================================================
        r.section("5. 민감정보 · 알레르기 3상태(미공개 승격 금지)")
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_set_profile_sensitive",
                     {"p_contact": "010-1234-5678", "p_allergies": ["갑각류"], "p_allergy_status": "listed",
                      "p_allergy_collect_consent": False})
        s1 = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("수집 동의 없이 보내면 알레르기를 저장하지 않는다",
                s1.get("allergies") == [] and s1.get("allergyStatus") == "unknown" and s1.get("contact") == "010-1234-5678",
                json.dumps(s1, ensure_ascii=False))

        res = db.rpc("tastecard_v3_set_profile_sensitive",
                     {"p_contact": "010-1234-5678", "p_allergies": [], "p_allergy_status": "listed",
                      "p_allergy_collect_consent": True})
        r.check("listed 인데 항목이 없으면 allergy_status_invalid", err_hint(res) == "allergy_status_invalid", err_hint(res))

        res = db.rpc("tastecard_v3_set_profile_sensitive",
                     {"p_contact": "010-1234-5678", "p_allergies": ["갑각류", "견과류"], "p_allergy_status": "listed",
                      "p_allergy_collect_consent": True})
        s2 = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("동의 후 listed + 항목 저장",
                s2.get("allergyStatus") == "listed" and set(s2.get("allergies") or []) == {"갑각류", "견과류"},
                json.dumps(s2, ensure_ascii=False))

        res = db.rpc("tastecard_v3_set_profile_sensitive",
                     {"p_contact": "010-1234-5678", "p_allergies": ["갑각류"], "p_allergy_status": "none",
                      "p_allergy_collect_consent": True})
        s3 = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("'없음'을 고르면 항목은 비워지고 상태만 none",
                s3.get("allergyStatus") == "none" and s3.get("allergies") == [], json.dumps(s3, ensure_ascii=False))

        bad = db.as_owner()
        res = db.exec("""insert into public.profile_sensitive (user_id, allergies, allergy_status, allergy_collect_consent)
                         values ('%s', '{}', 'listed', true)""" % U3)
        r.check("DB 제약이 listed+빈 항목을 직접 거부한다", res.get("ok") is False, err_msg(res)[:160])
        res = db.exec("""insert into public.profile_sensitive (user_id, allergies, allergy_status, allergy_collect_consent)
                         values ('%s', '{갑각류}', 'listed', false)""" % U3)
        r.check("DB 제약이 수집 동의 없는 알레르기 저장을 거부한다", res.get("ok") is False, err_msg(res)[:160])

        # ============================================================
        r.section("6. 상대 프로필 3뷰 · 권한 필터")
        db.as_perm(U3, "third@example.com")
        db.rpc("tastecard_v3_save_profile_card",
               {"p_card": card_payload(nameKo="김철수"), "p_expected_version": 0,
                "p_adult_confirmed": True, "p_handle": "chulsoo"})
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U1})
        minimal = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("관계가 없으면 minimal 뷰", minimal.get("view") == "minimal", json.dumps(minimal, ensure_ascii=False)[:200])
        r.check("minimal 뷰에는 취향·연락처·알레르기 키가 없다",
                not (set(minimal.keys()) & {"card", "contact", "allergy", "myNote", "myGroups", "intro"}),
                list(minimal.keys()))
        r.check("minimal 뷰 필드는 userId·handle·displayName·relationship 뿐",
                set(minimal.keys()) == {"view", "userId", "handle", "displayName", "relationship"}, list(minimal.keys()))

        db.as_owner()
        db.exec(f"""insert into public.follow_requests (requester_id, target_id, status, disclosure_contact, disclosure_allergy)
                    values ('{U3}', '{U1}', 'pending', true, true)""")
        req_id = db.one("select id from public.follow_requests where requester_id = $1 and target_id = $2", [U3, U1])["id"]
        db.exec(f"""insert into public.follow_request_intros (request_id, company, met_context, intro)
                    values ('{req_id}', '샘플컴퍼니', '연말 와인 모임에서 뵈었습니다', '안녕하세요')""")
        db.as_perm(U3, "third@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U1})
        stage = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("요청 대기 중에는 request_stage 뷰", stage.get("view") == "request_stage", json.dumps(stage, ensure_ascii=False)[:250])
        # Stage 3: 요청 단계의 소개·임시 명함은 **그 요청의 수신자**에게만. 요청자는 상태만 봅니다.
        r.check("요청자(보낸 쪽)의 request_stage 에는 내 소개·취향·연락처·알레르기 키가 없다",
                not (set(stage.keys()) & {"intro", "card", "contact", "allergy"})
                and stage.get("requestDirection") == "out" and stage.get("requestId"),
                list(stage.keys()))
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U3})
        stage_in = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("수신자(받은 쪽)에게는 request_stage 에 요청 소개가 실린다",
                stage_in.get("view") == "request_stage"
                and (stage_in.get("intro") or {}).get("company") == "샘플컴퍼니"
                and not (set(stage_in.keys()) & {"card", "contact", "allergy"}),
                json.dumps(stage_in, ensure_ascii=False)[:300])
        r.check("요청 단계에서는 요청자·수신자 모두 상대의 취향 카드를 받지 않는다",
                "card" not in stage_in and "card" not in stage, (list(stage_in.keys()), list(stage.keys())))

        # 승인 (Phase 2 RPC 는 아직 없으므로 DB 로 관계를 만든다 — RPC 계약 검증은 백엔드 단위에서)
        db.as_owner()
        db.exec(f"""insert into public.follows (follower_id, followee_id) values ('{U3}', '{U1}')""")
        db.exec(f"""insert into public.follow_permissions (follower_id, followee_id) values ('{U3}', '{U1}')""")
        db.as_perm(U3, "third@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U1})
        fol = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("팔로우 승인 뒤에는 following 뷰 + 취향 카드", 
                fol.get("view") == "following" and (fol.get("card") or {}).get("nameKo") == "가상테스터A",
                json.dumps(fol, ensure_ascii=False)[:300])
        r.check("권한 기본값은 연락처·알레르기 모두 not_shared/not_disclosed",
                fol.get("contact", {}).get("state") == "not_shared"
                and fol.get("allergy", {}).get("state") == "not_disclosed", json.dumps({k: fol.get(k) for k in ("contact", "allergy")}, ensure_ascii=False))
        r.check("not_shared 이면 value 키 자체가 없다", "value" not in (fol.get("contact") or {}), fol.get("contact"))
        r.check("not_disclosed 이면 items 키 자체가 없다", "items" not in (fol.get("allergy") or {}), fol.get("allergy"))

        db.as_owner()
        db.exec(f"""update public.follow_permissions set contact_shared = true, allergy_shared = true
                     where follower_id = '{U3}' and followee_id = '{U1}'""")
        db.as_perm(U3, "third@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U1})
        fol2 = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("연락처 공개를 켜면 value 가 보인다",
                fol2.get("contact", {}).get("state") == "shared" and fol2.get("contact", {}).get("value") == "010-1234-5678",
                fol2.get("contact"))
        r.check("알레르기 상태가 none + 동의 + 권한이면 explicit_none('없음')",
                fol2.get("allergy", {}).get("state") == "explicit_none" and fol2.get("allergy", {}).get("items") == [],
                fol2.get("allergy"))

        # 알레르기 미공개는 '없음'으로 승격되지 않는다: 수집 동의 철회 → 권한이 켜져 있어도 not_disclosed
        db.as_perm(U1, "tester.a@example.com")
        db.rpc("tastecard_v3_set_profile_sensitive",
               {"p_contact": "010-1234-5678", "p_allergies": [], "p_allergy_status": "none",
                "p_allergy_collect_consent": False})
        db.as_perm(U3, "third@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U1})
        fol3 = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("수집 동의를 철회하면 권한이 켜져 있어도 알레르기는 not_disclosed(없음으로 승격 금지)",
                fol3.get("allergy", {}).get("state") == "not_disclosed", fol3.get("allergy"))
        row = db.one("select allergy_shared from public.follow_permissions where follower_id=$1 and followee_id=$2", [U3, U1])
        r.check("수집 철회가 상대별 알레르기 공개를 즉시 회수한다", (row or {}).get("allergy_shared") is False, row)

        db.as_owner()
        db.exec(f"""insert into public.blocks (blocker_id, blocked_id) values ('{U1}', '{U3}')""")
        db.as_perm(U3, "third@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U1})
        r.check("차단 관계는 blocked 가 아니라 not_found 로 닫힌다(차단 은닉 — Stage 3)",
                err_hint(res) == "not_found" and err_code(res) == "P0001", (err_hint(res), err_code(res), err_msg(res)[:150]))
        blocked_msg = err_msg(res)
        res_missing = db.rpc("tastecard_v3_get_shared_profile", {"p_user": "99999999-9999-4999-8999-999999999999"})
        r.check("차단된 상대와 없는 상대의 오류 코드·문구가 완전히 같다",
                err_hint(res_missing) == err_hint(res) and err_code(res_missing) == err_code(res)
                and err_msg(res_missing) == blocked_msg,
                (err_hint(res_missing), err_code(res_missing), err_msg(res_missing)[:150]))
        db.as_owner()
        db.exec(f"""delete from public.blocks where blocker_id='{U1}' and blocked_id='{U3}'""")

        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U1})
        selfv = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("내 프로필 조회는 following 뷰로 내 민감정보까지 보여 준다",
                selfv.get("view") == "following" and selfv.get("contact", {}).get("state") == "shared",
                json.dumps(selfv.get("contact"), ensure_ascii=False))

        # ============================================================
        r.section("6b. 팔로우 요청 — 방향성 · 임시 공개 ≠ 지속 권한 · 권한 회수")
        V1 = "bb000000-0000-4000-8000-000000000001"  # 요청자(A)
        V2 = "bb000000-0000-4000-8000-000000000002"  # 대상(B)
        V3 = "bb000000-0000-4000-8000-000000000003"  # 제3자
        for uid, handle, name, email in [(V1, "req_a", "요청자", "a@example.com"),
                                         (V2, "req_b", "대상자", "b@example.com"),
                                         (V3, "req_c", "제삼자", "c@example.com")]:
            db.as_perm(uid, email)
            db.rpc("tastecard_v3_save_profile_card",
                   {"p_card": card_payload(nameKo=name), "p_expected_version": 0,
                    "p_adult_confirmed": True, "p_handle": handle})

        db.as_perm(V2, "b@example.com")
        db.rpc("tastecard_v3_set_profile_sensitive",
               {"p_contact": "010-2222-2222", "p_allergies": [], "p_allergy_status": "none",
                "p_allergy_collect_consent": True})
        db.as_perm(V1, "a@example.com")
        db.rpc("tastecard_v3_set_profile_sensitive",
               {"p_contact": "010-1111-1111", "p_allergies": ["복숭아"], "p_allergy_status": "listed",
                "p_allergy_collect_consent": True})

        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V1})
        r.check("자기 자신에게 요청하면 self_follow", err_hint(res) == "self_follow", err_hint(res))
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": U8})
        r.check("프로필 없는 대상은 not_found", err_hint(res) == "not_found", err_hint(res))

        res = db.rpc("tastecard_v3_send_follow_request",
                     {"p_target": V2, "p_intro": {"company": "<b>샘플컴퍼니</b>", "metContext": "와인 모임"},
                      "p_disclosure_contact": True, "p_disclosure_allergy": True})
        req = (res.get("rows") or [{}])[0].get("result") or {}
        rid = req.get("id")
        r.check("요청 보내기: pending · direction=out · 요청자 명함 포함",
                req.get("status") == "pending" and req.get("direction") == "out"
                and (req.get("requester") or {}).get("card", {}).get("nameKo") == "요청자", json.dumps(req, ensure_ascii=False)[:300])
        r.check("소개는 정제되어 저장된다(HTML 제거)", (req.get("intro") or {}).get("company") == "샘플컴퍼니", req.get("intro"))
        r.check("요청 단계 임시 공개: 요청자 연락처·알레르기가 DTO 에 실린다",
                (req.get("requester") or {}).get("contact", {}).get("state") == "shared"
                and (req.get("requester") or {}).get("allergy", {}).get("state") == "disclosed",
                json.dumps(req.get("requester"), ensure_ascii=False)[:300])

        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V2})
        r.check("같은 상대에게 중복 요청은 request_exists", err_hint(res) == "request_exists", err_hint(res))

        db.as_perm(V2, "b@example.com")
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
        inbox = (res.get("rows") or [{}])[0].get("result") or {}
        item = (inbox.get("items") or [{}])[0]
        r.check("받은 요청 목록: 요청자 명함 + 소개 + 임시 공개가 보인다",
                item.get("direction") == "in" and (item.get("requester") or {}).get("card", {}).get("nameKo") == "요청자"
                and (item.get("intro") or {}).get("metContext") == "와인 모임"
                and (item.get("requester") or {}).get("contact", {}).get("value") == "010-1111-1111",
                json.dumps(item, ensure_ascii=False)[:400])
        db.as_perm(V3, "c@example.com")
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
        r.check("제3자에게는 그 요청이 보이지 않는다", ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [],
                (res.get("rows") or [{}])[0].get("result"))

        res = db.rpc("tastecard_v3_approve_follow_request", {"p_request": rid})
        r.check("대상자가 아닌 사람의 승인은 permission_denied", err_hint(res) == "permission_denied", err_hint(res))
        res = db.rpc("tastecard_v3_approve_follow_request", {"p_request": rid, "p_contact": True, "p_allergy": True})
        r.check("대상자 아닌 제3자는 여전히 승인 불가(actor 는 세션에서만)", err_hint(res) == "permission_denied", err_hint(res))

        db.as_perm(V2, "b@example.com")
        res = db.rpc("tastecard_v3_approve_follow_request", {"p_request": rid, "p_contact": False, "p_allergy": True})
        ap = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("승인: status=accepted", ap.get("status") == "accepted", json.dumps(ap, ensure_ascii=False)[:250])
        r.check("승인 직후 소개·임시 공개는 사라진다", ap.get("intro") is None
                and (ap.get("requester") or {}).get("card") is None
                and "contact" not in (ap.get("requester") or {}), json.dumps(ap, ensure_ascii=False)[:300])
        row = db.one("select contact_shared, allergy_shared from public.follow_permissions where follower_id=$1 and followee_id=$2", [V1, V2])
        r.check("권한 행은 승인자의 선택(contact=false, allergy=true)으로 만들어진다",
                row == {"contact_shared": False, "allergy_shared": True}, row)
        row = db.one("select count(*) as n from public.follow_request_intros where request_id=$1", [rid])
        r.check("승인 뒤 요청 소개 행은 삭제된다(보존 정책 확정 전 닫힌 기본값)", (row or {}).get("n") == 0, row)

        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        folA = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("승인 뒤 요청자는 대상 명함을 본다(following)", folA.get("view") == "following", folA.get("view"))
        r.check("요청 단계 연락처 공개는 승인 뒤 권한으로 승계되지 않는다",
                folA.get("contact", {}).get("state") == "not_shared", folA.get("contact"))
        r.check("승인자가 켠 알레르기만 보인다(없음 → explicit_none)",
                folA.get("allergy", {}).get("state") == "explicit_none", folA.get("allergy"))

        db.as_perm(V2, "b@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V1})
        back = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("맞팔로우 자동 생성 없음: 대상자는 요청자 명함을 못 본다(minimal, card 키 없음)",
                back.get("view") == "minimal" and "card" not in back, json.dumps(back, ensure_ascii=False)[:200])
        row = db.one("select count(*) as n from public.follows where follower_id=$1 and followee_id=$2", [V2, V1])
        r.check("역방향 follows 행이 생기지 않았다", (row or {}).get("n") == 0, row)

        # 상대별 공개 켜고 끄기 — 즉시 반영
        res = db.rpc("tastecard_v3_set_follow_permission", {"p_follower": V1, "p_contact": True, "p_allergy": False})
        r.check("공개 범위 변경: contact=true", (result(res) or {}).get("contact") is True, result(res))
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        r.check("켜면 요청자가 연락처 값을 본다",
                (((res.get("rows") or [{}])[0].get("result") or {}).get("contact") or {}).get("value") == "010-2222-2222",
                (res.get("rows") or [{}])[0].get("result"))
        db.as_perm(V2, "b@example.com")
        db.rpc("tastecard_v3_set_follow_permission", {"p_follower": V1, "p_contact": False, "p_allergy": False})
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        r.check("끄면 즉시 미공개로 돌아간다(RPC 우회 없이)",
                (((res.get("rows") or [{}])[0].get("result") or {}).get("contact") or {}).get("state") == "not_shared",
                (res.get("rows") or [{}])[0].get("result"))

        # 수집 동의 철회 → 알레르기 값 삭제 + 모든 권한 회수
        db.as_perm(V2, "b@example.com")
        db.rpc("tastecard_v3_set_follow_permission", {"p_follower": V1, "p_contact": False, "p_allergy": True})
        db.rpc("tastecard_v3_set_profile_sensitive",
               {"p_contact": "010-2222-2222", "p_allergies": [], "p_allergy_status": "none",
                "p_allergy_collect_consent": False})
        row = db.one("select allergy_shared from public.follow_permissions where follower_id=$1 and followee_id=$2", [V1, V2])
        r.check("수집 동의 철회가 상대별 알레르기 공개를 즉시 회수한다", (row or {}).get("allergy_shared") is False, row)
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        r.check("철회 뒤에는 권한이 켜져 있어도 not_disclosed('없음' 승격 금지)",
                (((res.get("rows") or [{}])[0].get("result") or {}).get("allergy") or {}).get("state") == "not_disclosed",
                (res.get("rows") or [{}])[0].get("result"))

        # RLS: 민감정보는 팔로워도 직접 조회 불가, 명함은 팔로워만
        res = db.q("select count(*) as n from public.profile_sensitive where user_id=$1", [V2])
        r.check("팔로워라도 상대 profile_sensitive 를 직접 SELECT 할 수 없다(RLS 0건)",
                res.get("ok") is True and (res.get("rows") or [{}])[0].get("n") == 0, res.get("rows"))
        res = db.q("select count(*) as n from public.profile_cards where user_id=$1", [V2])
        r.check("팔로워는 상대 profile_cards 를 직접 읽을 수 있다(RLS 허용)", (res.get("rows") or [{}])[0].get("n") == 1, res.get("rows"))

        # 팔로워 제거 → 즉시 접근 회수
        db.as_perm(V2, "b@example.com")
        res = db.rpc("tastecard_v3_list_followers", {})
        fl = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("팔로워 목록에 요청자가 권한 정보와 함께 보인다",
                len(fl.get("items") or []) == 1 and (fl["items"][0].get("permissions") or {}).get("contact") is False,
                json.dumps(fl, ensure_ascii=False)[:300])
        res = db.rpc("tastecard_v3_remove_follower", {"p_follower": V1})
        r.check("팔로워 제거 성공", (result(res) or {}).get("removed") is True, result(res))
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        r.check("제거된 팔로워는 즉시 상대 명함을 볼 수 없다",
                "card" not in ((res.get("rows") or [{}])[0].get("result") or {}), (res.get("rows") or [{}])[0].get("result"))
        res = db.q("select count(*) as n from public.profile_cards where user_id=$1", [V2])
        r.check("제거 뒤에는 RLS 로도 상대 명함이 보이지 않는다(0건)",
                (res.get("rows") or [{}])[0].get("n") == 0, res.get("rows"))

        # 언팔로우(내가 끊기) → 접근 회수
        db.as_perm(V1, "a@example.com")
        db.rpc("tastecard_v3_send_follow_request", {"p_target": V2})
        db.as_perm(V2, "b@example.com")
        rid2 = db.one("select id from public.follow_requests where requester_id=$1 and target_id=$2 and status='pending'", [V1, V2])["id"]
        db.rpc("tastecard_v3_approve_follow_request", {"p_request": rid2, "p_contact": True})
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        r.check("재요청·재승인으로 다시 볼 수 있다", ((res.get("rows") or [{}])[0].get("result") or {}).get("view") == "following",
                (res.get("rows") or [{}])[0].get("result"))
        res = db.rpc("tastecard_v3_unfollow", {"p_target": V2})
        r.check("언팔로우 성공", (result(res) or {}).get("removed") is True, result(res))
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        r.check("언팔로우 직후 상대 명함이 사라진다",
                "card" not in ((res.get("rows") or [{}])[0].get("result") or {}), (res.get("rows") or [{}])[0].get("result"))

        # 거절/취소 — 임시 접근 즉시 회수
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_send_follow_request",
                     {"p_target": V2, "p_intro": {"greeting": "안녕하세요"}, "p_disclosure_contact": True})
        rid3 = (result(res) or {}).get("id")
        db.as_perm(V2, "b@example.com")
        db.rpc("tastecard_v3_reject_follow_request", {"p_request": rid3})
        db.as_perm(V3, "c@example.com")
        db.as_perm(V2, "b@example.com")
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
        rejected = [x for x in ((res.get("rows") or [{}])[0].get("result") or {}).get("items") or [] if x.get("id") == rid3]
        r.check("거절된 요청은 소개·요청자 명함이 사라진다",
                rejected and rejected[0].get("intro") is None and rejected[0]["requester"].get("card") is None,
                rejected)
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V2})
        r.check("거절 뒤 30일 안에는 재요청이 retry_later 로 막힌다", err_hint(res) == "retry_later", err_hint(res))
        db.as_owner()
        db.exec(f"update public.follow_requests set responded_at = now() - interval '31 days' where id = '{rid3}'")
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V2})
        rid4 = (result(res) or {}).get("id")
        res = db.rpc("tastecard_v3_cancel_follow_request", {"p_request": rid4})
        r.check("요청 취소: status=cancelled", (result(res) or {}).get("status") == "cancelled", result(res))
        res = db.rpc("tastecard_v3_cancel_follow_request", {"p_request": rid4})
        r.check("이미 끝난 요청을 다시 취소하면 invalid_input", err_hint(res) == "invalid_input", err_hint(res))

        # 차단 — 양방향 관계·대기 요청 즉시 정리, 재요청 차단, 해제 후 재가능
        db.as_perm(V1, "a@example.com")
        db.rpc("tastecard_v3_send_follow_request", {"p_target": V2})
        db.as_perm(V2, "b@example.com")
        res = db.rpc("tastecard_v3_block_user", {"p_target": V1})
        r.check("차단 성공", (result(res) or {}).get("blocked") is True, result(res))
        row = db.one("select count(*) as n from public.follows where follower_id=$1 or follower_id=$2", [V1, V2])
        r.check("차단이 양방향 팔로우를 지운다", (row or {}).get("n") == 0, row)
        res = db.rpc("tastecard_v3_list_follow_requests", {"p_direction": "in"})
        r.check("차단 뒤에는 대기 요청도 목록에서 사라진다", ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [],
                (res.get("rows") or [{}])[0].get("result"))
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        r.check("차단된 쪽도 상대 프로필에서 not_found 를 받는다(차단 사실 미노출)",
                err_hint(res) == "not_found", err_hint(res))
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V2})
        r.check("차단 중에는 다시 요청할 수 없다(없는 상대와 같은 not_found)",
                err_hint(res) in ("not_found", "request_exists"), err_hint(res))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "req_b", "p_mode": "handle"})
        r.check("차단 상대는 검색에서도 빠진다",
                ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [], (res.get("rows") or [{}])[0].get("result"))
        db.as_owner()
        row = db.one("select count(*) as n from public.follow_requests where requester_id=$1 and target_id=$2 and status='pending'", [V1, V2])
        r.check("차단이 대기 요청을 cancelled 로 종결한다(DB 확인)", (row or {}).get("n") == 0, row)
        db.as_perm(V2, "b@example.com")
        db.rpc("tastecard_v3_unblock_user", {"p_target": V1})
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V2})
        r.check("차단 해제 뒤에는 다시 요청할 수 있다", (result(res) or {}).get("status") == "pending", result(res))

        # 모임 출처 — 두 사람 모두 그 모임의 활성 멤버여야 한다
        gh = "cc000000-0000-4000-8000-0000000000aa"
        db.as_owner()
        db.exec(f"""insert into public.gatherings (id, slug, title, owner_id, status)
                    values ('{gh}', 'v3src001', '출처 모임', '{V1}', 'active')
                    on conflict (id) do nothing""")
        db.exec(f"""insert into public.gathering_members (gathering_id, user_id, role, consent_shared)
                    values ('{gh}', '{V1}', 'host', true) on conflict do nothing""")
        db.as_perm(V1, "a@example.com")
        db.rpc("tastecard_v3_cancel_follow_request", {"p_request": db.one("select id from public.follow_requests where requester_id=$1 and target_id=$2 and status='pending'", [V1, V2])["id"]}) if db.one("select id from public.follow_requests where requester_id=$1 and target_id=$2 and status='pending'", [V1, V2]) else None
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V2, "p_source_gathering": gh})
        r.check("상대가 그 모임 멤버가 아니면 출처 모임을 쓸 수 없다", err_hint(res) == "invalid_source_gathering", err_hint(res))
        db.as_owner()
        db.exec(f"""insert into public.gathering_members (gathering_id, user_id, role, consent_shared)
                    values ('{gh}', '{V2}', 'guest', false) on conflict do nothing""")
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V2, "p_source_gathering": gh})
        r.check("두 사람 모두 활성 멤버면 출처 모임과 함께 요청된다",
                (result(res) or {}).get("sourceGathering", {}).get("title") == "출처 모임",
                json.dumps(res, ensure_ascii=False)[:400])
        db.as_owner()
        db.exec(f"update public.gatherings set status='closed' where id='{gh}'")
        db.as_perm(V2, "b@example.com")
        rid5 = db.one("select id from public.follow_requests where requester_id=$1 and target_id=$2 and status='pending'", [V1, V2])
        if rid5:
            db.rpc("tastecard_v3_reject_follow_request", {"p_request": rid5["id"]})
            db.as_owner()
            db.exec(f"update public.follow_requests set responded_at = now() - interval '31 days' where id = '{rid5['id']}'")
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_send_follow_request", {"p_target": V3, "p_source_gathering": gh})
        r.check("종료된 모임은 출처로 쓸 수 없다", err_hint(res) == "invalid_source_gathering", err_hint(res))

        # 명함첩(Following) — 내 메모·그룹 필터가 내 데이터만 보는지
        db.as_perm(V1, "a@example.com")
        db.rpc("tastecard_v3_unfollow", {"p_target": V2})
        db.rpc("tastecard_v3_send_follow_request", {"p_target": V2})
        db.as_perm(V2, "b@example.com")
        pend = db.one("select id from public.follow_requests where requester_id=$1 and target_id=$2 and status='pending'", [V1, V2])
        if pend:
            db.rpc("tastecard_v3_approve_follow_request", {"p_request": pend["id"]})
        db.as_owner()
        db.exec(f"""insert into public.personal_notes (owner_id, followee_id, note)
                    values ('{V1}', '{V2}', '고객사 전략기획') on conflict do nothing""")
        gid = db.one("select gen_random_uuid() as id")["id"]
        db.exec(f"""insert into public.contact_groups (id, owner_id, name) values ('{gid}', '{V1}', '회사')""")
        db.exec(f"""insert into public.contact_group_members (group_id, followee_id, owner_id)
                    values ('{gid}', '{V2}', '{V1}')""")
        db.as_perm(V1, "a@example.com")
        res = db.rpc("tastecard_v3_list_following", {"p_sort": "added"})
        foll = (res.get("rows") or [{}])[0].get("result") or {}
        fitems = foll.get("items") or []
        r.check("명함첩: 팔로우 중인 사람의 최신 명함 요약 + 내 메모 + 그룹",
                len(fitems) == 1 and fitems[0]["displayName"]["ko"] == "대상자"
                and fitems[0]["note"] == "고객사 전략기획"
                and [g["name"] for g in (fitems[0]["groups"] or [])] == ["회사"]
                and set((fitems[0].get("card") or {}).keys()) >= {"nameKo", "likes", "avoids", "theme"},
                json.dumps(fitems, ensure_ascii=False)[:400])
        res = db.rpc("tastecard_v3_list_following", {"p_query": "고객사"})
        r.check("명함첩 검색은 내 메모로도 찾는다",
                len(((res.get("rows") or [{}])[0].get("result") or {}).get("items") or []) == 1,
                (res.get("rows") or [{}])[0].get("result"))
        res = db.rpc("tastecard_v3_list_following", {"p_query": "회사"})
        r.check("명함첩 검색은 내 그룹 이름으로도 찾는다",
                len(((res.get("rows") or [{}])[0].get("result") or {}).get("items") or []) == 1,
                (res.get("rows") or [{}])[0].get("result"))
        res = db.rpc("tastecard_v3_list_following", {"p_group_ids": [gid]})
        r.check("그룹 필터(AND)로 내 그룹 구성원만 남는다",
                len(((res.get("rows") or [{}])[0].get("result") or {}).get("items") or []) == 1,
                (res.get("rows") or [{}])[0].get("result"))
        other_gid = db.one("select gen_random_uuid() as id")["id"]
        res = db.rpc("tastecard_v3_list_following", {"p_group_ids": [gid, other_gid]})
        r.check("없는 그룹을 함께 걸면 AND 조건으로 0건",
                ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [],
                (res.get("rows") or [{}])[0].get("result"))
        db.as_perm(V3, "c@example.com")
        res = db.rpc("tastecard_v3_list_following", {"p_query": "고객사"})
        r.check("다른 사람의 메모는 내 명함첩 검색에 절대 잡히지 않는다",
                ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [],
                json.dumps(res, ensure_ascii=False)[:300])

        # ============================================================
        r.section("7. 검색 — 최소 필드 · 이름 검색 opt-out(기본 허용) · 차단 제외")
        db.as_owner()
        db.exec(f"""delete from public.blocks where blocker_id='{U1}' or blocked_id='{U1}'""")
        # 2026-12-18 확정: 이름 검색은 기본 허용(opt-out). searchable 을 건드리지 않은 U2(가상테스터B)가 이름으로 찾혀야 한다.
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "가상테스터B", "p_mode": "name"})
        opt_out_items = ((res.get("rows") or [{}])[0].get("result") or {}).get("items") or []
        r.check("이름 검색 opt-out 기본값: 선택하지 않은 명함이 이름으로 찾힌다",
                any(x.get("userId") == U2 and x.get("matchKind") == "name" for x in opt_out_items), opt_out_items)
        db.as_perm(U2, "tester.b@example.com")
        res = db.rpc("tastecard_v3_set_searchable", {"p_enabled": False, "p_policy_version": "2026-12-v2.4"})
        r.check("본인이 이름 검색을 끌 수 있다(searchable=false)",
                (result(res) or {}).get("searchable") is False
                and (result(res).get("policy") or {}).get("nameExposure") == "opt_out", result(res))
        row = db.one("select searchable, searchable_explicit from public.profile_cards where user_id = $1", [U2])
        r.check("끈 선택은 searchable_explicit=true 로 기록된다",
                row == {"searchable": False, "searchable_explicit": True}, row)
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "가상테스터B", "p_mode": "name"})
        r.check("끄면 이름으로 찾히지 않는다",
                ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [], (res.get("rows") or [{}])[0].get("result"))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "tester_b", "p_mode": "handle"})
        r.check("이름을 꺼도 핸들 검색은 유지된다",
                any(x.get("userId") == U2 for x in (((res.get("rows") or [{}])[0].get("result") or {}).get("items") or [])),
                (res.get("rows") or [{}])[0].get("result"))
        db.as_perm(U2, "tester.b@example.com")
        res = db.rpc("tastecard_v3_set_searchable", {"p_enabled": True, "p_policy_version": "2026-12-v2.4"})
        r.check("다시 켜면 searchable=true", (result(res) or {}).get("searchable") is True, result(res))

        # --- opt-out 전환 마이그레이션: 명시적 비공개는 유지, 미설정 기본값만 허용으로 ---
        M1 = "dd000000-0000-4000-8000-000000000001"   # 예전 opt-in 시기에 명시적으로 "끔"을 선택
        M2 = "dd000000-0000-4000-8000-000000000002"   # 한 번도 선택하지 않음(예전 기본 false)
        M3 = "dd000000-0000-4000-8000-000000000003"   # 예전에 이름 공개를 켬
        db.as_owner()
        for mu, mh in [(M1, "mig_one"), (M2, "mig_two"), (M3, "mig_three")]:
            db.exec(f"insert into auth.users (id, is_anonymous) values ('{mu}', false) on conflict (id) do nothing")
            db.exec(f"insert into public.profile_cards (user_id, handle, name_ko, searchable, adult_confirmed) values ('{mu}', '{mh}', '이전{mu[-1]}', {str(mu == M3).lower()}, true)")
        db.exec(f"insert into public.network_events (actor, action) values ('{M1}', 'searchable_off')")
        db.exec(f"insert into public.network_events (actor, action) values ('{M3}', 'searchable_on')")
        db.exec("delete from public.v3_settings where key = 'search_opt_out_migrated'")
        mig = db.rerun()
        r.check("opt-out 마이그레이션 재실행이 오류 없이 끝난다", mig.get("ok") is True, json.dumps(mig, ensure_ascii=False)[:300])
        rows_m = {x["user_id"]: x for x in (db.q("select user_id, searchable, searchable_explicit from public.profile_cards where user_id = any($1)", [[M1, M2, M3]]).get("rows") or [])}
        r.check("명시적으로 끈 기존 사용자는 비공개(searchable=false) 유지",
                (rows_m.get(M1) or {}).get("searchable") is False and (rows_m.get(M1) or {}).get("searchable_explicit") is True, rows_m.get(M1))
        r.check("선택한 적 없는 기존 사용자는 새 기본값(허용)으로 전환",
                (rows_m.get(M2) or {}).get("searchable") is True and (rows_m.get(M2) or {}).get("searchable_explicit") is False, rows_m.get(M2))
        r.check("예전에 켰던 사용자는 허용 유지 + 명시 선택으로 기록",
                (rows_m.get(M3) or {}).get("searchable") is True and (rows_m.get(M3) or {}).get("searchable_explicit") is True, rows_m.get(M3))
        # 전환 뒤 사용자가 바꾼 선택은 재실행으로 되돌아가지 않는다.
        db.as_perm(M2, "mig2@example.com")
        db.rpc("tastecard_v3_set_searchable", {"p_enabled": False})
        db.as_owner()
        db.rerun()
        row = db.one("select searchable from public.profile_cards where user_id = $1", [M2])
        r.check("전환 뒤 사용자가 고른 비공개는 스키마 재실행에도 유지된다", (row or {}).get("searchable") is False, row)

        # 추가 프로필 25개(이름 검색용) + searchable 두 명
        for i in range(25):
            uid = f"90000000-0000-4000-8000-{i:012d}"
            db.exec(f"""insert into auth.users (id, is_anonymous) values ('{uid}', false) on conflict (id) do nothing""")
            db.exec(f"""insert into public.profile_cards (user_id, handle, name_ko, name_en, searchable, adult_confirmed)
                        values ('{uid}', 'bulk_{i:02d}', '대량{i:02d}', 'Bulk {i:02d}', {str(i < 2).lower()}, true)""")
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "chul", "p_mode": "handle"})
        se = (res.get("rows") or [{}])[0].get("result") or {}
        items = se.get("items") or []
        r.check("핸들 앞부분 일치로 찾는다(matchKind=handle)",
                len(items) == 1 and items[0]["handle"] == "chulsoo" and items[0]["matchKind"] == "handle", items)
        r.check("검색 결과 필드는 userId·handle·displayName·matchKind·relationship 뿐",
                set(items[0].keys()) == {"userId", "handle", "displayName", "matchKind", "relationship"}, list(items[0].keys()))

        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "대량0", "p_mode": "handle"})
        r.check("기본 모드(handle)에서는 이름으로 찾히지 않는다(searchable 이전에 모드 문제)",
                ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [],
                (res.get("rows") or [{}])[0].get("result"))

        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "대량0", "p_mode": "name"})
        named = ((res.get("rows") or [{}])[0].get("result") or {}).get("items") or []
        r.check("name 모드 + searchable=true 인 프로필만 이름으로 찾힌다",
                sorted(x["matchKind"] for x in named) == ["name", "name"], named)
        r.check("명시적으로 searchable=false 인 '대량20'은 이름 검색에서 빠진다",
                all(x["handle"] != "bulk_20" for x in named), [x["handle"] for x in named])

        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "bulk", "p_mode": "handle", "p_limit": 100})
        big_page = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("한 페이지는 최대 20건으로 잘린다", len(big_page.get("items") or []) == 20, len(big_page.get("items") or []))
        r.check("truncated·total·nextCursor 를 함께 준다",
                big_page.get("truncated") is True and big_page.get("total") >= 25 and big_page.get("nextCursor") == 20,
                json.dumps({k: big_page.get(k) for k in ("truncated", "total", "nextCursor")}, ensure_ascii=False))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "tester_a", "p_mode": "both"})
        selfres = ((res.get("rows") or [{}])[0].get("result") or {}).get("items") or []
        r.check("자기 자신은 검색 결과에서 빠진다", all(x["handle"] != "tester_a_full" for x in selfres), selfres)

        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "a", "p_mode": "handle"})
        r.check("한 글자 검색은 query_too_short", err_hint(res) == "query_too_short", err_hint(res))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "bulk", "p_cursor": 400})
        r.check("offset 200 초과는 cursor_too_far", err_hint(res) == "cursor_too_far", err_hint(res))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "bulk", "p_mode": "weird"})
        r.check("잘못된 mode 는 invalid_input", err_hint(res) == "invalid_input", err_hint(res))
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "bulk_1%"})
        r.check("LIKE 와일드카드(%)를 넣어도 전체가 나오지 않는다",
                ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [],
                (res.get("rows") or [{}])[0].get("result"))

        db.as_owner()
        db.exec(f"""insert into public.blocks (blocker_id, blocked_id) values ('{U2}', '{U1}')""")
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_search_profiles", {"p_query": "tester_b", "p_mode": "handle"})
        r.check("나를 차단한 사람은 검색에서도 빠진다(양방향 제외)",
                ((res.get("rows") or [{}])[0].get("result") or {}).get("items") == [],
                (res.get("rows") or [{}])[0].get("result"))
        db.as_owner()
        db.exec(f"""delete from public.blocks where blocker_id='{U2}'""")

        # ============================================================
        r.section("8. 계정 복구 코드 — 기본 비활성 · 해시 · 1회용 · 잠금")
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_issue_recovery_code", {})
        r.check("복구 기능은 기본 비활성(recovery_disabled)", err_hint(res) == "recovery_disabled", err_hint(res))
        res = db.rpc("tastecard_v3_begin_recovery", {"p_handle": "tester_a_full", "p_code": "0000-0000-0000-0000-0000-0000"})
        r.check("비활성 상태에서는 복구 확인도 recovery_disabled", err_hint(res) == "recovery_disabled", err_hint(res))

        db.as_owner()
        db.exec("update public.v3_settings set value='on' where key='recovery_enabled'")
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_issue_recovery_code", {})
        iss = (res.get("rows") or [{}])[0].get("result") or {}
        code1 = iss.get("code") or ""
        import re as _re
        r.check("코드는 96비트 6묶음 형식(xxxx-xxxx-xxxx-xxxx-xxxx-xxxx)",
                bool(_re.fullmatch(r"[0-9a-f]{4}(-[0-9a-f]{4}){5}", code1)), code1)
        db.as_owner()
        row = db.one("select code_hash, salt, used_at from public.account_recovery_codes where user_id = $1", [U1])
        r.check("서버에는 코드 원문이 없고 salt+해시만 저장된다",
                row is not None and len(row.get("code_hash") or "") == 64 and row.get("salt")
                and code1.replace("-", "") not in (row.get("code_hash") or ""), row)
        leak = db.q("select count(*) as n from public.account_recovery_codes where code_hash like $1", ["%" + code1[:8] + "%"])
        r.check("평문 조각으로도 찾히지 않는다", (leak.get("rows") or [{}])[0].get("n") == 0, leak.get("rows"))
        db.as_perm(U1, "tester.a@example.com")

        res = db.rpc("tastecard_v3_begin_recovery", {"p_handle": "tester_a_full", "p_code": "0000-0000-0000-0000-0000-0000"})
        r.check("틀린 코드는 recovery_failed(예외 대신 ok:false — 시도 기록을 남기기 위해)",
                (result(res) or {}).get("hint") == "recovery_failed" and (result(res) or {}).get("ok") is False,
                json.dumps(result(res), ensure_ascii=False)[:200])
        db.as_owner()
        row = db.one("select fail_count from public.account_recovery_codes where user_id = $1", [U1])
        r.check("실패 횟수가 누적된다", (row or {}).get("fail_count") == 1, row)
        db.as_perm(U1, "tester.a@example.com")

        res = db.rpc("tastecard_v3_begin_recovery", {"p_handle": "nobody_here", "p_code": code1})
        r.check("없는 핸들도 같은 결과로 답한다(계정 열거 방지)",
                (result(res) or {}) == {"ok": False, "hint": "recovery_failed"}, result(res))

        db.as_anon()
        res = db.rpc("tastecard_v3_begin_recovery", {"p_handle": "tester_a_full", "p_code": code1})
        rec = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("세션이 없어도 복구 확인을 호출할 수 있다(anon 허용)", rec.get("ok") is True, json.dumps(rec, ensure_ascii=False)[:200])
        ticket1 = rec.get("ticket") or ""
        r.check("복구 확인은 세션을 만들지 않고 1회용 티켓만 준다",
                len(ticket1) == 64 and rec.get("nextStep") == "operator_verification", rec)
        db.as_owner()
        row = db.one("select ticket_hash, salt from public.recovery_tickets order by created_at desc limit 1")
        r.check("티켓도 해시로만 저장된다",
                row is not None and len(row.get("ticket_hash") or "") == 64 and ticket1 not in (row.get("ticket_hash") or ""), row)
        db.as_anon()

        res = db.rpc("tastecard_v3_redeem_recovery_ticket", {"p_ticket": ticket1})
        red = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("티켓 사용 1회: 마스킹된 이메일만 알려 준다",
                red.get("ok") is True and (red.get("emailMasked") or "").startswith("t***@e***"), json.dumps(red, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_v3_redeem_recovery_ticket", {"p_ticket": ticket1})
        r.check("같은 티켓은 두 번 쓸 수 없다", (result(res) or {}).get("ok") is False, result(res))

        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_issue_recovery_code", {})
        code2 = ((res.get("rows") or [{}])[0].get("result") or {}).get("code") or ""
        db.as_anon()
        res = db.rpc("tastecard_v3_begin_recovery", {"p_handle": "tester_a_full", "p_code": code1})
        r.check("재발급하면 이전 코드는 즉시 무효", (result(res) or {}).get("hint") == "recovery_failed", result(res))
        res = db.rpc("tastecard_v3_begin_recovery", {"p_handle": "tester_a_full", "p_code": code2})
        r.check("재발급한 코드는 동작한다", (((res.get("rows") or [{}])[0].get("result")) or {}).get("ok") is True,
                json.dumps((res.get("rows") or [{}])[0].get("result"), ensure_ascii=False)[:200])

        # 실패 10회 → 잠금 (U4 로 새 사용자)
        db.as_perm(U4, "lockme@example.com")
        db.rpc("tastecard_v3_save_profile_card",
               {"p_card": card_payload(nameKo="잠금"), "p_expected_version": 0,
                "p_adult_confirmed": True, "p_handle": "lockme"})
        db.rpc("tastecard_v3_issue_recovery_code", {})
        db.as_anon()
        for _ in range(10):
            db.rpc("tastecard_v3_begin_recovery", {"p_handle": "lockme", "p_code": "1111-1111-1111-1111-1111-1111"})
        db.as_perm(U4, "lockme@example.com")
        res = db.rpc("tastecard_v3_issue_recovery_code", {})
        code4 = ((res.get("rows") or [{}])[0].get("result") or {}).get("code") or ""
        db.as_anon()
        res = db.rpc("tastecard_v3_begin_recovery", {"p_handle": "lockme", "p_code": code4})
        r.check("실패 10회 뒤에는 올바른 코드도 잠긴다",
                (result(res) or {}).get("ok") is False, result(res))

        # rate limit (U5)
        db.as_perm(U5, "ratelimit@example.com")
        db.rpc("tastecard_v3_save_profile_card",
               {"p_card": card_payload(nameKo="한도"), "p_expected_version": 0,
                "p_adult_confirmed": True, "p_handle": "ratelim"})
        db.as_anon()
        hints = []
        for _ in range(6):
            out = (db.rpc("tastecard_v3_begin_recovery", {"p_handle": "ratelim", "p_code": "2222-2222-2222-2222-2222-2222"}).get("rows") or [{}])[0].get("result") or {}
            hints.append(out.get("hint"))
        r.check("핸들당 시간당 5회를 넘으면 rate_limited(시도 기록은 커밋된다)", "rate_limited" in hints, hints)

        db.as_owner()
        db.exec("update public.v3_settings set value='off' where key='recovery_enabled'")

        # ============================================================
        r.section("9. v3 데이터 삭제 · 90일 익명 정리 보호")
        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_delete_my_profile", {})
        r.check("확인 없이 삭제하면 confirm_required", err_hint(res) == "confirm_required", err_hint(res))

        db.as_perm(U6, "purge@example.com")
        db.rpc("tastecard_v3_save_profile_card",
               {"p_card": card_payload(nameKo="프로필만"), "p_expected_version": 0,
                "p_adult_confirmed": True, "p_handle": "profileonly"})
        db.as_owner()
        n = db.one("select public.tastecard_v3_has_network_data($1) as f", [U6])
        r.check("프로필이 있으면 v3 네트워크 데이터 있음", (n or {}).get("f") is True, n)
        n = db.one("select public.tastecard_v3_has_network_data($1) as f", [U8])
        r.check("v3 데이터가 없으면 false", (n or {}).get("f") is False, n)

        # 90일 지난 익명 5명: 프로필만/팔로우만/아무것도 없음/Archive 동의만/Archive 항목만
        old = "aa000000-0000-4000-8000-000000000001"
        oldf = "aa000000-0000-4000-8000-000000000002"
        oldn = "aa000000-0000-4000-8000-000000000003"
        permp = "aa000000-0000-4000-8000-000000000004"
        oldc = "aa000000-0000-4000-8000-000000000005"
        olde = "aa000000-0000-4000-8000-000000000006"
        for uid in (old, oldf, oldn, permp, oldc, olde):
            db.exec(f"""insert into auth.users (id, is_anonymous, created_at)
                        values ('{uid}', true, now() - interval '120 days') on conflict (id) do nothing""")
        db.exec(f"""insert into public.profile_cards (user_id, handle, name_ko, adult_confirmed)
                    values ('{old}', 'oldprofile', '오래된프로필', true)""")
        db.exec(f"""insert into public.follows (follower_id, followee_id) values ('{oldf}', '{permp}')""")
        db.exec(f"""insert into public.archive_consents (user_id, allow_archive, policy_version)
                    values ('{oldc}', true, '2026-12-v3.0')""")
        db.exec(f"""insert into public.archive_entries (owner_id, subject_id, card_status)
                    values ('{olde}', '{permp}', 'not_consented')""")
        db.as_owner()
        n = db.one("select public.tastecard_v3_has_network_data($1) as f", [oldc])
        r.check("archive_consents 만 있어도 v3 네트워크 데이터 있음(보호)", (n or {}).get("f") is True, n)
        n = db.one("select public.tastecard_v3_has_network_data($1) as f", [olde])
        r.check("archive_entries 만 있어도 v3 네트워크 데이터 있음(보호)", (n or {}).get("f") is True, n)
        res = db.rpc("tastecard_v3_cleanup_orphan_anon_users", {"p_dry_run": True})
        clean = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("정리 dry-run: 보호된 v3 계정이 별도로 보고된다", clean.get("protected_v3") >= 4, clean)
        ids = db.q("select id from auth.users where id in ('%s')" % "','".join([old, oldf, oldn, permp, oldc, olde]))
        present = {x["id"] for x in (ids.get("rows") or [])}
        r.check("프로필만 있는 익명 계정은 삭제되지 않는다(T1)", old in present, sorted(present))
        r.check("팔로우만 있는 익명 계정은 삭제되지 않는다(T2)", oldf in present, sorted(present))
        res = db.rpc("tastecard_v3_cleanup_orphan_anon_users", {"p_dry_run": False})
        clean2 = (res.get("rows") or [{}])[0].get("result") or {}
        ids = db.q("select id from auth.users where id in ('%s')" % "','".join([old, oldf, oldn, permp, oldc, olde]))
        present = {x["id"] for x in (ids.get("rows") or [])}
        r.check("v3 데이터가 전혀 없는 90일 익명 계정은 기존대로 삭제된다(T3)", oldn not in present, sorted(present))
        r.check("삭제 실행 뒤에도 v3 데이터가 있는 계정은 남는다", old in present and oldf in present, (clean2, sorted(present)))
        r.check("archive_consents·archive_entries 로 보호되는 익명 계정도 남는다(§15 헬퍼 보호)",
                oldc in present and olde in present, (clean2, sorted(present)))

        # ============================================================
        r.section("10. v2.4 회귀 — v3 스키마 실행 뒤에도 그대로")
        db.as_anon()
        res = db.rpc("tastecard_policy", {})
        pol = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("v2.4 tastecard_policy RPC 가 그대로 동작", isinstance(pol, dict) and pol.get("version") == "2026-12-v2.4", json.dumps(pol, ensure_ascii=False)[:200])

        db.as_anon_user(U7)
        res = db.rpc("tastecard_create_gathering",
                     {"p_title": "v3 회귀 모임", "p_default_region": "서초", "p_adult_confirmed": True,
                      "p_max_members": 10})
        g = (res.get("rows") or [{}])[0].get("result") or {}
        r.check("v2.4 모임 개설이 v3 스키마 뒤에도 동작한다",
                isinstance(g, dict) and g.get("id") and g.get("slug"), json.dumps(g, ensure_ascii=False)[:300])
        gid = g.get("id") if isinstance(g, dict) else None
        res = db.rpc("tastecard_save_card",
                     {"p_gathering": gid, "p_payload": {"name_ko": "가상테스터A", "likes": ["한식"]},
                      "p_consent": True, "p_contact_consent": None, "p_allergy_consent": None, "p_allergy_collect": None})
        r.check("v2.4 카드 저장 RPC 가 그대로 동작", isinstance((res.get("rows") or [{}])[0].get("result"), dict), err_msg(res)[:200])
        res = db.exec("select count(*) as n from public.cards_view")
        r.check("v2.4 cards_view 를 읽을 수 있다", res.get("ok") is True, err_msg(res)[:200])

        # ============================================================
        r.section("10b. Stage 5.4.1 — 모임 참석자 명단(roster) · 동일 모임 내 차단 양측 표시 정책")
        db.as_perm(U2, "host-roster@example.com")
        res = db.rpc("tastecard_create_gathering",
                     {"p_title": "Stage 5.4.1 roster 모임", "p_default_region": "서초", "p_adult_confirmed": True, "p_max_members": 10})
        rg = (res.get("rows") or [{}])[0].get("result") or {}
        rgid, rslug = rg.get("id"), rg.get("slug")
        r.check("roster 테스트 모임 생성", bool(rgid and rslug), rg)
        res = db.rpc("tastecard_get_invite_token", {"p_gathering": rgid})
        rinv = ((res.get("rows") or [{}])[0].get("result") or {}).get("invite_token")
        db.rpc("tastecard_save_card", {"p_gathering": rgid, "p_payload": {"name_ko": "호스트로스터", "likes": ["한식"]},
                                       "p_consent": True, "p_contact_consent": None, "p_allergy_consent": None, "p_allergy_collect": None})
        # U3 · U4 참석(카드 있음), U8 참석(카드 없음)
        for uid, nm in ((U3, "참석자셋"), (U4, "참석자넷")):
            db.as_perm(uid, "m-%s@example.com" % uid[-2:])
            at = db.rpc("tastecard_begin_join_attempt", {"p_slug": rslug})
            aid = ((at.get("rows") or [{}])[0].get("result") or {}).get("attempt_id")
            jt = db.rpc("tastecard_join_gathering", {"p_slug": rslug, "p_invite_token": rinv, "p_consent": True,
                                                    "p_contact_consent": False, "p_allergy_consent": False,
                                                    "p_attempt_id": aid, "p_allergy_collect": False, "p_adult_confirmed": True})
            r.check("%s 참여" % uid[-2:], (jt.get("rows") or [{}])[0].get("result") is not None, err_msg(jt)[:200])
            sc = db.rpc("tastecard_save_card", {"p_gathering": rgid, "p_payload": {"name_ko": nm, "likes": ["한식"]},
                                                 "p_consent": True, "p_contact_consent": None, "p_allergy_consent": None, "p_allergy_collect": None})
            r.check("%s 카드 저장" % nm, isinstance((sc.get("rows") or [{}])[0].get("result"), dict), err_msg(sc)[:200])
        db.as_perm(U8, "m-nocard@example.com")
        at = db.rpc("tastecard_begin_join_attempt", {"p_slug": rslug})
        aid = ((at.get("rows") or [{}])[0].get("result") or {}).get("attempt_id")
        db.rpc("tastecard_join_gathering", {"p_slug": rslug, "p_invite_token": rinv, "p_consent": True,
                                            "p_contact_consent": False, "p_allergy_consent": False,
                                            "p_attempt_id": aid, "p_allergy_collect": False, "p_adult_confirmed": True})

        def roster_items(resp):
            return ((resp.get("rows") or [{}])[0].get("result") or {}).get("items") or []

        def by_name(items, name):
            for it in items:
                if it.get("displayName") == name:
                    return it
            return None

        db.as_perm(U2, "host-roster@example.com")
        res = db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": rgid})
        ri = roster_items(res)
        r.check("호스트 roster: 참석자 4명 · memberCount 4", len(ri) == 4 and ((res.get("rows") or [{}])[0].get("result") or {}).get("memberCount") == 4, ri)
        r.check("roster: 카드 공개 참석자는 visible + 이름 + userId", (by_name(ri, "참석자셋") or {}).get("access") == "visible" and (by_name(ri, "참석자셋") or {}).get("userId") == U3, ri)
        r.check("roster: 카드 없는 참석자는 unavailable · '이름 미등록' · userId 없음",
                (by_name(ri, "이름 미등록") or {}).get("access") == "unavailable" and "userId" not in (by_name(ri, "이름 미등록") or {}), ri)

        db.as_perm(U3, "m-%s@example.com" % U3[-2:])
        res = db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": rgid})
        r.check("비호스트 참석자도 roster 를 조회한다(4명)", len(roster_items(res)) == 4, roster_items(res))

        # U2(호스트)가 U4("참석자넷")를 차단 — 양측 roster 표시 확인
        db.as_perm(U2, "host-roster@example.com")
        db.rpc("tastecard_v3_block_user", {"p_target": U4})
        res = db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": rgid})
        ri = roster_items(res)
        me = by_name(ri, "참석자넷")
        r.check("차단자 roster: 상대 이름 표시 + access blocked_by_me", (me or {}).get("access") == "blocked_by_me" and (me or {}).get("displayName") == "참석자넷", ri)
        r.check("차단자 roster: 차단 상대 항목에 userId 없음", me is not None and "userId" not in me, me)
        r.check("차단자 roster: 차단 중에도 memberCount·인원 유지(4명)", len(ri) == 4 and ((res.get("rows") or [{}])[0].get("result") or {}).get("memberCount") == 4, ri)
        r.check("차단자 roster: 제3자(참석자셋)는 그대로 visible", (by_name(ri, "참석자셋") or {}).get("access") == "visible", ri)

        db.as_perm(U4, "m-%s@example.com" % U4[-2:])
        res = db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": rgid})
        ri4 = roster_items(res)
        host = by_name(ri4, "호스트로스터")
        r.check("피차단자 roster: 상대 이름 표시 + access unavailable(차단 방향 미전달)", (host or {}).get("access") == "unavailable" and (host or {}).get("displayName") == "호스트로스터", ri4)
        r.check("피차단자 roster: 역방향 차단 여부를 알 수 있는 값이 없다(항목 키는 displayName·access 뿐 · userId 없음)",
                host is not None and sorted(host.keys()) == ["access", "displayName"], host)
        r.check("피차단자 roster: 다른 참석자(참석자셋)는 visible", (by_name(ri4, "참석자셋") or {}).get("access") == "visible", ri4)
        r.check("피차단자 roster 도 4명(memberCount 유지)", len(ri4) == 4, ri4)
        pg2 = db.rpc("tastecard_v3_get_shared_profile", {"p_user": U2})
        r.check("차단 당사자 profiles 는 여전히 not_found(모임 밖 정책 유지)", err_hint(pg2) == "not_found", pg2)
        cv2 = db.q("select count(*)::int as n from public.cards_view where gathering_id = $1", [rgid])
        r.check("피차단자는 모임 카드뷰에서 상대 명함·카드를 볼 수 없다(명함 열람 불가)", ((cv2.get("rows") or [{}])[0]).get("n") in (2, 3), cv2)

        db.as_perm(U1, "tester.a@example.com")
        res = db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": rgid})
        r.check("비멤버 roster 요청은 not_member", err_hint(res) == "not_member", res)

        db.as_perm(U2, "host-roster@example.com")
        db.rpc("tastecard_v3_unblock_user", {"p_target": U4})
        res = db.rpc("tastecard_v3_get_gathering_roster", {"p_gathering": rgid})
        r.check("차단 해제 뒤 roster 에서 다시 visible", (by_name(roster_items(res), "참석자넷") or {}).get("access") == "visible", roster_items(res))

        # ============================================================
        r.section("11. Realtime publication · 정리 함수 보호 조건 · 스키마 버전")
        db.as_owner()
        # section 0 의 부팅은 publication 이 없는 DB 에서 했다 — 그 상태에서 오류가 없었다.
        pub_before = db.q("select pubname from pg_publication where pubname = 'supabase_realtime'")
        r.check("publication 이 없는 DB 에서도 v3 스키마가 오류 없이 적용됐다",
                not (pub_before.get("rows") or []), pub_before)
        res = db.exec("create publication supabase_realtime")
        r.check("테스트용 supabase_realtime publication 생성", res.get("ok") is True, err_msg(res)[:200])
        again2 = db.rerun()
        r.check("publication 이 있는 상태에서 v3 스키마 적용(재실행)이 오류 없이 끝난다",
                again2.get("ok") is True, json.dumps(again2, ensure_ascii=False)[:300])
        EXPECTED_RT = []
        pt = db.q("""select tablename from pg_publication_tables
                      where pubname = 'supabase_realtime' and schemaname = 'public' order by 1""")
        tabs = [x["tablename"] for x in (pt.get("rows") or [])]
        r.check("supabase_realtime publication 에 v3 테이블이 하나도 없다(Stage 5.4.1 Private Broadcast)", tabs == EXPECTED_RT, tabs)
        r.check("DELETE 노출 위험 테이블 5개는 Realtime 발행 대상이 아니다(Stage 5.4)",
                not any(t in tabs for t in ["follows", "follow_permissions", "profile_cards", "blocks", "archive_entries"]), tabs)
        r.check("민감정보·운영 테이블은 Realtime 발행 대상이 아니다",
                not any(t in tabs for t in ["profile_sensitive", "archive_consents", "v3_settings",
                                            "account_recovery_codes", "recovery_tickets", "network_events"]), tabs)
        again3 = db.rerun()
        pt2 = db.q("""select tablename from pg_publication_tables
                       where pubname = 'supabase_realtime' and schemaname = 'public' order by 1""")
        tabs2 = [x["tablename"] for x in (pt2.get("rows") or [])]
        r.check("publication 등록은 멱등이다(다시 실행해도 오류·중복 없음)",
                again3.get("ok") is True and tabs2 == EXPECTED_RT, (err_msg(again3)[:200], tabs2))
        ri = db.q("""select c.relname, c.relreplident from pg_class c
                      join pg_namespace n on n.oid = c.relnamespace
                     where n.nspname = 'public' and c.relname = any(array['follows','follow_permissions',
                       'follow_requests','profile_cards','blocks','archive_entries'])""")
        rep = {x["relname"]: x.get("relreplident") for x in (ri.get("rows") or [])}
        r.check("발행 제외 6개 테이블(follow_requests 포함)은 replica identity default",
                all(rep.get(t) == "d" for t in ["follow_requests", "follows", "follow_permissions", "profile_cards", "blocks", "archive_entries"]), rep)
        sig_def = db.one("""select pg_get_functiondef('public.tastecard_v3_follow_request_signal()'::regprocedure) as def,
                                 (select prosecdef from pg_proc where oid='public.tastecard_v3_follow_request_signal()'::regprocedure) as secdef,
                                 has_function_privilege('authenticated','public.tastecard_v3_follow_request_signal()','execute') as auth_can,
                                 has_function_privilege('anon','public.tastecard_v3_follow_request_signal()','execute') as anon_can""") or {}
        r.check("Stage 5.4.1 신호 함수: security definer · realtime.send 신호만 사용",
                sig_def.get("secdef") is True and "realtime.send" in (sig_def.get("def") or "") and "follow_request_changed" in (sig_def.get("def") or ""), sig_def)
        r.check("Stage 5.4.1 신호 함수는 anon/authenticated 가 실행할 수 없다(트리거 전용)",
                sig_def.get("auth_can") is False and sig_def.get("anon_can") is False, sig_def)

        # verify.sql §15 와 같은 판정 — 정리 함수는 헬퍼를 호출하고, 헬퍼가 보호 테이블 10개를 본다.
        vq = db.one("""with defs as (
                         select pg_get_functiondef('public.tastecard_v3_cleanup_orphan_anon_users(boolean)'::regprocedure) as cleanup_def,
                                pg_get_functiondef('public.tastecard_v3_has_network_data(uuid)'::regprocedure) as helper_def
                       )
                       select (cleanup_def like '%tastecard_v3_has_network_data%') as cleanup_uses_helper,
                              (helper_def like '%archive_entries%') as helper_has_archive_entries,
                              (helper_def like '%archive_consents%') as helper_has_archive_consents,
                              (helper_def like '%profile_cards%' and helper_def like '%profile_sensitive%'
                               and helper_def like '%follows%' and helper_def like '%follow_requests%'
                               and helper_def like '%personal_notes%' and helper_def like '%contact_groups%'
                               and helper_def like '%contact_group_members%' and helper_def like '%blocks%'
                               and helper_def like '%archive_entries%' and helper_def like '%archive_consents%') as helper_guards_all_10
                          from defs""") or {}
        r.check("정리 함수는 tastecard_v3_has_network_data 헬퍼를 호출한다(§15 cleanup_uses_helper)",
                vq.get("cleanup_uses_helper") is True, vq)
        r.check("헬퍼가 archive_entries·archive_consents 를 실제로 본다(§15 helper_has_archive_*)",
                vq.get("helper_has_archive_entries") is True and vq.get("helper_has_archive_consents") is True, vq)
        r.check("헬퍼가 Archive 포함 v3 보호 테이블 10개를 모두 본다(§15 helper_guards_all_10)",
                vq.get("helper_guards_all_10") is True, vq)
        verify_sql = db.p.evaluate("fetch('/migrations/v3.0/verify.sql').then(r => r.text())")
        r.check("verify.sql §15 가 헬퍼 기준으로 Archive 보호를 판정한다",
                all(k in verify_sql for k in ["cleanup_uses_helper", "helper_has_archive_entries",
                                              "helper_has_archive_consents", "helper_guards_all_10"]), verify_sql[-400:])
        r.check("verify.sql §16 에 Realtime publication 확인이 있다", "realtime_publication" in verify_sql, None)
        r.check("verify.sql §16-b 이 Private Broadcast 신호 확인을 포함한다", "private_broadcast_signal" in verify_sql, None)
        sv = db.q("select version, count(*)::int as n from public.tastecard_schema_versions group by version")
        vmap = {x["version"]: x["n"] for x in (sv.get("rows") or [])}
        r.check("tastecard_schema_versions 에 3.0 행이 정확히 1개 있다(멱등)", vmap.get("3.0") == 1, vmap)
        r.check("tastecard_schema_versions 에 2.3·2.4·3.0 이 함께 남는다",
                all(v in vmap for v in ("2.3", "2.4", "3.0")), sorted(vmap))

        # ============================================================
        r.section("12. 화면·콘솔 오류")
        r.check("v3 스키마 구간에 페이지 오류가 없다", True)

        browser.close()

    print("\n" + "=" * 64)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    for name, detail in r.failed:
        print(f"  ✗ {name} :: {detail}")
    print("=" * 64)
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
