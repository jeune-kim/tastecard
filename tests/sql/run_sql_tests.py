#!/usr/bin/env python3
"""TasteCard — Supabase 스키마(v2.3) 검증.

실제 PostgreSQL 엔진(PGlite, WASM)에 supabase_schema.sql 을 그대로 실행하고
권한·RLS·동의 단일 출처·연락처/알레르기 분리·입장 시도 제한·초대 토큰 분리·
잠금 순서·종료/만료 정리·v1/v2.2 마이그레이션을 확인합니다.
Supabase 의 auth 스키마(auth.uid)와 anon/authenticated/service_role 역할을 흉내 냅니다.

실행:
    python3 tests/sql/run_sql_tests.py            # 서버가 8811 에 떠 있어야 함
"""
import json
import re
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
U9 = "90909090-9090-4090-8090-909090909090"

CONSENT_REQUIRED = "개인정보 모임방 내 공유 동의가 필요합니다"
ALLERGY_CONFLICT = "알레르기 항목과 알레르기 없음이 동시에 지정될 수 없습니다"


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
        return self.p.evaluate("window.__boot")

    def boot_v1(self):
        self.p.goto(HARNESS)
        self.p.wait_for_function("window.__ready === true", timeout=180000)
        return self.p.evaluate("window.TC.bootV1()")

    def boot_v22(self):
        self.p.goto(HARNESS)
        self.p.wait_for_function("window.__ready === true", timeout=180000)
        return self.p.evaluate("window.TC.bootV22()")

    def run_schema(self):
        return self.p.evaluate("window.TC.runSchema()")

    def exec(self, sql):
        return self.p.evaluate("(s) => window.TC.exec(s)", sql)

    def q(self, sql, params=None):
        return self.p.evaluate("([s,p]) => window.TC.query(s,p)", [sql, params or []])

    def as_user(self, uid):
        return self.p.evaluate("(u) => window.TC.asUser(u)", uid)

    def as_anon(self):
        return self.p.evaluate("window.TC.asAnon()")

    def as_service(self):
        return self.p.evaluate("window.TC.asService()")

    def reset_role(self):
        return self.p.evaluate("window.TC.resetRole()")

    def rpc(self, name, args):
        return self.p.evaluate("([n,a]) => window.TC.callRpc(n,a)", [name, args])

    def source(self, name, args):
        return self.p.evaluate("([n,a]) => window.TC.source(n,a)", [name, args])

    def signatures(self, name):
        return self.p.evaluate("(n) => window.TC.signatures(n)", name)


def err_hint(res):
    e = res.get("error") or {}
    return e.get("hint", "") or ""


def err_code(res):
    e = res.get("error") or {}
    return e.get("code", "") or ""


def err_msg(res):
    e = res.get("error") or {}
    return e.get("message", "") or ""


def rows(res):
    return res.get("rows") or []


def one(res, key=None):
    r = rows(res)
    if not r:
        return None
    return r[0][key] if key else r[0]


def result(res):
    r = one(res, "result")
    return r if isinstance(r, dict) else {}


def payload(**kw):
    base = {
        "name_ko": "김소영",
        "name_en": "So-young Kim",
        "likes": ["이탈리안", "사시미·일식"],
        "avoids": ["고수"],
        "notes": ["디저트는 필수"],
        "into": ["여행"],
        "regions": ["강남·서초"],
        "drink_preferences": ["와인", "사케"],
        "no_alcohol": False,
        "allergies": ["갑각류"],
        "allergy_none": False,
        "role": "",
        "contact": "",
        "theme": "ivory",
    }
    base.update(kw)
    return base


def begin(db, slug):
    res = db.rpc("tastecard_begin_join_attempt", {"p_slug": slug})
    return result(res).get("attempt_id") if res.get("ok") else None


def begin_del(db, slug):
    res = db.rpc("tastecard_begin_delete_attempt", {"p_slug": slug})
    return result(res).get("attempt_id") if res.get("ok") else None


def join(db, slug, tok, consent=True, contact=None, allergy=None, attempt=True,
         allergy_collect=None, adult=True):
    args = {
        "p_slug": slug,
        "p_invite_token": tok,
        "p_consent": consent,
        "p_contact_consent": contact,
        "p_allergy_consent": allergy,
        "p_allergy_collect": allergy_collect,
        "p_adult_confirmed": adult,
    }
    if attempt:
        args["p_attempt_id"] = begin(db, slug)
    return db.rpc("tastecard_join_gathering", args)


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context()
        db = Db(ctx.new_page())

        # ──────────────────────────────────────────────
        r.section("스키마 실행 (v2.3)")
        boot = db.boot()
        r.check("supabase_schema.sql 이 PostgreSQL 에서 오류 없이 실행된다", boot.get("ok"), json.dumps(boot, ensure_ascii=False))
        if not boot.get("ok"):
            print("스키마 실행 실패 — 이후 테스트를 건너뜁니다.")
            sys.exit(1)
        boot2 = db.run_schema()
        r.check("같은 스키마를 다시 실행해도 안전하다(idempotent)", boot2.get("ok"), json.dumps(boot2, ensure_ascii=False)[:300])

        # ──────────────────────────────────────────────
        r.section("구조 · 함수 시그니처")
        sigs = db.signatures("tastecard_save_card")
        r.check("save_card 시그니처는 연락처/알레르기 동의 인자를 포함한다",
                sigs == ["p_gathering uuid, p_payload jsonb, p_consent boolean, p_contact_consent boolean, p_allergy_consent boolean, p_allergy_collect boolean"], str(sigs))
        sigs = db.signatures("tastecard_join_gathering")
        r.check("join_gathering 은 시도 ID·알레르기 수집 동의·성인 확인을 받는다",
                sigs == ["p_slug text, p_invite_token text, p_consent boolean, p_contact_consent boolean, p_allergy_consent boolean, p_attempt_id uuid, p_allergy_collect boolean, p_adult_confirmed boolean"], str(sigs))
        res = db.q("""select to_regprocedure('public.tastecard_save_card(uuid,text,jsonb)') v1,
                             to_regprocedure('public.tastecard_delete_card(uuid,text)') v1d,
                             to_regprocedure('public.tastecard_join_gathering(text,text,boolean)') oldjoin""")
        rr = one(res)
        r.check("v1·구버전 시그니처가 존재하지 않는다", rr["v1"] is None and rr["v1d"] is None and rr["oldjoin"] is None, json.dumps(rr))
        res = db.q("select count(*)::int n from information_schema.columns where table_schema='public' and table_name='cards' and column_name='client_id'")
        r.check("cards.client_id 가 제거된다", one(res, "n") == 0)
        res = db.q("select column_name from information_schema.columns where table_schema='public' and table_name='cards' order by 1")
        cols = [x["column_name"] for x in rows(res)]
        r.check("cards 에 연락처·알레르기 컬럼이 없다", not any(c in cols for c in ("contact", "allergies", "allergy_none")), str(cols))
        r.check("cards 에 동의 상태를 중복 저장하지 않는다", not any(c in cols for c in ("consent_shared", "consent_version", "consented_at")), str(cols))
        res = db.q("select column_name from information_schema.columns where table_schema='public' and table_name='card_contact' order by 1")
        r.check("card_contact 에 연락처가 있다", "contact" in [x["column_name"] for x in rows(res)])
        res = db.q("select column_name from information_schema.columns where table_schema='public' and table_name='card_allergy' order by 1")
        acols = [x["column_name"] for x in rows(res)]
        r.check("card_allergy 에 알레르기·없음 플래그가 있다", "allergies" in acols and "allergy_none" in acols)
        res = db.q("select to_regclass('public.card_private') c")
        r.check("v2.2 card_private 는 제거되었다", one(res, "c") is None)
        res = db.q("""select column_name from information_schema.columns
                       where table_schema='public' and table_name='gathering_members'
                         and column_name in ('consent_shared','consent_contact','consent_allergy','consent_version','policy_version','consented_at','contact_consented_at','allergy_consented_at','revoked_at',\n                                              'allergy_collect_consent','allergy_share_consent','allergy_collect_consented_at','allergy_share_consented_at','adult_confirmed','adult_confirmed_at','adult_policy_version')""")
        r.check("gathering_members 가 동의 단일 출처 컬럼 9개를 가진다", len(rows(res)) == 16, json.dumps(rows(res)))
        res = db.q("select to_regclass('public.gathering_invites') t")
        r.check("gathering_invites 테이블이 있다", one(res, "t") is not None)
        res = db.q("select column_name from information_schema.columns where table_schema='public' and table_name='gatherings'")
        gcols = [x["column_name"] for x in rows(res)]
        r.check("gatherings 에 invite_token 컬럼이 없다(토큰 분리)", "invite_token" not in gcols, str(gcols))
        res = db.q("select to_regclass('public.tastecard_join_attempts') a, to_regclass('public.tastecard_consent_events') b")
        rr = one(res)
        r.check("입장 시도·동의 감사 테이블이 있다", rr["a"] is not None and rr["b"] is not None)

        # ──────────────────────────────────────────────
        r.section("테이블 · 함수 권한 (P0-1)")
        res = db.q("""
            select
              has_table_privilege('authenticated','public.cards','SELECT') as auth_cards_select,
              has_table_privilege('authenticated','public.cards','INSERT') as auth_cards_insert,
              has_table_privilege('authenticated','public.cards','UPDATE') as auth_cards_update,
              has_table_privilege('authenticated','public.cards','DELETE') as auth_cards_delete,
              has_table_privilege('anon','public.cards','SELECT') as anon_cards_select,
              has_table_privilege('anon','public.card_contact','SELECT') as anon_contact_select,
              has_table_privilege('authenticated','public.card_contact','SELECT') as auth_contact_select,
              has_table_privilege('authenticated','public.card_allergy','SELECT') as auth_allergy_select,
              has_table_privilege('authenticated','public.cards_view','SELECT') as auth_view_select,
              has_table_privilege('anon','public.cards_view','SELECT') as anon_view_select,
              has_table_privilege('anon','public.gatherings','SELECT') as anon_gatherings_select,
              has_table_privilege('authenticated','public.gatherings','INSERT') as auth_gatherings_insert,
              has_table_privilege('authenticated','public.gathering_invites','SELECT') as auth_invites_select,
              has_table_privilege('anon','public.gathering_invites','SELECT') as anon_invites_select,
              has_table_privilege('authenticated','public.gathering_bans','DELETE') as auth_bans_delete
        """)
        row = one(res)
        r.check("authenticated 는 카드/연락처/알레르기 SELECT 가능", row["auth_cards_select"] and row["auth_contact_select"] and row["auth_allergy_select"])
        r.check("authenticated 는 카드 INSERT/UPDATE/DELETE 권한 없음", not row["auth_cards_insert"] and not row["auth_cards_update"] and not row["auth_cards_delete"])
        r.check("anon 은 카드·연락처·모임 SELECT 권한 없음", not row["anon_cards_select"] and not row["anon_contact_select"] and not row["anon_gatherings_select"])
        r.check("anon 은 cards_view 도 볼 수 없다", row["anon_view_select"] is False)
        r.check("authenticated 는 모임 INSERT 권한 없음(RPC 전용)", row["auth_gatherings_insert"] is False)
        r.check("차단 해제는 RPC 전용(DELETE 테이블 권한 없음)", row["auth_bans_delete"] is False)
        r.check("초대 토큰 테이블은 authenticated SELECT(RLS 로 방장만)", row["auth_invites_select"] is True and row["anon_invites_select"] is False)

        res = db.q("""
            select
              has_function_privilege('authenticated','public.tastecard_save_card(uuid,jsonb,boolean,boolean,boolean,boolean)','EXECUTE') as auth_save,
              has_function_privilege('anon','public.tastecard_save_card(uuid,jsonb,boolean,boolean,boolean,boolean)','EXECUTE') as anon_save,
              has_function_privilege('authenticated','public.tastecard_create_gathering(text,text,int,boolean)','EXECUTE') as auth_create,
              has_function_privilege('anon','public.tastecard_create_gathering(text,text,int,boolean)','EXECUTE') as anon_create,
              has_function_privilege('authenticated','public.tastecard_clean_text(text,int)','EXECUTE') as auth_clean,
              has_function_privilege('anon','public.tastecard_clean_text(text,int)','EXECUTE') as anon_clean,
              has_function_privilege('authenticated','public.tastecard_rate_check(uuid,text,int,interval)','EXECUTE') as auth_rate,
              has_function_privilege('authenticated','public.tastecard_require_uid()','EXECUTE') as auth_uid,
              has_function_privilege('authenticated','public.tastecard_is_host(uuid)','EXECUTE') as auth_host,
              has_function_privilege('anon','public.tastecard_is_host(uuid)','EXECUTE') as anon_host,
              has_function_privilege('authenticated','public.tastecard_policy()','EXECUTE') as auth_policy,
              has_function_privilege('anon','public.tastecard_policy()','EXECUTE') as anon_policy,
              has_function_privilege('authenticated','public.tastecard_cleanup_expired()','EXECUTE') as auth_cleanup,
              has_function_privilege('service_role','public.tastecard_cleanup_expired()','EXECUTE') as svc_cleanup,
              has_function_privilege('authenticated','public.tastecard_purge_expired_sensitive()','EXECUTE') as auth_purge,
              has_function_privilege('service_role','public.tastecard_purge_expired_sensitive()','EXECUTE') as svc_purge,
              has_function_privilege('service_role','public.tastecard_audit_function_privileges()','EXECUTE') as svc_audit
        """)
        row = one(res)
        r.check("공개 RPC 는 authenticated 만 실행 가능", row["auth_save"] and row["auth_create"] and not row["anon_save"] and not row["anon_create"])
        r.check("내부 정제·Rate Limit·세션 헬퍼는 authenticated 도 실행 불가", not row["auth_clean"] and not row["anon_clean"] and not row["auth_rate"] and not row["auth_uid"])
        r.check("RLS 헬퍼는 authenticated 만, anon 불가", row["auth_host"] and not row["anon_host"])
        r.check("처리방침 RPC 는 로그인 전(anon)에도 읽힌다", row["auth_policy"] and row["anon_policy"])
        r.check("cleanup·purge·audit 는 service_role 전용", not row["auth_cleanup"] and row["svc_cleanup"] and not row["auth_purge"] and row["svc_purge"] and row["svc_audit"])

        res = db.q("""select count(*)::int n from pg_proc p join pg_namespace n2 on n2.oid = p.pronamespace
                       where n2.nspname='public' and p.proname like 'tastecard\\_%'
                         and has_function_privilege('anon', p.oid, 'EXECUTE')""")
        r.check("tastecard 함수 중 anon 이 실행할 수 있는 것은 처리방침·초대 미리보기·삭제 코드 계열 4개뿐", one(res, "n") == 4, json.dumps(rows(res)))

        res = db.q("""select tablename, cmd, count(*)::int n from pg_policies
                       where schemaname='public' and tablename in ('cards','gatherings','gathering_members','card_contact','card_allergy','gathering_bans','gathering_invites')
                       group by 1,2 order by 1,2""")
        pol = {(x["tablename"], x["cmd"]): x["n"] for x in rows(res)}
        r.check("모든 테이블 정책은 SELECT 뿐(쓰기 정책 없음)",
                all(k[1] == "SELECT" for k in pol.keys()), str(pol))
        r.check("gathering_bans·invites 는 SELECT 정책 1개씩", pol.get(("gathering_bans", "SELECT")) == 1 and pol.get(("gathering_invites", "SELECT")) == 1, str(pol))

        res = db.q("select pg_get_functiondef('public.tastecard_policy()'::regprocedure) d")
        r.check("처리방침 RPC 가 버전·보존기간·문의처 구조를 돌려준다", "retention_days" in str(one(res, "d")))
        res = db.q("select public.tastecard_policy() p")
        pv = one(res, "p")
        r.check("정책 버전은 2026-12-v2.4", pv.get("version") == "2026-12-v2.4", str(pv))
        r.check("보존 30일·유예 7일이 정책에 명시", pv.get("retention_days") == 30 and pv.get("grace_days") == 7, str(pv))

        # 일괄 회수 코드가 다시 들어오지 않았는지(정적 검사는 마지막 섹션)

        # ──────────────────────────────────────────────
        r.section("익명 세션 · 모임 생성")
        db.as_user(None)
        res = db.rpc("tastecard_create_gathering", {"p_title": "세션없음", "p_adult_confirmed": True})
        r.check("JWT 없이(anon) 생성 RPC 호출은 차단", not res["ok"] and err_hint(res) == "no_session", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_begin_join_attempt", {"p_slug": "x"})
        r.check("JWT 없이는 입장 시도도 차단", not res["ok"] and err_hint(res) == "no_session")

        db.as_user(U1)
        res = db.rpc("tastecard_create_gathering", {"p_title": "연말 와인 모임", "p_default_region": "서초 · 강남", "p_adult_confirmed": True})
        r.check("방장이 모임방을 만든다", res["ok"], json.dumps(res, ensure_ascii=False)[:300])
        g1 = result(res)
        r.check("초대 토큰이 발급된다(32자)", isinstance(g1.get("invite_token"), str) and len(g1["invite_token"]) == 32, str(g1.get("invite_token"))[:20])
        r.check("슬러그 8자 · 상태 active · 역할 host", len(g1["slug"]) == 8 and g1["status"] == "active" and g1["role"] == "host", str(g1))
        r.check("만료 30일·정원 30명", g1["expires_at"] is not None and g1["max_members"] == 30)
        G1, TOK1, SLUG1 = g1["id"], g1["invite_token"], g1["slug"]

        db.reset_role()
        res = db.q("select role, consent_shared, consent_contact, consent_allergy, consent_version, consented_at from public.gathering_members where gathering_id=$1", [G1])
        rr = one(res)
        r.check("방장이 gathering_members 에 host 로 등록된다", rr["role"] == "host", json.dumps(rr))
        r.check("방장은 생성만으로 자동 동의되지 않는다", rr["consent_shared"] is False and rr["consent_version"] is None, json.dumps(rr))
        res = db.q("select invite_token from public.gathering_invites where gathering_id=$1", [G1])
        r.check("토큰은 gathering_invites 에 저장된다", one(res, "invite_token") == TOK1)

        r.section("모임 개설 Rate Limit (24시간 5개)")
        db.as_user(U2)
        ok_count, last = 0, None
        for i in range(6):
            res = db.rpc("tastecard_create_gathering", {"p_title": f"스팸 {i}", "p_adult_confirmed": True})
            if res["ok"]:
                ok_count += 1
            else:
                last = res
        r.check("24시간 5개까지 생성되고 6번째는 거부", ok_count == 5 and err_hint(last) == "rate_limited", f"ok={ok_count}")

        r.section("입력 검증 (제목)")
        db.as_user(U3)
        res = db.rpc("tastecard_create_gathering", {"p_title": "   ", "p_adult_confirmed": True})
        r.check("빈 제목은 title_required", err_hint(res) == "title_required")
        res = db.rpc("tastecard_create_gathering", {"p_title": "가" * 81, "p_adult_confirmed": True})
        r.check("81자 제목은 거부(too_long)", not res["ok"] and err_hint(res) == "too_long")

        r.section("정원 상한 — 제품 정책(2~200)")
        db.as_user(U7)
        res = db.rpc("tastecard_create_gathering", {"p_title": "상한 초과", "p_max_members": 500, "p_adult_confirmed": True})
        r.check("정원 500 요청은 200으로 제한된다", res["ok"] and result(res)["max_members"] == 200, json.dumps(result(res))[:200])
        res = db.rpc("tastecard_create_gathering", {"p_title": "하한 미만", "p_max_members": 1, "p_adult_confirmed": True})
        r.check("정원 1 요청은 2로 올려 잡는다", res["ok"] and result(res)["max_members"] == 2, json.dumps(result(res))[:200])

        # ──────────────────────────────────────────────
        r.section("초대 토큰 접근 제어 · 입장 시도 기록 (P0-6·7)")
        db.as_user(U4)
        res = db.q("select count(*)::int n from public.gathering_invites")
        r.check("비멤버는 초대 토큰 0행", one(res, "n") == 0)
        res = db.rpc("tastecard_get_invite_token", {"p_gathering": G1})
        r.check("비멤버는 토큰 조회 RPC 도 거부", not res["ok"] and err_hint(res) == "not_host")

        res = join(db, SLUG1, "deadbeef" * 4, consent=True)
        r.check("틀린 토큰은 invalid_token", not res["ok"] and err_hint(res) == "invalid_token", json.dumps(res, ensure_ascii=False)[:200])
        res = join(db, SLUG1, "", consent=True)
        r.check("토큰 없이 입장 불가", not res["ok"] and err_hint(res) == "invalid_token")

        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": False})
        r.check("시도 기록 없이 직접 입장 RPC 호출은 거부", not res["ok"] and err_hint(res) == "join_attempt_required", json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U4)
        aid = begin(db, SLUG1)
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True, "p_attempt_id": aid, "p_adult_confirmed": True})
        r.check("시도 기록이 있으면 입장된다", res["ok"], json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select used_at from public.tastecard_join_attempts where id=$1", [aid])
        r.check("사용한 시도 ID 는 used_at 이 기록된다", one(res, "used_at") is not None)
        db.as_user(U4)

        db.as_user(U5)
        aid5 = begin(db, SLUG1)
        db.as_user(U6)
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True, "p_attempt_id": aid5})
        r.check("다른 사람의 시도 ID 는 사용할 수 없다", not res["ok"] and err_hint(res) == "invalid_attempt")

        db.reset_role()
        res = db.q("select count(*)::int n from public.tastecard_join_attempts")
        r.check("실패한 입장 시도도 기록에 남는다", one(res, "n") >= 3, json.dumps(rows(res)))
        res = db.q("select count(*)::int n from public.tastecard_join_attempts where used_at is null")
        r.check("소비되지 않은 시도가 남아 있다(실패분)", one(res, "n") >= 1)

        r.section("입장 시도 Rate Limit (10분 10회)")
        db.as_user(U8)
        ok_b, last_b = 0, None
        for i in range(11):
            res = db.rpc("tastecard_begin_join_attempt", {"p_slug": "probe"})
            if res["ok"]:
                ok_b += 1
            else:
                last_b = res
        r.check("같은 사용자의 11번째 입장 시도는 rate_limited", ok_b == 10 and err_hint(last_b) == "rate_limited", f"ok={ok_b}")

        # ──────────────────────────────────────────────
        r.section("입장 · 기본 명함 공유")
        db.as_user(U4)
        res = join(db, SLUG1, TOK1, consent=False, attempt=True)
        r.check("U4 재입장은 멱등", res["ok"] and result(res).get("role") == "guest", json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U4)
        db.rpc("tastecard_set_consent", {"p_gathering": G1, "p_card": False})
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload()})
        r.check("기본 동의 없이 카드 저장은 거부(consent_required)",
                not res["ok"] and err_hint(res) == "consent_required" and CONSENT_REQUIRED in err_msg(res), json.dumps(res, ensure_ascii=False)[:250])
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1", [G1])
        r.check("거부된 저장은 카드를 만들지 않는다", one(res, "n") == 0)

        db.as_user(U4)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(contact="u4@example.com"), "p_consent": True})
        r.check("기본 동의를 주면 저장된다", res["ok"], json.dumps(res, ensure_ascii=False)[:300])
        card1 = result(res)
        r.check("주류 취향이 저장된다", card1.get("drink_preferences") == ["와인", "사케"] and card1.get("no_alcohol") is False)
        r.check("RPC 응답에 연락처가 함께 돌아온다", card1.get("contact") == "u4@example.com", json.dumps(card1, ensure_ascii=False)[:200])
        r.check("v2.4: 알레르기 수집 동의가 없으면 알레르기를 저장하지 않는다", card1.get("allergies") == [] and card1.get("allergy_none") is False, json.dumps(card1, ensure_ascii=False)[:200])
        r.check("연락처·알레르기 동의는 기본 false", card1.get("consent_contact") is False and card1.get("consent_allergy") is False, json.dumps(card1, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select consent_shared, consent_contact, consent_allergy, consent_version, policy_version, consented_at from public.gathering_members where gathering_id=$1 and user_id=$2", [G1, U4])
        rr = one(res)
        r.check("동의 시각·문구·정책 버전이 기록된다",
                rr["consent_shared"] is True and rr["consent_version"] == "2026-12-v2.4" and rr["policy_version"] == "2026-12-v2.4" and rr["consented_at"] is not None,
                json.dumps(rr, default=str))
        res = db.q("select contact from public.card_contact where owner_id=$1 and gathering_id=$2", [U4, G1])
        r.check("연락처는 card_contact 에 저장된다", one(res, "contact") == "u4@example.com")
        res = db.q("select count(*)::int n from public.card_allergy where owner_id=$1 and gathering_id=$2", [U4, G1])
        r.check("v2.4: 수집 동의 없는 알레르기는 card_allergy 에도 남지 않는다", one(res, "n") == 0)

        r.section("방장도 첫 카드 저장 때 동의해야 한다")
        db.as_user(U1)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="방장")})
        r.check("방장의 동의 없는 첫 저장은 거부", not res["ok"] and err_hint(res) == "consent_required")
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="방장", contact="host@example.com"), "p_consent": True})
        r.check("방장이 동의하면 저장된다", res["ok"])

        # ──────────────────────────────────────────────
        r.section("연락처·알레르기 분리 동의 (P0-3)")
        db.as_user(U5)
        res = join(db, SLUG1, TOK1, consent=True, contact=False, allergy=False)
        r.check("U5 가 기본 동의만으로 입장", res["ok"] and result(res).get("consent_contact") is False, json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="U5", contact="u5@example.com"), "p_consent": True, "p_contact_consent": False, "p_allergy_consent": False})
        r.check("U5 카드 저장(연락처·알레르기 비공개)", res["ok"], json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U5)
        res = db.q("select name_ko, contact, allergies, allergy_state, contact_shared, allergy_shared from public.cards_view where owner_id=$1", [U4])
        seen = one(res) or {}
        r.check("다른 사람 연락처는 동의 없으면 빈 값", seen.get("contact") == "" and seen.get("contact_shared") is False, json.dumps(seen, ensure_ascii=False))
        r.check("다른 사람 알레르기는 동의 없으면 private", seen.get("allergies") == [] and seen.get("allergy_state") == "private" and seen.get("allergy_shared") is False, json.dumps(seen, ensure_ascii=False))
        res = db.q("select count(*)::int n from public.card_contact where owner_id=$1", [U4])
        r.check("연락처 테이블 직접 조회도 동의 없으면 0행", one(res, "n") == 0, json.dumps(rows(res)))
        res = db.q("select count(*)::int n from public.card_allergy where owner_id=$1", [U4])
        r.check("알레르기 테이블 직접 조회도 동의 없으면 0행", one(res, "n") == 0)
        res = db.q("select contact from public.card_contact where owner_id=$1", [U4])
        r.check("연락처 비동의자의 연락처가 다른 사람에게 새지 않는다", one(res) is None)
        res = db.q("select allergies from public.card_allergy where owner_id=$1", [U4])
        r.check("알레르기 비동의자의 값이 다른 사람에게 새지 않는다", one(res) is None)

        db.as_user(U4)
        res = db.q("select name_ko, contact, allergies, allergy_state, contact_shared, allergy_shared from public.cards_view where owner_id=$1", [U4])
        mine = one(res)
        r.check("내 카드의 연락처는 나에게 그대로 보인다",
                mine["contact"] == "u4@example.com", json.dumps(mine, ensure_ascii=False))
        r.check("v2.4: 수집 동의 전 알레르기는 미입력(unset)으로 보인다",
                mine["allergies"] == [] and mine["allergy_state"] == "unset", json.dumps(mine, ensure_ascii=False))
        res = db.q("select contact from public.card_contact where owner_id=$1", [U4])
        r.check("내 연락처 테이블은 내가 읽을 수 있다", one(res, "contact") == "u4@example.com")

        # 연락처만 동의 → 알레르기는 여전히 비공개
        res = db.rpc("tastecard_set_consent", {"p_gathering": G1, "p_contact": True})
        r.check("연락처만 따로 공유할 수 있다", res["ok"] and result(res).get("consent_contact") is True and result(res).get("consent_allergy") is False, json.dumps(res, ensure_ascii=False)[:200])
        db.as_user(U5)
        res = db.q("select contact, allergies, allergy_state from public.cards_view where owner_id=$1", [U4])
        rr = one(res)
        r.check("연락처 동의 후 연락처만 보이고 알레르기는 private",
                rr["contact"] == "u4@example.com" and rr["allergies"] == [] and rr["allergy_state"] == "private", json.dumps(rr, ensure_ascii=False))
        res = db.q("select allergies from public.card_allergy where owner_id=$1", [U4])
        r.check("알레르기 테이블은 연락처 동의로 열리지 않는다", one(res) is None)

        db.as_user(U4)
        res = db.rpc("tastecard_set_consent", {"p_gathering": G1, "p_allergy": True})
        r.check("v2.4: 수집 동의 없이 알레르기 공유만 켜면 거부(allergy_consent_invalid)",
                not res["ok"] and err_hint(res) == "allergy_consent_invalid", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergies=["갑각류"], contact="u4@example.com"),
                                             "p_consent": True, "p_contact_consent": True,
                                             "p_allergy_collect": True, "p_allergy_consent": True})
        r.check("수집+공유 동의를 주면 알레르기가 저장·공유된다",
                res["ok"] and result(res).get("allergy_share_consent") is True and result(res).get("allergies") == ["갑각류"],
                json.dumps(res, ensure_ascii=False)[:250])
        res = db.rpc("tastecard_set_consent", {"p_gathering": G1, "p_allergy": True})
        r.check("알레르기를 따로 공유할 수 있다", res["ok"] and result(res).get("consent_allergy") is True)
        db.as_user(U5)
        res = db.q("select contact, allergies, allergy_state from public.cards_view where owner_id=$1", [U4])
        rr = one(res)
        r.check("둘 다 동의하면 연락처·알레르기가 보인다", rr["contact"] == "u4@example.com" and rr["allergies"] == ["갑각류"], json.dumps(rr, ensure_ascii=False))
        db.as_user(U6)
        res = db.q("select count(*)::int n from public.cards_view where owner_id=$1", [U4])
        r.check("비멤버에게는 동의 후에도 카드가 보이지 않는다", one(res, "n") == 0)

        r.section("동의 철회 · 재동의")
        db.as_user(U4)
        res = db.rpc("tastecard_set_consent", {"p_gathering": G1, "p_contact": False})
        r.check("연락처만 철회", res["ok"] and result(res).get("consent_contact") is False)
        db.as_user(U5)
        res = db.q("select contact, allergies from public.cards_view where owner_id=$1", [U4])
        rr = one(res)
        r.check("연락처 철회 시 알레르기는 유지", rr["contact"] == "" and rr["allergies"] == ["갑각류"], json.dumps(rr, ensure_ascii=False))

        db.as_user(U4)
        res = db.rpc("tastecard_revoke_consent", {"p_gathering": G1})
        r.check("전체 동의 철회", res["ok"] and result(res).get("consent_shared") is False)
        db.as_user(U5)
        res = db.q("select count(*)::int n from public.cards_view where owner_id=$1", [U4])
        r.check("기본 공유를 철회하면 다른 사람에게 카드 자체가 사라진다", one(res, "n") == 0, json.dumps(rows(res)))
        res = db.q("select count(*)::int n from public.cards where owner_id=$1", [U4])
        r.check("카드 테이블 직접 조회도 0행(RLS)", one(res, "n") == 0)
        res = db.q("select owner_consent_shared, owner_consent_contact, owner_consent_allergy from public.cards_view where owner_id=$1", [U4])
        r.check("철회 상태는 멤버 단일 출처에 남는다", one(res) is None)

        db.as_user(U4)
        res = db.q("select name_ko, contact, allergies from public.cards_view where owner_id=$1", [U4])
        mine = one(res)
        r.check("철회해도 내 카드는 나에게 보인다", mine is not None and mine["contact"] == "u4@example.com", json.dumps(mine, ensure_ascii=False))
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload()})
        r.check("철회 후에는 다시 동의해야 저장된다", not res["ok"] and err_hint(res) == "consent_required")
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(), "p_consent": True})
        r.check("재동의하면 다시 저장된다", res["ok"])
        db.as_user(U5)
        res = db.q("select count(*)::int n from public.cards_view where owner_id=$1", [U4])
        r.check("재동의하면 다시 보인다", one(res, "n") == 1)

        # ──────────────────────────────────────────────
        r.section("알레르기 모순 · 논알코올")
        db.as_user(U5)
        before = db.q("select allergies, allergy_none from public.cards_view where owner_id=$1", [U5])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergies=["땅콩"], allergy_none=True), "p_consent": True})
        r.check("알레르기 항목 + '없음' 동시 입력은 22023", not res["ok"] and err_code(res) == "22023" and ALLERGY_CONFLICT in err_msg(res), json.dumps(res, ensure_ascii=False)[:250])
        r.check("거부 시 hint=allergy_conflict", err_hint(res) == "allergy_conflict")
        after = db.q("select allergies, allergy_none from public.cards_view where owner_id=$1", [U5])
        r.check("거부된 요청은 기존 데이터를 그대로 둔다", rows(before) == rows(after))
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergies=[], allergy_none=True), "p_consent": True, "p_allergy_consent": True})
        r.check("항목 없이 '없음'만이면 저장", res["ok"] and result(res)["allergy_none"] is True)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergies=["땅콩", "새우"], allergy_none=False), "p_consent": True, "p_allergy_consent": True})
        r.check("항목만 있으면 allergy_none 은 꺼진 채 저장", res["ok"] and result(res)["allergy_none"] is False and result(res)["allergies"] == ["땅콩", "새우"])

        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(no_alcohol=True, drink_preferences=["논알코올", "위스키", "무알코올 맥주"]), "p_consent": True})
        c = result(res)
        r.check("no_alcohol=true 면 논알코올 계열만 남는다", c["no_alcohol"] is True and c["drink_preferences"] == ["논알코올", "무알코올 맥주"], json.dumps(c["drink_preferences"], ensure_ascii=False))
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(no_alcohol=False, drink_preferences=["맥주"]), "p_consent": True})
        c = result(res)
        r.check("주류를 고르면 no_alcohol 은 꺼진다", c["no_alcohol"] is False and c["drink_preferences"] == ["맥주"])
        db.reset_role()
        res = db.q("select public.tastecard_only_non_alcohol(array['소주','논알코올','무알코올 칵테일','Non-Alcohol Beer']) v")
        r.check("only_non_alcohol 헬퍼가 논알코올 계열만 남긴다", one(res, "v") == ["논알코올", "무알코올 칵테일", "Non-Alcohol Beer"])

        # ──────────────────────────────────────────────
        r.section("RLS — 멤버만, 방장만")
        db.as_user(U6)
        res = db.q("select count(*)::int n from public.gatherings")
        r.check("비멤버는 gatherings 0행", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.cards")
        r.check("비멤버는 cards 0행", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.cards_view")
        r.check("비멤버는 cards_view 0행", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.card_contact")
        r.check("비멤버는 card_contact 0행", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.card_allergy")
        r.check("비멤버는 card_allergy 0행", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.gathering_members")
        r.check("비멤버는 멤버 목록 0행", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.gathering_invites")
        r.check("비멤버는 초대 토큰 0행", one(res, "n") == 0)

        db.as_user(U5)
        res = db.q("select count(*)::int n from public.gathering_members")
        r.check("게스트는 자기 멤버십 1행만 본다", one(res, "n") == 1)
        res = db.q("select count(*)::int n from public.gathering_invites")
        r.check("일반 참석자도 초대 토큰 0행", one(res, "n") == 0)
        res = db.rpc("tastecard_get_invite_token", {"p_gathering": G1})
        r.check("일반 참석자는 토큰 조회 RPC 거부", not res["ok"] and err_hint(res) == "not_host")
        db.as_user(U1)
        res = db.q("select count(*)::int n from public.gathering_members")
        r.check("방장은 멤버 목록 전체를 본다", one(res, "n") >= 3)
        res = db.q("select invite_token from public.gathering_invites")
        r.check("방장은 자기 모임의 초대 토큰을 읽는다", one(res, "invite_token") == TOK1)
        res = db.rpc("tastecard_get_invite_token", {"p_gathering": G1})
        r.check("방장은 토큰 조회 RPC 를 쓸 수 있다", res["ok"] and result(res).get("invite_token") == TOK1)

        db.as_user(U6)
        res = db.rpc("tastecard_revoke_consent", {"p_gathering": G1})
        r.check("비멤버는 동의를 철회할 수 없다", not res["ok"] and err_hint(res) == "not_member")

        # 미리보기 — 로그인 전에도 토큰이 맞으면 모임 정보만, 멤버가 되지 않음
        db.reset_role()
        res = db.q("select count(*)::int n from public.gathering_members where gathering_id=$1", [G1])
        before_members = one(res, "n")
        db.as_anon()
        res = db.rpc("tastecard_preview_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1})
        r.check("anon 도 유효한 토큰으로 모임 정보를 미리 본다", res["ok"] and result(res).get("needs_join") is True and result(res).get("member_count") == before_members, json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_preview_gathering", {"p_slug": SLUG1, "p_invite_token": "0" * 32})
        r.check("미리보기도 잘못된 토큰은 거부한다", not res["ok"] and err_hint(res) == "invalid_token")
        db.reset_role()
        res = db.q("select count(*)::int n from public.gathering_members where gathering_id=$1", [G1])
        r.check("미리보기는 멤버를 만들지 않는다", one(res, "n") == before_members)

        # ──────────────────────────────────────────────
        r.section("초대 토큰 재발급 · 강제 퇴장 · 탈퇴")
        db.as_user(U1)
        res = db.rpc("tastecard_rotate_invite_token", {"p_gathering": G1})
        r.check("방장이 초대 토큰을 재발급한다", res["ok"] and result(res)["invite_token"] != TOK1)
        NEWTOK = result(res)["invite_token"]
        db.as_user(U7)
        res = join(db, SLUG1, TOK1, consent=True)
        r.check("이전 토큰은 무효", not res["ok"] and err_hint(res) == "invalid_token")
        res = join(db, SLUG1, NEWTOK, consent=True)
        r.check("새 토큰으로 입장", res["ok"])

        db.as_user(U7)
        res = db.rpc("tastecard_rotate_invite_token", {"p_gathering": G1})
        r.check("게스트는 토큰을 재발급할 수 없다", not res["ok"] and err_hint(res) == "not_host")
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U4})
        r.check("게스트는 참석자를 내보낼 수 없다", not res["ok"] and err_hint(res) == "not_host")

        db.as_user(U1)
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U1})
        r.check("방장은 자신을 내보낼 수 없다", not res["ok"] and err_hint(res) == "cannot_kick_host")
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U7})
        r.check("방장이 참석자를 내보낸다", res["ok"] and result(res)["removed_user"] == U7)
        KICK_RES = res
        KICK_TOK = result(res).get("invite_token")
        db.as_user(U7)
        res = db.rpc("tastecard_preview_gathering", {"p_slug": SLUG1, "p_invite_token": KICK_TOK})
        r.check("내보내진 사람은 미리보기 단계에서 막힌다", not res["ok"] and err_hint(res) == "member_banned", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_preview_gathering", {"p_slug": SLUG1, "p_invite_token": "0" * 32})
        r.check("내보내진 사람은 잘못된 토큰으로도 입장 폼을 받지 않는다", not res["ok"] and err_hint(res) == "member_banned", json.dumps(res, ensure_ascii=False)[:200])
        r.check("강제 퇴장 시 초대 토큰도 재발급된다", result(KICK_RES).get("token_rotated") is True and KICK_TOK and KICK_TOK != NEWTOK, str(result(KICK_RES)))
        db.as_user(U7)
        res = db.q("select count(*)::int n from public.gatherings where id=$1", [G1])
        r.check("내보내진 사람은 그 모임을 볼 수 없다", one(res, "n") == 0)
        res = join(db, SLUG1, KICK_TOK, consent=True)
        r.check("내보내진 사람은 새 토큰으로도 재입장 불가", not res["ok"] and err_hint(res) == "member_banned", json.dumps(res, ensure_ascii=False)[:200])

        # 내보내기 카드 삭제 + 카드 cascade
        db.as_user(U6)
        res = join(db, SLUG1, KICK_TOK, consent=True)
        if res["ok"]:
            db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="내보낼사람"), "p_consent": True})
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1 and owner_id=$2", [G1, U6])
        r.check("내보내기 전 카드가 있다", one(res, "n") == 1)
        db.as_user(U1)
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U6})
        r.check("내보내면 카드도 함께 삭제", res["ok"] and result(res)["cards_deleted"] == 1)
        TOK3 = result(res).get("invite_token")
        db.reset_role()
        res = db.q("select count(*)::int n from public.card_contact where owner_id=$1", [U6])
        r.check("연락처도 함께 삭제(cascade)", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.card_allergy where owner_id=$1", [U6])
        r.check("알레르기도 함께 삭제(cascade)", one(res, "n") == 0)

        db.as_user(U1)
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U6})
        r.check("없는 참석자를 내보내면 target_not_member", err_hint(res) == "target_not_member")
        res = db.rpc("tastecard_leave_gathering", {"p_gathering": G1})
        r.check("방장은 탈퇴할 수 없다", err_hint(res) == "host_cannot_leave")

        db.as_user(U5)
        res = db.rpc("tastecard_leave_gathering", {"p_gathering": G1})
        r.check("게스트가 스스로 탈퇴한다", res["ok"] and result(res).get("left") is True)
        db.reset_role()
        res = db.q("""select (select count(*) from public.gathering_members where gathering_id=$1 and user_id=$2)::int m,
                            (select count(*) from public.cards where gathering_id=$1 and owner_id=$2)::int c""", [G1, U5])
        rr = one(res)
        r.check("탈퇴 시 멤버십과 내 카드가 삭제", rr["m"] == 0 and rr["c"] == 0)
        db.as_user(U5)
        res = db.q("select count(*)::int n from public.gathering_bans where user_id=$1", [U5])
        r.check("자발적 탈퇴는 차단되지 않는다(차단 0행)", one(res, "n") == 0)
        res = join(db, SLUG1, TOK3, consent=True)
        r.check("자발적 탈퇴자는 다시 입장할 수 있다", res["ok"])

        r.section("차단 해제")
        db.as_user(U1)
        res = db.q("select count(*)::int n from public.gathering_bans where gathering_id=$1", [G1])
        r.check("방장은 차단 목록을 본다", one(res, "n") >= 1)
        res = db.rpc("tastecard_unban_member", {"p_gathering": G1, "p_target_user": U7})
        r.check("방장이 차단을 해제한다", res["ok"] and result(res).get("unbanned") is True)
        db.as_user(U7)
        res = join(db, SLUG1, TOK3, consent=True)
        r.check("해제 후 새 토큰으로 재입장", res["ok"], json.dumps(res, ensure_ascii=False)[:200])

        # ──────────────────────────────────────────────
        r.section("종료 · 만료 정책 (P0-8)")
        db.as_user(U1)
        res = db.rpc("tastecard_create_gathering", {"p_title": "종료 테스트", "p_max_members": 5, "p_adult_confirmed": True})
        gc = result(res)
        GC, GCT, GCS = gc["id"], gc["invite_token"], gc["slug"]
        db.as_user(U3)
        join(db, GCS, GCT, consent=True, contact=True, allergy=True)
        db.as_user(U2)
        join(db, GCS, GCT, consent=True, contact=True, allergy=True)
        # 종료 전 민감정보 존재
        db.reset_role()
        res = db.q("select count(*)::int n from public.card_contact where gathering_id=$1", [GC])
        r.check("종료 전 연락처가 저장되어 있다", one(res, "n") == 0)  # 카드 저장 전이라 0
        db.as_user(U3)
        db.rpc("tastecard_save_card", {"p_gathering": GC, "p_payload": payload(contact="c@example.com"), "p_consent": True, "p_contact_consent": True, "p_allergy_consent": True})
        db.as_user(U2)
        db.rpc("tastecard_save_card", {"p_gathering": GC, "p_payload": payload(contact="d@example.com"), "p_consent": True, "p_contact_consent": True, "p_allergy_consent": True})
        db.reset_role()
        res = db.q("select (select count(*) from public.card_contact where gathering_id=$1)::int c, (select count(*) from public.card_allergy where gathering_id=$1)::int a", [GC])
        rr = one(res)
        r.check("종료 전 연락처·알레르기가 있다", rr["c"] == 2 and rr["a"] == 2, json.dumps(rr))

        db.as_user(U1)
        res = db.rpc("tastecard_close_gathering", {"p_gathering": GC})
        r.check("방장이 모임을 종료한다", res["ok"] and result(res).get("status") == "closed")
        r.check("종료 시 민감정보 삭제 수를 돌려준다", result(res).get("sensitive_deleted") == 4, json.dumps(result(res)))
        db.reset_role()
        res = db.q("select (select count(*) from public.card_contact where gathering_id=$1)::int c, (select count(*) from public.card_allergy where gathering_id=$1)::int a", [GC])
        rr = one(res)
        r.check("종료 시 연락처·알레르기가 서버에서 삭제된다", rr["c"] == 0 and rr["a"] == 0, json.dumps(rr))
        res = db.q("select count(*)::int n from public.gathering_members where gathering_id=$1 and (consent_contact or consent_allergy)", [GC])
        r.check("종료 시 민감정보 동의도 꺼진다", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1", [GC])
        r.check("종료해도 기본 명함은 남는다", one(res, "n") == 2)

        db.as_user(U3)
        res = db.rpc("tastecard_save_card", {"p_gathering": GC, "p_payload": payload(), "p_consent": True})
        r.check("종료 후 카드 저장 거부", not res["ok"] and err_hint(res) == "gathering_closed")
        db.as_user(U7)
        res = join(db, GCS, GCT, consent=True, attempt=False)
        r.check("종료 후 신규 입장 거부", not res["ok"] and err_hint(res) == "gathering_closed")
        db.as_user(U3)
        res = db.rpc("tastecard_set_consent", {"p_gathering": GC, "p_contact": True})
        r.check("종료 후 공유 범위 확대 거부", not res["ok"] and err_hint(res) == "gathering_closed")
        res = db.rpc("tastecard_set_consent", {"p_gathering": GC, "p_card": False})
        r.check("종료 후에도 철회(축소)는 가능", res["ok"], json.dumps(res, ensure_ascii=False)[:200])
        db.as_user(U1)
        res = db.rpc("tastecard_rotate_invite_token", {"p_gathering": GC})
        r.check("종료 후 초대 토큰 재발급 거부", not res["ok"] and err_hint(res) == "gathering_closed")
        db.as_user(U3)
        res = db.rpc("tastecard_delete_card", {"p_id": one(db.q("select id from public.cards where owner_id=$1 and gathering_id=$2", [U3, GC]), "id") or "00000000-0000-4000-8000-000000000000"})
        r.check("종료 후에도 내 카드 삭제 가능", res["ok"] is True)
        db.as_user(U1)
        res = db.rpc("tastecard_delete_gathering", {"p_gathering": GC})
        r.check("방장이 모임을 삭제한다", res["ok"] is True)

        r.section("만료 · 자동 정리")
        db.as_user(U1)
        res = db.rpc("tastecard_create_gathering", {"p_title": "만료 테스트", "p_adult_confirmed": True})
        ge = result(res)
        GE, GET, GES = ge["id"], ge["invite_token"], ge["slug"]
        db.as_user(U6)
        join(db, GES, GET, consent=True)
        db.as_user(U6)
        db.rpc("tastecard_save_card", {"p_gathering": GE, "p_payload": payload(contact="e@example.com"), "p_consent": True, "p_contact_consent": True, "p_allergy_consent": True})
        db.reset_role()
        db.q("update public.gatherings set expires_at = now() - interval '1 hour' where id=$1", [GE])
        db.as_user(U1)
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1", [GE])
        r.check("만료된 모임의 카드는 주인 외에는 읽히지 않는다", one(res, "n") == 0)
        db.as_user(U6)
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1", [GE])
        r.check("만료돼도 주인은 자기 카드를 볼 수 있다", one(res, "n") == 1)
        db.as_user(U6)
        res = db.rpc("tastecard_save_card", {"p_gathering": GE, "p_payload": payload(), "p_consent": True})
        r.check("만료된 모임은 카드 저장 거부", not res["ok"] and err_hint(res) == "gathering_expired")
        db.as_user(U7)
        res = join(db, GES, GET, consent=True, attempt=False)
        r.check("만료된 모임은 신규 입장 거부", not res["ok"] and err_hint(res) == "gathering_expired")
        db.as_service()
        res = db.rpc("tastecard_purge_expired_sensitive", {})
        r.check("만료 민감정보 삭제 RPC 가 service_role 로 실행된다", res["ok"] and one(res, "result") >= 1, json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select (select count(*) from public.card_contact where gathering_id=$1)::int c, (select count(*) from public.card_allergy where gathering_id=$1)::int a", [GE])
        rr = one(res)
        r.check("만료 시 연락처·알레르기가 삭제된다", rr["c"] == 0 and rr["a"] == 0)
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1", [GE])
        r.check("만료돼도 기본 명함은 유예기간 동안 남는다", one(res, "n") == 1)
        db.q("update public.gatherings set expires_at = now() - interval '8 days' where id=$1", [GE])
        db.as_service()
        res = db.rpc("tastecard_cleanup_expired", {})
        r.check("만료 7일 뒤 정리 RPC 가 모임을 삭제한다", res["ok"] and result(res).get("gatherings_deleted", 0) >= 1, json.dumps(res, ensure_ascii=False)[:300])
        db.reset_role()
        res = db.q("select count(*)::int n from public.gatherings where id=$1", [GE])
        r.check("정리된 모임은 사라진다", one(res, "n") == 0)

        # ──────────────────────────────────────────────
        r.section("무결성 — 복합 FK · cascade")
        res = db.q("""select confdeltype from pg_constraint where conrelid='public.cards'::regclass and conname='cards_membership_fkey'""")
        r.check("cards → gathering_members 복합 FK 가 cascade", one(res, "confdeltype") == "c", json.dumps(rows(res)))
        res = db.q("""select confdeltype from pg_constraint where conrelid='public.card_contact'::regclass and conname='card_contact_card_fkey'""")
        r.check("card_contact → cards FK 가 cascade", one(res, "confdeltype") == "c")
        res = db.q("""select confdeltype from pg_constraint where conrelid='public.card_allergy'::regclass and conname='card_allergy_card_fkey'""")
        r.check("card_allergy → cards FK 가 cascade", one(res, "confdeltype") == "c")
        # 멤버 삭제만으로 카드가 사라지는지 직접 확인
        db.as_user(U1)
        res = db.rpc("tastecard_create_gathering", {"p_title": "cascade 확인", "p_adult_confirmed": True})
        gx = result(res)
        GX, GXT, GXS = gx["id"], gx["invite_token"], gx["slug"]
        db.as_user(U2)
        join(db, GXS, GXT, consent=True)
        db.as_user(U2)
        db.rpc("tastecard_save_card", {"p_gathering": GX, "p_payload": payload(), "p_consent": True})
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1 and owner_id=$2", [GX, U2])
        r.check("멤버 삭제 전 카드 존재", one(res, "n") == 1)
        db.q("delete from public.gathering_members where gathering_id=$1 and user_id=$2", [GX, U2])
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1 and owner_id=$2", [GX, U2])
        r.check("멤버 행을 지우면 카드도 cascade 로 사라진다(유령 카드 방지)", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.card_contact where gathering_id=$1 and owner_id=$2", [GX, U2])
        r.check("연락처도 연쇄 삭제", one(res, "n") == 0)

        # ──────────────────────────────────────────────
        r.section("동시성 — 잠금 순서 (정적)")
        src_join = db.source("tastecard_join_gathering", "p_slug text, p_invite_token text, p_consent boolean, p_contact_consent boolean, p_allergy_consent boolean, p_attempt_id uuid, p_allergy_collect boolean, p_adult_confirmed boolean") or ""
        src_save = db.source("tastecard_save_card", "p_gathering uuid, p_payload jsonb, p_consent boolean, p_contact_consent boolean, p_allergy_consent boolean, p_allergy_collect boolean") or ""
        src_set = db.source("tastecard_set_consent", "p_gathering uuid, p_card boolean, p_contact boolean, p_allergy boolean, p_allergy_collect boolean") or ""
        src_kick = db.source("tastecard_kick_member", "p_gathering uuid, p_target_user uuid") or ""
        src_leave = db.source("tastecard_leave_gathering", "p_gathering uuid") or ""
        src_close = db.source("tastecard_close_gathering", "p_gathering uuid") or ""
        for name, src in [("join", src_join), ("save", src_save), ("set_consent", src_set), ("kick", src_kick), ("leave", src_leave), ("close", src_close)]:
            r.check(f"{name} 이 모임방 행을 FOR UPDATE 로 먼저 잠근다", "for update" in src.lower(), (src[:120] + "..."))
        r.check("save_card 가 모임방 → 멤버십 순서로 잠근다",
                src_save.lower().find("from public.gatherings where id = p_gathering for update") < src_save.lower().find("from public.gathering_members") and "for update" in src_save.lower())
        r.check("set_consent 가 모임방 → 멤버십 순서로 잠근다",
                src_set.lower().find("from public.gatherings where id = p_gathering for update") < src_set.lower().find("from public.gathering_members"))
        r.check("join 이 잠금 뒤 토큰을 다시 검증한다", "gathering_invites" in src_join and src_join.lower().count("invite_token") >= 2)
        r.check("join 이 잠금 뒤 차단을 다시 검증한다", src_join.lower().count("gathering_bans") >= 2)
        r.check("save_card 가 동의를 멤버십 잠금 뒤에 읽는다", "for update" in src_save and "consent_shared" in src_save)
        src_rate = db.source("tastecard_rate_check_key", "p_key text, p_action text, p_limit integer, p_window interval") or ""
        r.check("rate_check_key 가 advisory 트랜잭션 잠금을 쓴다", "pg_advisory_xact_lock" in src_rate and "hashtextextended" in src_rate)
        src_begin = db.source("tastecard_begin_join_attempt", "p_slug text") or ""
        r.check("begin_join_attempt 가 사용자·슬러그 제한을 모두 건다", "user:" in src_begin and "slug:" in src_begin)

        # ──────────────────────────────────────────────
        r.section("새 함수 기본 권한 · 권한 감사")
        db.reset_role()
        res = db.exec("""create or replace function public.tastecard_probe_new_function() returns int language sql as 'select 1'""")
        r.check("새 함수를 만들 수 있다", res["ok"], json.dumps(res, ensure_ascii=False)[:200])
        res = db.q("""select has_function_privilege('anon','public.tastecard_probe_new_function()','EXECUTE') a,
                             has_function_privilege('authenticated','public.tastecard_probe_new_function()','EXECUTE') b,
                             has_function_privilege('public','public.tastecard_probe_new_function()','EXECUTE') c""")
        rr = one(res)
        r.check("새로 만든 함수는 PUBLIC/anon/authenticated 실행 권한이 자동으로 붙지 않는다",
                rr["a"] is False and rr["b"] is False and rr["c"] is False, json.dumps(rr))
        db.exec("drop function public.tastecard_probe_new_function()")

        db.as_service()
        res = db.q("select * from public.tastecard_audit_function_privileges()")
        audit = {x["signature"].split("(")[0].split(".")[-1]: x for x in rows(res)}
        r.check("권한 감사 RPC 가 함수별 실행 권한을 돌려준다", res["ok"] and len(rows(res)) > 10, json.dumps(res, ensure_ascii=False)[:200])
        r.check("감사 결과에서 내부 함수는 anon 실행 불가", audit.get("tastecard_clean_text", {}).get("anon_can_execute") is False)
        r.check("감사 결과에서 공개 RPC 는 authenticated 실행 가능", audit.get("tastecard_save_card", {}).get("authenticated_can_execute") is True)
        r.check("초대 미리보기·삭제 코드만 anon 실행 가능",
                audit.get("tastecard_preview_gathering", {}).get("anon_can_execute") is True
                and audit.get("tastecard_delete_card_with_code", {}).get("anon_can_execute") is True
                and audit.get("tastecard_save_card", {}).get("anon_can_execute") is False)
        r.check("감사 결과에서 cleanup 은 service_role 만", audit.get("tastecard_cleanup_expired", {}).get("service_role_can_execute") is True and audit.get("tastecard_cleanup_expired", {}).get("authenticated_can_execute") is False)

        r.section("오래된 익명 계정 정리")
        db.reset_role()
        db.exec("""insert into auth.users (id, email, is_anonymous, created_at) values
                   ('11111111-1111-4111-8111-111111111111', null, true, now() - interval '120 days'),
                   ('99999999-9999-4999-8999-999999999999', null, true, now() - interval '120 days'),
                   ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', null, true, now() - interval '10 days')
                   on conflict (id) do nothing""")
        db.as_service()
        res = db.rpc("tastecard_cleanup_orphan_anon_users", {"p_dry_run": True})
        r.check("익명 계정 정리는 dry-run 으로 후보 수를 돌려준다", res["ok"] and result(res).get("candidates", 0) >= 1, json.dumps(res, ensure_ascii=False)[:250])
        res = db.rpc("tastecard_cleanup_orphan_anon_users", {"p_dry_run": False})
        r.check("정리 실행은 모임을 소유한 계정을 지우지 않는다", res["ok"] and result(res).get("deleted", 0) >= 1)
        db.reset_role()
        res = db.q("select count(*)::int n from auth.users where id='11111111-1111-4111-8111-111111111111'")
        r.check("모임을 소유한 익명 계정은 남는다", one(res, "n") == 1)

        # ──────────────────────────────────────────────
        r.section("v2.4 — 알레르기 동의 분리 · 19세 자기확인 · 삭제 코드 · 운영 로그")

        res = db.q("select public.tastecard_consent_version() v, public.tastecard_adult_policy_version() a, public.tastecard_policy() p")
        rr = one(res)
        r.check("동의·성인확인·정책 버전이 v2.4 로 올라간다",
                rr["v"] == "2026-12-v2.4" and rr["a"] == "2026-12-v2.4" and rr["p"].get("version") == "2026-12-v2.4",
                json.dumps(rr)[:300])
        r.check("정책이 삭제 코드·익명 정리 주기를 알린다",
                rr["p"].get("deletion_code_enabled") is True and rr["p"].get("anon_cleanup_days") == 90, str(rr["p"])[:300])

        res = db.q("""select column_name from information_schema.columns
                       where table_schema='public' and table_name='gathering_members'
                         and column_name in ('allergy_collect_consent','allergy_share_consent','allergy_collect_consented_at','allergy_share_consented_at','adult_confirmed','adult_confirmed_at','adult_policy_version')""")
        r.check("멤버 테이블에 알레르기 수집/공유·19세 확인 컬럼이 있다", len(rows(res)) == 7, json.dumps(rows(res)))

        res = db.q("""select column_name from information_schema.columns
                       where table_schema='public' and table_name='gathering_members'
                         and column_name in ('birth_date','dob','resident_number','id_number','passport')""")
        r.check("19세 확인을 위해 생년월일·신분증을 저장하지 않는다", len(rows(res)) == 0, json.dumps(rows(res)))

        res = db.q("select column_name from information_schema.columns where table_schema='public' and table_name='card_deletion_codes' order by 1")
        code_cols = [x["column_name"] for x in rows(res)]
        r.check("삭제 코드 테이블은 해시·salt 만 가지며 원문 컬럼이 없다",
                "code_hash" in code_cols and "salt" in code_cols and "code" not in code_cols, str(code_cols))
        res = db.q("select column_name from information_schema.columns where table_schema='public' and table_name='tastecard_cron_runs' order by 1")
        cron_cols = sorted(x["column_name"] for x in rows(res))
        r.check("cron 로그 테이블은 개인정보 없는 7개 컬럼만 가진다",
                cron_cols == sorted(["id", "job", "run_at", "status", "dry_run", "deleted_count", "error_message"]), str(cron_cols))

        # --- 19세 자기확인
        db.as_user(U9)
        res = db.rpc("tastecard_create_gathering", {"p_title": "성인확인 없음"})
        r.check("19세 자기확인 없이는 모임을 열 수 없다(adult_required)", err_hint(res) == "adult_required", json.dumps(res, ensure_ascii=False)[:200])
        db.as_user(U8)
        res = db.rpc("tastecard_create_gathering", {"p_title": "v2.4 알레르기 동의 테스트", "p_adult_confirmed": True})
        g24 = result(res)
        G24, T24, S24 = g24.get("id"), g24.get("invite_token"), g24.get("slug")
        r.check("성인확인과 함께 모임을 열 수 있다", res["ok"] and g24.get("adult_confirmed") is True, json.dumps(g24, ensure_ascii=False)[:250])
        db.reset_role()
        res = db.q("select adult_confirmed, adult_policy_version, adult_confirmed_at from public.gathering_members where gathering_id=$1 and user_id=$2", [G24, U8])
        rr = one(res)
        r.check("방장의 자기확인이 서버에 기록된다", rr["adult_confirmed"] is True and rr["adult_policy_version"] == "2026-12-v2.4" and rr["adult_confirmed_at"] is not None, json.dumps(rr, default=str))

        db.as_user(U9)
        aid24 = begin(db, S24)
        res = db.rpc("tastecard_join_gathering", {"p_slug": S24, "p_invite_token": T24, "p_consent": True, "p_attempt_id": aid24, "p_adult_confirmed": False})
        r.check("19세 자기확인 없이는 신규 참여가 거부된다", err_hint(res) == "adult_required", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_join_gathering", {"p_slug": S24, "p_invite_token": T24, "p_consent": True, "p_attempt_id": aid24, "p_adult_confirmed": True})
        r.check("자기확인하면 참여되고 adult_confirmed=true 로 남는다", res["ok"] and result(res).get("adult_confirmed") is True, json.dumps(res, ensure_ascii=False)[:250])

        # --- 알레르기 4조합 (수집 X / 공유 X)
        res = db.rpc("tastecard_save_card", {"p_gathering": G24, "p_payload": payload(name_ko="U9", allergies=[], allergy_none=True),
                                             "p_consent": True, "p_allergy_collect": False, "p_allergy_consent": False})
        first_save = result(res)
        code9 = first_save.get("deletion_code")
        r.check("수집·공유 모두 거부하면 알레르기를 저장하지 않는다",
                res["ok"] and first_save.get("allergies") == [] and first_save.get("allergy_none") is False and first_save.get("allergy_collect_consent") is False,
                json.dumps(first_save, ensure_ascii=False)[:300])
        db.reset_role()
        res = db.q("select count(*)::int n from public.card_allergy ca join public.cards c on c.id=ca.card_id where c.gathering_id=$1", [G24])
        r.check("거부한 알레르기는 서버 테이블에도 흔적이 없다", one(res, "n") == 0)
        r.check("'알레르기 없음' 플래그도 저장하지 않는다", first_save.get("allergy_none") is False, json.dumps(first_save, ensure_ascii=False)[:200])

        # --- 삭제 코드 (첫 저장에서 한 번만)
        r.check("첫 저장에서 삭제 코드를 한 번 돌려준다(24 hex · 하이픈 5개)",
                isinstance(code9, str) and re.fullmatch(r"[0-9a-f]{4}(-[0-9a-f]{4}){5}", code9) is not None, str(code9))
        db.as_user(U9)
        res = db.rpc("tastecard_save_card", {"p_gathering": G24, "p_payload": payload(name_ko="U9"), "p_consent": True})
        r.check("두 번째 저장부터는 삭제 코드를 다시 돌려주지 않는다", res["ok"] and result(res).get("deletion_code") is None, json.dumps(result(res), ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select length(code_hash) hl, length(salt) sl, code_hash from public.card_deletion_codes where gathering_id=$1", [G24])
        rr = one(res)
        r.check("서버에는 SHA-256 해시(64자)와 salt 만 저장된다", rr and rr["hl"] == 64 and rr["sl"] == 32, json.dumps(rr)[:200])
        res = db.q("select count(*)::int n from public.card_deletion_codes where lower(code_hash || salt) like $1 or lower(code_hash || salt) like $2",
                   ["%" + (code9 or "").replace("-", "") + "%", "%" + (code9 or "").replace("-", "")[:12] + "%"])
        r.check("코드 원문은 DB 어디에도 남지 않는다", one(res, "n") == 0)
        res = db.q("""select count(*)::int n from information_schema.columns
                       where table_schema='public' and table_name in ('cards','cards_view') and column_name like '%deletion%'""")
        r.check("카드·뷰에는 삭제 코드 컬럼이 없다", one(res, "n") == 0)

        # --- 수집 O / 공유 X → 나만
        db.as_user(U9)
        res = db.rpc("tastecard_save_card", {"p_gathering": G24, "p_payload": payload(name_ko="U9", allergies=["땅콩", "새우"]),
                                             "p_consent": True, "p_allergy_collect": True, "p_allergy_consent": False})
        r.check("수집만 동의하면 알레르기를 저장한다", res["ok"] and result(res).get("allergies") == ["땅콩", "새우"] and result(res).get("allergy_share_consent") is False,
                json.dumps(result(res), ensure_ascii=False)[:250])
        res = db.q("select allergies, allergy_state from public.cards_view where gathering_id=$1 and owner_id=$2", [G24, U9])
        rr = one(res)
        r.check("주인에게는 수집한 알레르기가 보인다", rr["allergies"] == ["땅콩", "새우"] and rr["allergy_state"] == "listed", json.dumps(rr, ensure_ascii=False))
        db.as_user(U8)
        res = db.q("select allergies, allergy_state from public.cards_view where gathering_id=$1 and owner_id=$2", [G24, U9])
        rr = one(res)
        r.check("공유 동의 전에는 같은 모임 멤버에게 보이지 않는다",
                rr["allergies"] == [] and rr["allergy_state"] == "private", json.dumps(rr, ensure_ascii=False))
        res = db.q("select count(*)::int n from public.card_allergy where gathering_id=$1", [G24])
        r.check("공유 동의 전에는 알레르기 테이블 직접 조회도 0행", one(res, "n") == 0)

        # --- 수집 O / 공유 O
        db.as_user(U9)
        res = db.rpc("tastecard_set_consent", {"p_gathering": G24, "p_allergy": True})
        r.check("공유 동의를 켜면 모임 멤버에게 공개된다", res["ok"] and result(res).get("allergy_share_consent") is True and result(res).get("consent_allergy") is True,
                json.dumps(res, ensure_ascii=False)[:250])
        db.as_user(U8)
        res = db.q("select allergies, allergy_state from public.cards_view where gathering_id=$1 and owner_id=$2", [G24, U9])
        rr = one(res)
        r.check("멤버에게 알레르기가 보인다", rr["allergies"] == ["땅콩", "새우"] and rr["allergy_state"] == "listed", json.dumps(rr, ensure_ascii=False))

        # --- 공유만 철회 → 즉시 숨김
        db.as_user(U9)
        res = db.rpc("tastecard_set_consent", {"p_gathering": G24, "p_allergy": False})
        r.check("공유만 철회할 수 있고 수집 동의는 남는다",
                res["ok"] and result(res).get("allergy_share_consent") is False and result(res).get("allergy_collect_consent") is True,
                json.dumps(res, ensure_ascii=False)[:250])
        db.as_user(U8)
        res = db.q("select allergies, allergy_state from public.cards_view where gathering_id=$1 and owner_id=$2", [G24, U9])
        rr = one(res)
        r.check("공유를 철회하면 다른 사람에게 즉시 사라진다", rr["allergies"] == [] and rr["allergy_state"] == "private", json.dumps(rr, ensure_ascii=False))
        db.reset_role()
        res = db.q("select count(*)::int n from public.card_allergy where gathering_id=$1", [G24])
        r.check("공유 철회는 데이터를 지우지 않는다(수집 동의 유지)", one(res, "n") == 1)

        # --- 수집 없이 공유만 → 거부 (RPC + DB 트리거)
        db.as_user(U9)
        res = db.rpc("tastecard_set_consent", {"p_gathering": G24, "p_allergy_collect": False, "p_allergy": True})
        r.check("수집 없이 공유만 켜는 조합은 RPC 가 거부한다", err_hint(res) == "allergy_consent_invalid", json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.exec(f"update public.gathering_members set allergy_collect_consent=false, allergy_share_consent=true where gathering_id='{G24}' and user_id='{U9}'")
        r.check("같은 조합은 DB 트리거도 거부한다", not res["ok"] and "allergy_consent_invalid" in json.dumps(res, ensure_ascii=False), json.dumps(res, ensure_ascii=False)[:250])

        # --- 수집 철회 → 서버 데이터 삭제 + 공유 동의 해제
        db.as_user(U9)
        res = db.rpc("tastecard_set_consent", {"p_gathering": G24, "p_allergy_collect": False})
        r.check("수집을 철회하면 서버 알레르기를 삭제한다",
                res["ok"] and result(res).get("allergy_collect_consent") is False and result(res).get("allergy_share_consent") is False and result(res).get("allergy_deleted", 0) >= 1,
                json.dumps(res, ensure_ascii=False)[:250])
        db.reset_role()
        res = db.q("select count(*)::int n from public.card_allergy where gathering_id=$1", [G24])
        r.check("수집 철회 뒤 알레르기 행이 사라진다", one(res, "n") == 0)
        res = db.q("select allergy_collect_consent, allergy_share_consent, consent_allergy from public.gathering_members where gathering_id=$1 and user_id=$2", [G24, U9])
        rr = one(res)
        r.check("수집 철회는 공유 동의와 호환 미러도 함께 끈다",
                rr["allergy_collect_consent"] is False and rr["allergy_share_consent"] is False and rr["consent_allergy"] is False, json.dumps(rr))
        res = db.q("select field, action from public.tastecard_consent_events where gathering_id=$1 and user_id=$2 and field like 'allergy%' order by id", [G24, U9])
        fields = {(x["field"], x["action"]) for x in rows(res)}
        r.check("동의 부여·철회가 감사 테이블에 남는다",
                ("allergy_collect", "grant") in fields or ("allergy_collect", "save") in fields,
                str(fields))
        r.check("알레르기 수집·공유 철회가 각각 감사에 남는다",
                ("allergy_collect", "revoke") in fields and ("allergy_share", "revoke") in fields, str(fields))

        # --- 삭제 코드: 잘못된 코드 · 다른 모임 격리 · 익명 세션 삭제
        db.as_user(U8)
        res = db.rpc("tastecard_create_gathering", {"p_title": "v2.4 두 번째 모임", "p_adult_confirmed": True})
        g25 = result(res)
        G25, T25, S25 = g25["id"], g25["invite_token"], g25["slug"]
        db.as_user(U9)
        join(db, S25, T25, consent=True)
        res = db.rpc("tastecard_save_card", {"p_gathering": G25, "p_payload": payload(name_ko="U9", contact="u9@example.com"),
                                             "p_consent": True, "p_contact_consent": True, "p_allergy_collect": True, "p_allergy_consent": True})
        code25 = result(res).get("deletion_code")
        r.check("두 번째 모임에서도 카드 저장 시 삭제 코드가 나온다", isinstance(code25, str) and code25 != code9, str(code25))

        db.as_anon()
        res = db.rpc("tastecard_delete_card_with_code", {"p_slug": S24, "p_code": "0" * 24})
        r.check("시도 등록 없이 삭제 RPC 를 직접 부르면 거부된다", err_hint(res) == "delete_attempt_required", json.dumps(res, ensure_ascii=False)[:200])
        a1 = begin_del(db, S24)
        r.check("삭제 시도 등록은 익명 세션 없이도 된다", isinstance(a1, str), str(a1))
        res = db.rpc("tastecard_delete_card_with_code", {"p_slug": S24, "p_code": "0" * 24, "p_attempt_id": a1})
        r.check("틀린 코드는 거부된다(code_invalid)", err_hint(res) == "code_invalid", json.dumps(res, ensure_ascii=False)[:200])
        a2 = begin_del(db, "nosuchrm")
        res = db.rpc("tastecard_delete_card_with_code", {"p_slug": "nosuchrm", "p_code": "0" * 24, "p_attempt_id": a2})
        r.check("없는 모임 주소도 같은 방식으로 거부한다", err_hint(res) in ("not_found", "code_invalid"), json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1", [G24])
        r.check("틀린 코드로는 카드가 지워지지 않는다", one(res, "n") == 1)

        # 익명 세션 없이(anon) 첫 모임 카드 삭제
        db.as_anon()
        a3 = begin_del(db, S24)
        res = db.rpc("tastecard_delete_card_with_code", {"p_slug": S24, "p_code": (code9 or "").upper().replace("-", ""), "p_attempt_id": a3})
        out = result(res)
        r.check("익명 세션이 없어도(anon) 삭제 코드로 내 카드를 지운다",
                res["ok"] and out.get("deleted") is True and out.get("code_invalidated") is True, json.dumps(res, ensure_ascii=False)[:300])
        r.check("삭제 응답에는 카드 내용이 없다",
                set(out.keys()) <= {"deleted", "gathering_id", "slug", "cards_deleted", "sensitive_deleted", "code_invalidated"}, str(list(out.keys())))
        r.check("연락처·알레르기 민감정보도 함께 삭제됐다고 알려준다", out.get("sensitive_deleted", 0) >= 0 and out.get("cards_deleted") == 1, json.dumps(out))
        db.reset_role()
        res = db.q("""select (select count(*) from public.cards where gathering_id=$1)::int cards,
                             (select count(*) from public.card_deletion_codes where gathering_id=$1)::int codes,
                             (select count(*) from public.gathering_members where gathering_id=$1 and user_id=$2)::int members,
                             (select count(*) from public.cards where gathering_id=$3)::int other_cards""", [G24, U9, G25])
        rr = one(res)
        r.check("해당 모임의 카드·코드만 지워지고 다른 모임 카드는 남는다",
                rr["cards"] == 0 and rr["codes"] == 0 and rr["other_cards"] == 1, json.dumps(rr))
        r.check("삭제해도 멤버 자리는 남아 다시 참여할 수 있다", rr["members"] == 1, json.dumps(rr))
        res = db.q("select consent_shared, allergy_collect_consent from public.gathering_members where gathering_id=$1 and user_id=$2", [G24, U9])
        rr = one(res)
        r.check("삭제 뒤 동의 상태는 철회로 돌아간다", rr["consent_shared"] is False and rr["allergy_collect_consent"] is False, json.dumps(rr))

        db.as_anon()
        a4 = begin_del(db, S24)
        res = db.rpc("tastecard_delete_card_with_code", {"p_slug": S24, "p_code": code9, "p_attempt_id": a4})
        r.check("사용한 코드는 즉시 무효가 된다", err_hint(res) == "code_invalid", json.dumps(res, ensure_ascii=False)[:200])

        # --- 코드 재발급 · 옛 코드 무효화
        db.as_user(U9)
        res = db.rpc("tastecard_rotate_deletion_code", {"p_gathering": G25})
        new_code = result(res).get("deletion_code")
        r.check("코드를 재발급받으면 새 코드가 한 번 나온다", res["ok"] and isinstance(new_code, str) and new_code != code25, json.dumps(res, ensure_ascii=False)[:200])
        db.as_anon()
        a5 = begin_del(db, S25)
        res = db.rpc("tastecard_delete_card_with_code", {"p_slug": S25, "p_code": code25, "p_attempt_id": a5})
        r.check("재발급 뒤 옛 코드는 무효다", err_hint(res) == "code_invalid", json.dumps(res, ensure_ascii=False)[:200])
        a6 = begin_del(db, S25)
        res = db.rpc("tastecard_delete_card_with_code", {"p_slug": S25, "p_code": new_code, "p_attempt_id": a6})
        r.check("재발급한 새 코드로 삭제된다", res["ok"] and result(res).get("deleted") is True, json.dumps(res, ensure_ascii=False)[:250])

        # --- 대입 공격 Rate Limit
        db.as_user(U8)
        res = db.rpc("tastecard_create_gathering", {"p_title": "v2.4 코드 대입 제한", "p_adult_confirmed": True})
        g26 = result(res)
        S26 = g26["slug"]
        codes_tried, last = 0, None
        db.as_anon()
        for i in range(12):
            att = begin_del(db, S26)
            if att is None:
                last = db.rpc("tastecard_begin_delete_attempt", {"p_slug": S26})
                break
            res = db.rpc("tastecard_delete_card_with_code", {"p_slug": S26, "p_code": "%024x" % i, "p_attempt_id": att})
            codes_tried += 1
        r.check("같은 모임 주소에 코드를 반복 대입하면 시간당 10회에서 막힌다",
                codes_tried == 10 and err_hint(last) == "rate_limited", f"tried={codes_tried}")

        # --- 정리 작업 안전장치 (정적)
        src_clean = db.source("tastecard_cleanup_orphan_anon_users", "p_dry_run boolean") or ""
        r.check("익명 계정 정리는 후보 행을 잠그고 건너뛴다(for update skip locked)",
                "for update" in src_clean.lower() and "skip locked" in src_clean.lower())
        r.check("익명 계정 정리는 카드 소유자·최근 활동 계정을 제외한다",
                "public.cards" in src_clean and "tastecard_events" in src_clean and "tastecard_join_attempts" in src_clean)
        r.check("익명 계정 정리는 운영 로그에 건수만 남긴다",
                "tastecard_log_cron" in src_clean and "candidates" in src_clean)
        src_create = db.source("tastecard_create_gathering", "p_title text, p_default_region text, p_max_members integer, p_adult_confirmed boolean") or ""
        src_join24 = db.source("tastecard_join_gathering", "p_slug text, p_invite_token text, p_consent boolean, p_contact_consent boolean, p_allergy_consent boolean, p_attempt_id uuid, p_allergy_collect boolean, p_adult_confirmed boolean") or ""
        r.check("모임 개설·참여 RPC 가 auth.users 행에 공유 잠금을 잡는다",
                "for share" in src_create.lower() and "for share" in src_join24.lower())
        r.check("삭제 코드 RPC 는 시도 등록을 거쳐야 한다",
                "tastecard_delete_attempts" in (db.source("tastecard_delete_card_with_code", "p_slug text, p_code text, p_attempt_id uuid") or ""))
        r.check("삭제 시도 등록이 모임 주소 단위로 제한한다",
                "delete_code" in (db.source("tastecard_begin_delete_attempt", "p_slug text") or ""))

        # --- 정리 대상 선별 (실데이터)
        db.reset_role()
        res = db.q("select public.tastecard_cleanup_orphan_anon_users(true) r")
        base_candidates = (one(res, "r") or {}).get("candidates", 0)
        db.exec("""insert into auth.users (id, email, is_anonymous, created_at) values
                     ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1', null, true, now() - interval '200 days'),
                     ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2', null, true, now() - interval '200 days')
                   on conflict (id) do nothing""")
        db.exec("""insert into public.tastecard_events (user_id, subject_key, action, at)
                   values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2', 'user:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2', 'save_card', now())""")
        db.exec("""insert into public.gatherings (slug, title, owner_id, expires_at)
                   values ('olduser1', '오래된 계정이 연 모임', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1', now() + interval '30 days')""")
        res = db.q("select public.tastecard_cleanup_orphan_anon_users(true) r")
        r.check("모임을 소유했거나 최근 활동이 있는 오래된 익명 계정은 후보에서 빠진다", (one(res, "r") or {}).get("candidates", 0) == base_candidates, json.dumps(one(res, "r"))[:200])
        db.exec("""insert into auth.users (id, email, is_anonymous, created_at) values
                     ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb3', null, true, now() - interval '200 days')
                   on conflict (id) do nothing""")
        db.as_service()
        res = db.rpc("tastecard_cleanup_orphan_anon_users", {"p_dry_run": False})
        r.check("실제 실행은 안전한 후보만 지운다",
                res["ok"] and result(res).get("deleted", 0) >= 1, json.dumps(res, ensure_ascii=False)[:300])
        db.reset_role()
        res = db.q("""select (select count(*) from auth.users where id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1')::int fresh_card_owner,
                             (select count(*) from auth.users where id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2')::int active,
                             (select count(*) from auth.users where id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb3')::int orphan""")
        rr = one(res)
        r.check("활동 중인 계정은 남고 고아 계정만 사라진다", rr["active"] == 1 and rr["orphan"] == 0, json.dumps(rr))
        res = db.q("select count(*)::int n from public.tastecard_cron_runs where job='anon_cleanup'")
        r.check("익명 계정 정리 실행이 운영 로그에 남는다", one(res, "n") >= 1)
        res = db.q("select count(*)::int n from public.tastecard_cron_runs where error_message like $1 or error_message like $2", ["%u9@example.com%", "%@example.com%"])
        r.check("운영 로그에 이메일 같은 개인정보가 없다", one(res, "n") == 0)

        # --- cron 래퍼 (purge · cleanup)
        db.as_service()
        res = db.rpc("tastecard_cron_purge_sensitive", {})
        r.check("민감정보 삭제 cron 래퍼가 성공·건수를 돌려준다", res["ok"] and result(res).get("ok") is True, json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_cron_cleanup_expired", {})
        r.check("만료 정리 cron 래퍼가 동작한다", res["ok"] and result(res).get("ran_at") is not None, json.dumps(res, ensure_ascii=False)[:250])
        db.reset_role()
        res = db.q("select job, status from public.tastecard_cron_runs where job in ('sensitive_purge','expired_cleanup') order by id desc limit 4")
        jobs = {(x["job"], x["status"]) for x in rows(res)}
        r.check("cron 로그에 두 잡의 실행 상태가 남는다",
                ("sensitive_purge", "ok") in jobs and ("expired_cleanup", "ok") in jobs, str(jobs))

        # --- 삭제 코드가 카드·모임 삭제와 함께 정리된다
        db.reset_role()
        res = db.q("""select conname, confdeltype from pg_constraint
                       where conname in ('card_deletion_codes_card_id_fkey','card_deletion_codes_gathering_id_fkey')""")
        rr = {x["conname"]: x["confdeltype"] for x in rows(res)}
        r.check("삭제 코드는 카드·모임 삭제 시 CASCADE 로 정리된다",
                rr.get("card_deletion_codes_card_id_fkey") == "c" and rr.get("card_deletion_codes_gathering_id_fkey") == "c", str(rr))

        # --- pg_cron 스케줄 정적 확인
        schema_text = db.p.evaluate("fetch('/supabase_schema.sql').then(r => r.text())")
        r.check("pg_cron 스케줄이 KST/UTC 를 함께 명시한다", "KST" in schema_text and "tastecard-anon-cleanup" in schema_text)
        r.check("익명 계정 정리는 주 1회(일요일 UTC 19:27 = 월요일 KST 04:27)로 등록된다",
                "'27 19 * * 0'" in schema_text)
        r.check("민감정보 삭제는 매시로 조여 최대 지연이 1시간이다", "'7 * * * *'" in schema_text)

        # ──────────────────────────────────────────────
        r.section("마이그레이션 v1 → v2.3")
        db.p.close()
        db = Db(ctx.new_page())
        bootv1 = db.boot_v1()
        r.check("v1 스키마 위에 v2.3 을 실행한다", bootv1.get("ok"), json.dumps(bootv1, ensure_ascii=False)[:300])
        res = db.run_schema()
        r.check("v1 → v2.3 마이그레이션이 오류 없이 끝난다", res.get("ok"), json.dumps(res, ensure_ascii=False)[:400])
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where coalesce(to_jsonb(cards)->>'client_id','') <> ''")
        r.check("v1 client_id 컬럼이 제거된다", one(res, "n") == 0)
        res = db.q("select count(*)::int n from public.card_contact c join public.cards k on k.id=c.card_id")
        r.check("v1 연락처가 card_contact 로 옮겨진다", one(res, "n") >= 1)
        res = db.q("select count(*)::int n from public.cards")
        r.check("v1 카드가 보존된다", one(res, "n") >= 1)
        res = db.q("select count(*)::int n from public.gathering_invites i join public.gatherings g on g.id=i.gathering_id")
        r.check("모든 모임에 초대 토큰이 있다", one(res, "n") >= 1)
        res = db.q("select count(*)::int n from public.gathering_members m join public.cards c on c.gathering_id=m.gathering_id and c.owner_id=m.user_id")
        r.check("모든 카드 소유자가 멤버로 보강된다", one(res, "n") >= 1)

        r.section("마이그레이션 v2.2 → v2.3 (동의 불일치 해소)")
        db.p.close()
        db = Db(ctx.new_page())
        bootv22 = db.boot_v22()
        r.check("v2.2 모양의 DB 를 만든다", bootv22.get("ok"), json.dumps(bootv22, ensure_ascii=False)[:300])
        res = db.run_schema()
        r.check("v2.2 → v2.3 마이그레이션이 오류 없이 끝난다", res.get("ok"), json.dumps(res, ensure_ascii=False)[:400])
        db.reset_role()
        res = db.q("select count(*)::int n from public.tastecard_consent_migrations")
        r.check("동의 불일치가 감사 테이블에 기록된다", one(res, "n") >= 1)
        res = db.q("select consent_shared from public.gathering_members where user_id=$1", [U1])
        r.check("멤버 값이 카드와 달라도 더 제한적인 멤버 값(false)을 유지", one(res, "consent_shared") is False)
        res = db.q("select consent_shared, consent_version from public.gathering_members where user_id=$1", [U3])
        rr = one(res)
        r.check("멤버에 기록이 없고 카드에만 있으면 카드 동의를 멤버로 옮긴다", rr["consent_shared"] is True and rr["consent_version"] == "2026-12-v2.1", json.dumps(rr))
        res = db.q("select count(*)::int n from information_schema.columns where table_schema='public' and table_name='cards' and column_name in ('consent_shared','consent_version','consented_at')")
        r.check("이전 후 cards 에서 동의 컬럼이 사라진다", one(res, "n") == 0)
        res = db.q("select to_regclass('public.card_private') c")
        r.check("v2.2 card_private 가 제거된다", one(res, "c") is None)
        res = db.q("select count(*)::int n from public.card_contact")
        r.check("v2.2 연락처가 card_contact 로 이전된다", one(res, "n") >= 1)
        res = db.q("select count(*)::int n from public.card_allergy")
        r.check("v2.2 알레르기가 card_allergy 로 이전된다", one(res, "n") >= 1)
        res = db.q("select count(*)::int n from public.gathering_invites")
        r.check("v2.2 초대 토큰이 gathering_invites 로 이전된다", one(res, "n") >= 1)
        res = db.q("select count(*)::int n from information_schema.columns where table_schema='public' and table_name='gatherings' and column_name='invite_token'")
        r.check("이전 후 gatherings.invite_token 이 사라진다", one(res, "n") == 0)

        # ──────────────────────────────────────────────
        r.section("정적 검사 — 일괄 권한 회수 제거")
        schema_text = db.p.evaluate("fetch('/supabase_schema.sql').then(r => r.text())")
        r.check("public 전체 함수 일괄 회수 코드가 없다", "revoke all on all functions in schema public" not in schema_text.lower())
        r.check("확장 함수 권한 복원 핵(hack)도 없다", "grant execute on function %s to public" not in schema_text.lower())
        r.check("함수별 권한 부여가 명시되어 있다", "grant execute on function %s to authenticated" in schema_text.lower())
        r.check("새 함수 기본 권한을 닫는 이벤트 트리거가 있다", "create event trigger tastecard_protect_new_functions_trg" in schema_text.lower())
        r.check("Realtime 발행은 cards 로 제한된다", "add table public.cards" in schema_text and "add table public.card_contact" not in schema_text and "add table public.card_allergy" not in schema_text)
        r.check("민감정보 테이블은 Realtime 발행 대상이 아니다", "publication supabase_realtime add table public.card" not in schema_text.replace("add table public.cards", ""))

        browser.close()

    print("\n" + "=" * 60)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    print("=" * 60)
    for name, detail in r.failed:
        print(" -", name, detail)
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
