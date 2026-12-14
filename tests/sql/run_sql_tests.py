#!/usr/bin/env python3
"""TasteCard — Supabase 스키마(v2.1) 검증.

실제 PostgreSQL 엔진(PGlite, WASM)에 supabase_schema.sql 을 그대로 실행하고
v1 잔재 제거 · RLS · 개인정보 동의/철회 · 알레르기 모순 · 트랜잭션 잠금 ·
멤버 관리 · 권한(service_role) 을 확인합니다.
Supabase 의 auth 스키마(auth.uid)와 anon/authenticated/service_role 역할을 흉내 냅니다.

실행:
    python3 tests/sql/run_sql_tests.py            # 서버가 8811 에 떠 있어야 함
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

ALLERGY_CONFLICT = "알레르기 항목과 알레르기 없음이 동시에 지정될 수 없습니다"
CONSENT_REQUIRED = "개인정보 모임방 내 공유 동의가 필요합니다"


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
            print(f"  FAIL  {name}  {detail}")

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

    def run_schema(self):
        return self.p.evaluate("window.TC.runSchema()")

    def exec(self, sql):
        return self.p.evaluate("(s) => window.TC.exec(s)", sql)

    def q(self, sql, params=None):
        return self.p.evaluate("([s,p]) => window.TC.query(s,p)", [sql, params or []])

    def as_user(self, uid):
        return self.p.evaluate("(u) => window.TC.asUser(u)", uid)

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


def rows(res):
    return res.get("rows") or []


def one(res, key=None):
    r = rows(res)
    if not r:
        return None
    return r[0][key] if key else r[0]


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context()
        db = Db(ctx.new_page())

        # ──────────────────────────────────────────────
        r.section("스키마 실행 (v2.1)")
        boot = db.boot()
        r.check("supabase_schema.sql 이 PostgreSQL 에서 오류 없이 실행된다", boot.get("ok"), json.dumps(boot, ensure_ascii=False))
        if not boot.get("ok"):
            print("스키마 실행 실패 — 이후 테스트를 건너뜁니다.")
            sys.exit(1)

        boot2 = db.run_schema()
        r.check("같은 스키마를 다시 실행해도 안전하다(idempotent)", boot2.get("ok"), json.dumps(boot2, ensure_ascii=False)[:300])

        # ──────────────────────────────────────────────
        r.section("v1 잔재 제거 · 함수 시그니처")
        sigs = db.signatures("tastecard_save_card")
        r.check("save_card 는 v2.1 시그니처 하나만 남는다",
                sigs == ["p_gathering uuid, p_payload jsonb, p_consent boolean"], str(sigs))
        sigs = db.signatures("tastecard_delete_card")
        r.check("delete_card 도 uuid 하나만 남는다", sigs == ["p_id uuid"], str(sigs))
        res = db.q("""select to_regprocedure('public.tastecard_save_card(uuid,text,jsonb)') v1,
                             to_regprocedure('public.tastecard_delete_card(uuid,text)') v1d,
                             to_regprocedure('public.tastecard_save_card(uuid,jsonb)') old2""")
        rr = one(res)
        r.check("v1/v2 초기 시그니처가 존재하지 않는다", rr["v1"] is None and rr["v1d"] is None and rr["old2"] is None, json.dumps(rr))
        res = db.q("""select count(*)::int n from information_schema.columns
                       where table_schema='public' and table_name='cards' and column_name='client_id'""")
        r.check("cards.client_id 컬럼이 제거된다", one(res, "n") == 0, json.dumps(res))
        res = db.q("""select column_name from information_schema.columns
                       where table_schema='public' and table_name='cards' order by 1""")
        cols = [x["column_name"] for x in rows(res)]
        r.check("cards 에 연락처·알레르기 컬럼이 없다(민감정보 분리)", not any(c in cols for c in ("contact", "allergies", "allergy_none")), str(cols))
        res = db.q("select column_name from information_schema.columns where table_schema='public' and table_name='card_private' order by 1")
        pcols = [x["column_name"] for x in rows(res)]
        r.check("card_private 에 연락처·알레르기가 있다", all(c in pcols for c in ("contact", "allergies", "allergy_none")), str(pcols))
        res = db.q("""select count(*)::int n from information_schema.columns
                       where table_schema='public' and table_name='gathering_members'
                         and column_name in ('consent_shared','consent_version','consented_at')""")
        r.check("gathering_members 에 동의 3컬럼이 있다", one(res, "n") == 3, json.dumps(res))

        # ──────────────────────────────────────────────
        r.section("테이블 · 권한")
        res = db.q("""
            select
              has_table_privilege('authenticated','public.cards','SELECT') as auth_cards_select,
              has_table_privilege('authenticated','public.cards','INSERT') as auth_cards_insert,
              has_table_privilege('authenticated','public.cards','UPDATE') as auth_cards_update,
              has_table_privilege('authenticated','public.cards','DELETE') as auth_cards_delete,
              has_table_privilege('anon','public.cards','SELECT') as anon_cards_select,
              has_table_privilege('anon','public.card_private','SELECT') as anon_priv_select,
              has_table_privilege('authenticated','public.card_private','SELECT') as auth_priv_select,
              has_table_privilege('authenticated','public.cards_view','SELECT') as auth_view_select,
              has_table_privilege('anon','public.cards_view','SELECT') as anon_view_select,
              has_table_privilege('anon','public.gatherings','SELECT') as anon_gatherings_select,
              has_table_privilege('authenticated','public.gatherings','INSERT') as auth_gatherings_insert,
              has_function_privilege('authenticated','public.tastecard_save_card(uuid,jsonb,boolean)','EXECUTE') as auth_save,
              has_function_privilege('anon','public.tastecard_save_card(uuid,jsonb,boolean)','EXECUTE') as anon_save,
              has_function_privilege('anon','public.tastecard_create_gathering(text,text,int)','EXECUTE') as anon_create,
              has_function_privilege('anon','public.tastecard_join_gathering(text,text,boolean)','EXECUTE') as anon_join,
              has_function_privilege('anon','public.tastecard_clean_text(text,int)','EXECUTE') as anon_clean,
              has_function_privilege('anon','public.tastecard_cleanup_expired()','EXECUTE') as anon_cleanup,
              has_function_privilege('authenticated','public.tastecard_cleanup_expired()','EXECUTE') as auth_cleanup,
              has_function_privilege('service_role','public.tastecard_cleanup_expired()','EXECUTE') as svc_cleanup
        """)
        row = one(res)
        r.check("authenticated 는 카드 SELECT 가능", row["auth_cards_select"] is True)
        r.check("authenticated 는 카드 INSERT/UPDATE/DELETE 권한 없음", row["auth_cards_insert"] is False and row["auth_cards_update"] is False and row["auth_cards_delete"] is False)
        r.check("anon 은 cards/card_private/gatherings SELECT 권한 없음",
                row["anon_cards_select"] is False and row["anon_priv_select"] is False and row["anon_gatherings_select"] is False)
        r.check("authenticated 는 card_private·cards_view SELECT 가능", row["auth_priv_select"] is True and row["auth_view_select"] is True)
        r.check("anon 은 cards_view 도 볼 수 없다", row["anon_view_select"] is False)
        r.check("authenticated 는 모임 INSERT 권한 없음(RPC 전용)", row["auth_gatherings_insert"] is False)
        r.check("RPC EXECUTE 는 authenticated 에게만", row["auth_save"] is True and row["anon_save"] is False)
        r.check("create/join/clean_text RPC 도 anon 불가", row["anon_create"] is False and row["anon_join"] is False and row["anon_clean"] is False)
        r.check("cleanup_expired 는 service_role 전용",
                row["auth_cleanup"] is False and row["anon_cleanup"] is False and row["svc_cleanup"] is True, json.dumps(row))

        res = db.q("""
            select tablename, cmd, count(*)::int as n
              from pg_policies
             where schemaname='public' and tablename in ('cards','gatherings','gathering_members','card_private','gathering_bans')
             group by 1,2 order by 1,2
        """)
        pol = {(x["tablename"], x["cmd"]): x["n"] for x in rows(res)}
        r.check("cards 정책은 SELECT 1개뿐(쓰기 정책 없음)",
                pol.get(("cards", "SELECT")) == 1 and ("cards", "INSERT") not in pol and ("cards", "UPDATE") not in pol and ("cards", "DELETE") not in pol, str(pol))
        r.check("gatherings 정책도 SELECT 1개뿐", pol.get(("gatherings", "SELECT")) == 1 and ("gatherings", "INSERT") not in pol, str(pol))
        r.check("gathering_members 는 SELECT 1개", pol.get(("gathering_members", "SELECT")) == 1 and ("gathering_members", "INSERT") not in pol, str(pol))
        r.check("card_private 는 SELECT 1개(쓰기 정책 없음)", pol.get(("card_private", "SELECT")) == 1 and ("card_private", "INSERT") not in pol, str(pol))
        r.check("gathering_bans 는 SELECT/DELETE 만",
                pol.get(("gathering_bans", "SELECT")) == 1 and pol.get(("gathering_bans", "DELETE")) == 1
                and ("gathering_bans", "INSERT") not in pol and ("gathering_bans", "UPDATE") not in pol, str(pol))

        res = db.q("""select count(*)::int n from pg_proc p join pg_namespace n2 on n2.oid = p.pronamespace
                       where n2.nspname='public' and has_function_privilege('anon', p.oid, 'EXECUTE')""")
        r.check("public 스키마의 어떤 함수도 anon 이 실행할 수 없다", one(res, "n") == 0, json.dumps(res))

        # ──────────────────────────────────────────────
        r.section("익명 세션 · 모임방 생성")
        db.as_user(None)
        res = db.rpc("tastecard_create_gathering", {"p_title": "세션없음"})
        r.check("JWT 없이(anon) 생성 RPC 호출은 차단", not res["ok"] and err_hint(res) == "no_session", json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U1)
        res = db.rpc("tastecard_create_gathering", {"p_title": "연말 와인 모임", "p_default_region": "서초 · 강남"})
        r.check("방장이 모임방을 만든다", res["ok"], json.dumps(res, ensure_ascii=False)[:300])
        g1 = one(res, "result")
        r.check("초대 토큰이 발급된다(32자)", isinstance(g1.get("invite_token"), str) and len(g1["invite_token"]) == 32, str(g1.get("invite_token"))[:20])
        r.check("슬러그 8자 · 상태 active · 역할 host", len(g1["slug"]) == 8 and g1["status"] == "active" and g1["role"] == "host", str(g1))
        r.check("만료가 30일 뒤로 잡힌다", g1["expires_at"] is not None and g1["max_members"] == 30)
        G1, TOK1, SLUG1 = g1["id"], g1["invite_token"], g1["slug"]

        db.reset_role()
        res = db.q("select role, consent_shared, consent_version, consented_at from public.gathering_members where gathering_id=$1", [G1])
        rr = one(res)
        r.check("방장이 gathering_members 에 host 로 등록된다", rr["role"] == "host", json.dumps(rr))
        r.check("방장은 모임 생성만으로 자동 동의되지 않는다", rr["consent_shared"] is False and rr["consent_version"] is None, json.dumps(rr))

        # ──────────────────────────────────────────────
        r.section("모임 개설 Rate Limit (24시간 5개)")
        db.as_user(U2)
        ok_count, last = 0, None
        for i in range(6):
            res = db.rpc("tastecard_create_gathering", {"p_title": f"스팸 {i}"})
            if res["ok"]:
                ok_count += 1
            else:
                last = res
        r.check("24시간 5개까지 생성되고 6번째는 거부", ok_count == 5 and err_hint(last) == "rate_limited", f"ok={ok_count} last={json.dumps(last, ensure_ascii=False)[:160]}")

        r.section("입력 검증 (제목)")
        db.as_user(U3)
        res = db.rpc("tastecard_create_gathering", {"p_title": "   "})
        r.check("빈 제목은 title_required", err_hint(res) == "title_required", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_create_gathering", {"p_title": "가" * 81})
        r.check("81자 제목은 거부(too_long)", not res["ok"] and err_hint(res) == "too_long", json.dumps(res, ensure_ascii=False)[:200])

        # ──────────────────────────────────────────────
        r.section("RLS — 멤버만 모임방/카드를 본다")
        db.as_user(U4)
        res = db.q("select count(*)::int n from public.gatherings")
        r.check("비멤버는 gatherings 0행", one(res, "n") == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.cards")
        r.check("비멤버는 cards 0행", one(res, "n") == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.cards_view")
        r.check("비멤버는 cards_view 0행", one(res, "n") == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.card_private")
        r.check("비멤버는 card_private 0행", one(res, "n") == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.gatherings where slug=$1", [SLUG1])
        r.check("비멤버는 특정 모임 슬러그도 조회 불가", one(res, "n") == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.gathering_members")
        r.check("비멤버는 멤버 목록도 0행", one(res, "n") == 0, json.dumps(res))

        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": "deadbeef" * 4, "p_consent": True})
        r.check("틀린 토큰은 invalid_token", not res["ok"] and err_hint(res) == "invalid_token", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": "", "p_consent": True})
        r.check("토큰 없이 입장 불가", not res["ok"] and err_hint(res) == "invalid_token", json.dumps(res, ensure_ascii=False)[:200])

        # ──────────────────────────────────────────────
        r.section("개인정보 공유 동의 (서버 강제)")
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": False})
        r.check("동의 없이도 초대 토큰으로 입장은 된다", res["ok"] and one(res, "result")["consent_shared"] is False, json.dumps(res, ensure_ascii=False)[:250])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload()})
        r.check("동의 없이 카드 저장은 거부(consent_required)",
                not res["ok"] and err_hint(res) == "consent_required" and CONSENT_REQUIRED in err_msg(res), json.dumps(res, ensure_ascii=False)[:250])
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1", [G1])
        r.check("거부된 저장은 카드를 만들지 않는다", one(res, "n") == 0, json.dumps(res))

        db.as_user(U4)
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True})
        r.check("재입장은 멱등(오류 없음)", res["ok"] and one(res, "result")["role"] == "guest", json.dumps(res, ensure_ascii=False)[:200])

        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(), "p_consent": True})
        r.check("동의를 주면 저장된다", res["ok"], json.dumps(res, ensure_ascii=False)[:300])
        card1 = one(res, "result")
        r.check("주류 취향이 저장된다", card1.get("drink_preferences") == ["와인", "사케"] and card1.get("no_alcohol") is False, json.dumps(card1.get("drink_preferences"), ensure_ascii=False))
        r.check("RPC 응답에 민감정보가 함께 돌아온다", card1.get("contact") == "" and card1.get("allergies") == ["갑각류"], json.dumps({k: card1.get(k) for k in ("contact", "allergies")}, ensure_ascii=False))
        r.check("schema_version=2 · owner_id=JWT uid", card1.get("schema_version") == 2 and card1.get("owner_id") == U4)
        db.reset_role()
        res = db.q("select consent_shared, consent_version, consented_at from public.gathering_members where gathering_id=$1 and user_id=$2", [G1, U4])
        rr = one(res)
        r.check("동의 시각·문구 버전이 기록된다",
                rr["consent_shared"] is True and rr["consent_version"] == "2026-12-v2.1" and rr["consented_at"] is not None, json.dumps(rr, default=str))
        res = db.q("select contact, allergies, allergy_none from public.card_private")
        r.check("연락처·알레르기는 card_private 에 저장된다", one(res) is not None, json.dumps(res))

        r.section("방장도 첫 카드 저장 때 동의해야 한다")
        db.as_user(U1)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="방장")})
        r.check("방장의 동의 없는 첫 저장은 거부", not res["ok"] and err_hint(res) == "consent_required", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="방장", contact="host@example.com"), "p_consent": True})
        r.check("방장이 동의하면 저장된다", res["ok"], json.dumps(res, ensure_ascii=False)[:200])

        # ──────────────────────────────────────────────
        r.section("동의 철회 · 조회 필터링")
        db.as_user(U5)
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True})
        r.check("세 번째 멤버가 동의와 함께 입장", res["ok"] and one(res, "result")["consent_shared"] is True, json.dumps(res, ensure_ascii=False)[:200])
        res = db.q("select name_ko, contact, allergies from public.cards_view order by name_ko")
        seen = {x["name_ko"]: x for x in rows(res)}
        r.check("동의한 멤버끼리는 연락처·알레르기가 보인다",
                seen.get("방장", {}).get("contact") == "host@example.com" and seen.get("김소영", {}).get("allergies") == ["갑각류"],
                json.dumps(seen, ensure_ascii=False)[:300])

        db.as_user(U1)
        res = db.rpc("tastecard_revoke_consent", {"p_gathering": G1})
        r.check("본인 동의를 철회한다", res["ok"] and one(res, "result")["consent_shared"] is False, json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1 and owner_id=$2 and consent_shared = false", [G1, U1])
        r.check("철회가 카드에도 표시된다", one(res, "n") == 1, json.dumps(res))

        db.as_user(U5)
        res = db.q("select name_ko, contact, allergies, allergy_none from public.cards_view order by name_ko")
        masked = {x["name_ko"]: x for x in rows(res)}
        r.check("철회하면 다른 멤버에게 연락처가 빈 값", masked.get("방장", {}).get("contact") == "", json.dumps(masked.get("방장"), ensure_ascii=False))
        r.check("철회하면 다른 멤버에게 알레르기가 빈 배열", masked.get("방장", {}).get("allergies") == [], json.dumps(masked.get("방장"), ensure_ascii=False))
        r.check("내 카드는 그대로 보인다", masked.get("김소영", {}).get("allergies") == ["갑각류"], json.dumps(masked.get("김소영"), ensure_ascii=False))
        res = db.q("select count(*)::int n from public.card_private")
        r.check("card_private 직접 조회도 동의 범위로 제한된다", one(res, "n") == 1, json.dumps(res))

        db.as_user(U1)
        res = db.q("select name_ko, contact, allergies from public.cards_view order by name_ko")
        mine = {x["name_ko"]: x for x in rows(res)}
        r.check("철회해도 내 카드 내용은 지워지지 않고 나에게 보인다",
                mine.get("방장", {}).get("contact") == "host@example.com" and mine.get("방장", {}).get("allergies") == ["갑각류"],
                json.dumps(mine, ensure_ascii=False)[:300])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="방장")})
        r.check("철회 후에는 다시 동의해야 저장된다", not res["ok"] and err_hint(res) == "consent_required", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True})
        r.check("다시 동의할 수 있다", res["ok"] and one(res, "result")["consent_shared"] is True, json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U4)
        res = db.q("select count(*)::int n from public.gathering_members")
        r.check("게스트는 자기 멤버십 1행만 본다", one(res, "n") == 1, json.dumps(res))
        db.as_user(U1)
        res = db.q("select count(*)::int n from public.gathering_members")
        r.check("방장은 모임의 멤버 목록을 모두 본다", one(res, "n") >= 2, json.dumps(res))

        db.as_user(U6)
        res = db.rpc("tastecard_revoke_consent", {"p_gathering": G1})
        r.check("비멤버는 동의를 철회할 수 없다", not res["ok"] and err_hint(res) == "not_member", json.dumps(res, ensure_ascii=False)[:200])

        # ──────────────────────────────────────────────
        r.section("알레르기 모순 — 데이터 유실 없이 거부")
        db.as_user(U5)
        before = db.q("select allergies, allergy_none from public.cards_view where owner_id=$1", [U5])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergies=["땅콩"], allergy_none=True), "p_consent": True})
        r.check("알레르기 항목 + '없음' 동시 입력은 22023 으로 거부",
                not res["ok"] and err_code(res) == "22023" and ALLERGY_CONFLICT in err_msg(res), json.dumps(res, ensure_ascii=False)[:250])
        r.check("거부 시 hint=allergy_conflict", err_hint(res) == "allergy_conflict", err_hint(res))
        after = db.q("select allergies, allergy_none from public.cards_view where owner_id=$1", [U5])
        r.check("거부된 요청은 기존 데이터를 그대로 둔다(유실 없음)", rows(before) == rows(after), f"before={rows(before)} after={rows(after)}")

        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergies=[], allergy_none=True), "p_consent": True})
        r.check("항목 없이 '없음'만이면 저장된다", res["ok"] and one(res, "result")["allergy_none"] is True, json.dumps(res, ensure_ascii=False)[:200])
        res = db.runtime if False else db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergies=["땅콩", "새우"], allergy_none=False), "p_consent": True})
        r.check("항목만 있으면 allergy_none 은 꺼진 채 저장", res["ok"] and one(res, "result")["allergy_none"] is False and one(res, "result")["allergies"] == ["땅콩", "새우"], json.dumps(res["rows"][0]["result"], ensure_ascii=False)[:200])

        r.section("'술을 마시지 않아요' + 논알코올")
        res = db.rpc("tastecard_save_card", {"p_gathering": G1,
                                            "p_payload": payload(no_alcohol=True, drink_preferences=["논알코올", "위스키", "무알코올 맥주"]),
                                            "p_consent": True})
        c = one(res, "result")
        r.check("no_alcohol=true 면 주류는 제거되고 논알코올 계열은 남는다",
                c["no_alcohol"] is True and c["drink_preferences"] == ["논알코올", "무알코올 맥주"], json.dumps(c["drink_preferences"], ensure_ascii=False))
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(no_alcohol=False, drink_preferences=["맥주"]), "p_consent": True})
        c = one(res, "result")
        r.check("주류를 고르면 no_alcohol 은 꺼진다", c["no_alcohol"] is False and c["drink_preferences"] == ["맥주"], json.dumps({k: c[k] for k in ("no_alcohol", "drink_preferences")}, ensure_ascii=False))
        db.reset_role()
        res = db.q("select public.tastecard_only_non_alcohol(array['소주','논알코올','무알코올 칵테일','Non-Alcohol Beer']) v")
        r.check("only_non_alcohol 헬퍼가 논알코올 계열만 남긴다", one(res, "v") == ["논알코올", "무알코올 칵테일", "Non-Alcohol Beer"], json.dumps(rows(res), ensure_ascii=False))

        # ──────────────────────────────────────────────
        r.section("동시성 — 트랜잭션 잠금")
        src = db.source("tastecard_join_gathering", "p_slug text, p_invite_token text, p_consent boolean")
        r.check("join_gathering 이 정원 검사 전에 행을 잠근다(FOR UPDATE)", src and "for update" in src.lower(), (src or "")[:200])
        r.check("join_gathering 잠금이 slug 조회에 걸려 있다", src and "where slug = v_slug for update" in src.lower(), (src or "")[:400])
        src2 = db.source("tastecard_rate_check", "p_user uuid, p_action text, p_limit integer, p_window interval")
        r.check("rate_check 가 advisory 트랜잭션 잠금으로 원자화된다", src2 and "pg_advisory_xact_lock" in src2.lower(), (src2 or "")[:200])
        r.check("rate_check 잠금 키가 사용자+행동 단위", src2 and "hashtextextended" in src2.lower(), (src2 or "")[:200])
        src3 = db.source("tastecard_save_card", "p_gathering uuid, p_payload jsonb, p_consent boolean")
        r.check("save_card 도 Rate Limit 을 먼저 통과한다", src3 and "tastecard_rate_check(v_uid, 'save_card'" in src3, (src3 or "")[:200])

        r.section("정원 (max_members)")
        db.as_user(U1)
        res = db.rpc("tastecard_create_gathering", {"p_title": "정원 2명", "p_max_members": 2})
        g3 = one(res, "result")
        r.check("max_members 를 지정해 만들 수 있다", g3["max_members"] == 2, str(g3.get("max_members")))
        db.as_user(U2)
        res = db.rpc("tastecard_join_gathering", {"p_slug": g3["slug"], "p_invite_token": g3["invite_token"], "p_consent": True})
        r.check("정원 2명 중 두 번째까지는 입장", res["ok"], json.dumps(res, ensure_ascii=False)[:160])
        db.as_user(U6)
        res = db.rpc("tastecard_join_gathering", {"p_slug": g3["slug"], "p_invite_token": g3["invite_token"], "p_consent": True})
        r.check("정원이 차면 gathering_full", not res["ok"] and err_hint(res) == "gathering_full", json.dumps(res, ensure_ascii=False)[:160])
        db.reset_role()
        res = db.q("select count(*)::int n from public.gathering_members where gathering_id=$1", [g3["id"]])
        r.check("정원 초과 입장이 멤버 수를 넘기지 않는다", one(res, "n") == 2, json.dumps(res))

        # ──────────────────────────────────────────────
        r.section("초대 토큰 재발급 · 참석자 내보내기 · 탈퇴")
        db.as_user(U1)
        res = db.rpc("tastecard_rotate_invite_token", {"p_gathering": G1})
        r.check("방장이 초대 토큰을 재발급한다", res["ok"] and one(res, "result")["invite_token"] != TOK1, json.dumps(res, ensure_ascii=False)[:200])
        NEWTOK = one(res, "result")["invite_token"]
        db.as_user(U7)
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True})
        r.check("이전 토큰은 무효가 된다", not res["ok"] and err_hint(res) == "invalid_token", json.dumps(res, ensure_ascii=False)[:160])
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": NEWTOK, "p_consent": True})
        r.check("새 토큰으로는 입장된다", res["ok"], json.dumps(res, ensure_ascii=False)[:160])

        res = db.rpc("tastecard_rotate_invite_token", {"p_gathering": G1})
        r.check("게스트는 토큰을 재발급할 수 없다", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:160])
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U4})
        r.check("게스트는 참석자를 내보낼 수 없다", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U1)
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U1})
        r.check("방장은 자신을 내보낼 수 없다", not res["ok"] and err_hint(res) == "cannot_kick_host", json.dumps(res, ensure_ascii=False)[:160])
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U7})
        r.check("방장이 참석자를 내보낸다", res["ok"] and one(res, "result")["removed_user"] == U7, json.dumps(res, ensure_ascii=False)[:200])
        db.as_user(U7)
        res = db.q("select count(*)::int n from public.gatherings")
        r.check("내보내진 사람은 모임을 볼 수 없다", one(res, "n") == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.cards")
        r.check("내보내진 사람은 카드도 볼 수 없다", one(res, "n") == 0, json.dumps(res))

        # 내보내기 시 그 사람 카드도 삭제
        db.as_user(U6)
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": NEWTOK, "p_consent": True})
        if res["ok"]:
            db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="내보낼사람"), "p_consent": True})
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1 and owner_id=$2", [G1, U6])
        r.check("내보내기 전 카드가 있다", one(res, "n") == 1, json.dumps(res))
        db.as_user(U1)
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U6})
        r.check("내보내면 카드도 함께 삭제된다", res["ok"] and one(res, "result")["cards_deleted"] == 1, json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select count(*)::int n from public.card_private where owner_id=$1 and gathering_id=$2", [U6, G1])
        r.check("card_private 도 함께 삭제(cascade)", one(res, "n") == 0, json.dumps(res))

        db.as_user(U1)
        res = db.rpc("tastecard_kick_member", {"p_gathering": G1, "p_target_user": U6})
        r.check("없는 참석자를 내보내면 target_not_member", not res["ok"] and err_hint(res) == "target_not_member", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U1)
        res = db.rpc("tastecard_leave_gathering", {"p_gathering": G1})
        r.check("방장은 탈퇴할 수 없다", not res["ok"] and err_hint(res) == "host_cannot_leave", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U5)
        res = db.rpc("tastecard_leave_gathering", {"p_gathering": G1})
        r.check("게스트가 스스로 탈퇴한다", res["ok"] and one(res, "result")["left"] is True, json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("""select (select count(*) from public.gathering_members where gathering_id=$1 and user_id=$2)::int m,
                            (select count(*) from public.cards where gathering_id=$1 and owner_id=$2)::int c""", [G1, U5])
        rr = one(res)
        r.check("탈퇴 시 멤버십과 내 카드가 삭제된다", rr["m"] == 0 and rr["c"] == 0, json.dumps(rr))

        # ──────────────────────────────────────────────
        r.section("강제 퇴장 → 재입장 영구 차단 (gathering_bans)")
        db.as_user(U4)
        res = db.rpc("tastecard_create_gathering", {"p_title": "차단 정책 모임", "p_max_members": 10})
        r.check("차단 테스트용 모임을 만든다", res["ok"], json.dumps(res, ensure_ascii=False)[:200])
        gb = one(res, "result")
        GB, GB_TOK, GB_SLUG = gb["id"], gb["invite_token"], gb["slug"]

        db.reset_role()
        res = db.q("""select column_name, is_nullable from information_schema.columns
                       where table_schema='public' and table_name='gathering_bans' order by ordinal_position""")
        bcols = {x["column_name"]: x["is_nullable"] for x in rows(res)}
        r.check("gathering_bans 에 네 컬럼(gathering_id·user_id·banned_at·banned_by)이 있다",
                set(bcols) == {"gathering_id", "user_id", "banned_at", "banned_by"}, str(bcols))
        r.check("banned_at 은 NOT NULL(기본값 now())", bcols.get("banned_at") == "NO", str(bcols))
        res = db.q("""select a.attname from pg_constraint c
                       join pg_attribute a on a.attrelid = c.conrelid and a.attnum = any(c.conkey)
                      where c.conrelid = 'public.gathering_bans'::regclass and c.contype = 'p' order by 1""")
        r.check("기본키는 (gathering_id, user_id)", [x["attname"] for x in rows(res)] == ["gathering_id", "user_id"], json.dumps(rows(res)))
        res = db.q("""select confdeltype from pg_constraint
                      where conrelid='public.gathering_bans'::regclass and contype='f'""")
        r.check("gatherings 를 참조하고 삭제 시 cascade", [x["confdeltype"] for x in rows(res)] == ["c"], json.dumps(rows(res)))
        res = db.q("select relrowsecurity from pg_class where oid='public.gathering_bans'::regclass")
        r.check("gathering_bans RLS 가 켜져 있다", one(res, "relrowsecurity") is True, json.dumps(rows(res)))
        res = db.q("""select has_table_privilege('authenticated','public.gathering_bans','SELECT') s,
                            has_table_privilege('authenticated','public.gathering_bans','DELETE') d,
                            has_table_privilege('authenticated','public.gathering_bans','INSERT') i,
                            has_table_privilege('anon','public.gathering_bans','SELECT') a""")
        row = one(res)
        r.check("차단 목록 권한: authenticated SELECT/DELETE 만, INSERT·anon 없음",
                row["s"] is True and row["d"] is True and row["i"] is False and row["a"] is False, json.dumps(row))
        res = db.q("""select has_function_privilege('authenticated','public.tastecard_unban_member(uuid,uuid)','EXECUTE') a,
                            has_function_privilege('anon','public.tastecard_unban_member(uuid,uuid)','EXECUTE') b""")
        row = one(res)
        r.check("unban RPC 는 authenticated 만 실행 가능", row["a"] is True and row["b"] is False, json.dumps(row))

        # 참석자 입장 + 카드
        db.as_user(U5)
        res = db.rpc("tastecard_join_gathering", {"p_slug": GB_SLUG, "p_invite_token": GB_TOK, "p_consent": True})
        r.check("참석자가 차단 테스트 모임에 입장", res["ok"], json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_save_card", {"p_gathering": GB, "p_payload": payload(name_ko="차단될사람"), "p_consent": True})
        r.check("참석자가 카드를 남긴다", res["ok"], json.dumps(res, ensure_ascii=False)[:200])

        # 일반 참석자·비멤버는 차단 목록에 접근할 수 없다
        res = db.q("select count(*)::int n from public.gathering_bans")
        r.check("일반 참석자는 차단 목록을 볼 수 없다(RLS 0행)", one(res, "n") == 0, json.dumps(res))
        db.as_user(U7)
        res = db.q("select count(*)::int n from public.gathering_bans")
        r.check("비멤버도 차단 목록 0행", one(res, "n") == 0, json.dumps(res))

        # 내보내기 → 차단 등록 + 카드·민감정보·멤버십 삭제
        db.as_user(U4)
        res = db.rpc("tastecard_kick_member", {"p_gathering": GB, "p_target_user": U5})
        r.check("내보내기 응답에 banned=true 가 포함된다", res["ok"] and one(res, "result").get("banned") is True,
                json.dumps(res, ensure_ascii=False)[:250])
        db.reset_role()
        res = db.q("select user_id, banned_by, banned_at from public.gathering_bans where gathering_id=$1", [GB])
        br = one(res)
        r.check("차단 행에 대상·방장·시각이 기록된다",
                br is not None and br["user_id"] == U5 and br["banned_by"] == U4 and br["banned_at"] is not None,
                json.dumps(br, default=str, ensure_ascii=False))
        res = db.q("""
            select (select count(*) from public.cards where gathering_id=$1 and owner_id=$2)::int c,
                   (select count(*) from public.card_private where gathering_id=$1 and owner_id=$2)::int p,
                   (select count(*) from public.gathering_members where gathering_id=$1 and user_id=$2)::int m
        """, [GB, U5])
        rr = one(res)
        r.check("같은 트랜잭션에서 카드·card_private·멤버십이 모두 지워진다",
                rr["c"] == 0 and rr["p"] == 0 and rr["m"] == 0, json.dumps(rr))

        # 재입장 거부 — 같은 토큰
        db.as_user(U5)
        res = db.rpc("tastecard_join_gathering", {"p_slug": GB_SLUG, "p_invite_token": GB_TOK, "p_consent": True})
        r.check("내보낸 사람은 같은 초대 토큰으로 재입장할 수 없다",
                not res["ok"] and err_hint(res) == "member_banned", json.dumps(res, ensure_ascii=False)[:250])
        r.check("차단 오류는 42501 + '내보내진 사용자는 재입장할 수 없습니다'",
                err_code(res) == "42501" and "내보내진 사용자는 재입장할 수 없습니다" in err_msg(res),
                f"{err_code(res)} / {err_msg(res)}")
        res = db.q("select count(*)::int n from public.gatherings where id=$1", [GB])
        r.check("차단된 사용자는 모임방을 볼 수 없다", one(res, "n") == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.gathering_bans")
        r.check("차단된 사용자도 차단 목록은 볼 수 없다", one(res, "n") == 0, json.dumps(res))

        # RLS 기능 검증: 직접 테이블 조작으로 차단을 풀거나 걸 수 없다
        di = db.exec("delete from public.gathering_bans where gathering_id = '%s'::uuid" % GB)
        r.check("차단된 사용자가 직접 DELETE 해도 지워지지 않는다(RLS 0행)",
                di.get("ok") is True and all((x.get("affected") or 0) == 0 for x in (di.get("results") or [])),
                json.dumps(di, ensure_ascii=False)[:200])
        ins = db.exec("insert into public.gathering_bans (gathering_id, user_id, banned_by) values ('%s'::uuid,'%s'::uuid,'%s'::uuid)" % (GB, U7, U7))
        r.check("일반 사용자는 차단을 직접 INSERT 할 수 없다(권한 없음)",
                ins.get("ok") is False and "permission denied" in json.dumps(ins, ensure_ascii=False).lower(),
                json.dumps(ins, ensure_ascii=False)[:200])
        db.as_user(U4)
        res = db.q("select count(*)::int n from public.gathering_bans where gathering_id=$1", [GB])
        r.check("RLS 로 막힌 조작 후에도 차단 기록은 그대로다", one(res, "n") == 1, json.dumps(res))

        # 토큰을 재발급해도 차단 유지
        db.as_user(U4)
        res = db.rpc("tastecard_rotate_invite_token", {"p_gathering": GB})
        NEWGB = one(res, "result")["invite_token"]
        r.check("차단된 사람이 있어도 방장은 초대 토큰을 재발급할 수 있다", res["ok"] and NEWGB != GB_TOK,
                json.dumps(res, ensure_ascii=False)[:200])
        res = db.q("select count(*)::int n from public.gathering_bans where gathering_id=$1", [GB])
        r.check("방장은 차단 목록을 읽을 수 있다", one(res, "n") == 1, json.dumps(res))
        db.as_user(U5)
        res = db.rpc("tastecard_join_gathering", {"p_slug": GB_SLUG, "p_invite_token": NEWGB, "p_consent": True})
        r.check("초대 토큰이 재발급되어도 차단은 유지된다",
                not res["ok"] and err_hint(res) == "member_banned", json.dumps(res, ensure_ascii=False)[:250])
        res = db.rpc("tastecard_join_gathering", {"p_slug": GB_SLUG, "p_invite_token": "0" * 32, "p_consent": True})
        r.check("차단은 토큰 검사보다 먼저 확인된다(틀린 토큰도 member_banned)",
                not res["ok"] and err_hint(res) == "member_banned", json.dumps(res, ensure_ascii=False)[:250])

        # 자발적 탈퇴는 차단되지 않는다
        db.as_user(U7)
        res = db.rpc("tastecard_join_gathering", {"p_slug": GB_SLUG, "p_invite_token": NEWGB, "p_consent": True})
        r.check("새 참석자는 새 토큰으로 입장한다", res["ok"], json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_leave_gathering", {"p_gathering": GB})
        r.check("참석자가 스스로 탈퇴한다", res["ok"] and one(res, "result")["left"] is True, json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select count(*)::int n from public.gathering_bans where gathering_id=$1 and user_id=$2", [GB, U7])
        r.check("자발적 탈퇴는 차단 기록을 만들지 않는다", one(res, "n") == 0, json.dumps(res))
        db.as_user(U7)
        res = db.rpc("tastecard_join_gathering", {"p_slug": GB_SLUG, "p_invite_token": NEWGB, "p_consent": True})
        r.check("탈퇴한 사람은 같은 초대 링크로 다시 입장할 수 있다",
                res["ok"] and one(res, "result")["role"] == "guest", json.dumps(res, ensure_ascii=False)[:250])

        # 차단 해제
        res = db.rpc("tastecard_unban_member", {"p_gathering": GB, "p_target_user": U5})
        r.check("게스트는 차단을 해제할 수 없다", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:200])
        db.as_user(U5)
        res = db.rpc("tastecard_unban_member", {"p_gathering": GB, "p_target_user": U5})
        r.check("차단된 본인도 스스로 해제할 수 없다", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:200])
        db.as_user(U4)
        res = db.rpc("tastecard_unban_member", {"p_gathering": GB, "p_target_user": U5})
        r.check("방장이 차단을 해제한다", res["ok"] and one(res, "result")["unbanned"] is True, json.dumps(res, ensure_ascii=False)[:200])
        r.check("해제 응답에 대상과 시각이 담긴다",
                one(res, "result")["unbanned_user"] == U5 and one(res, "result")["unbanned_at"] is not None, json.dumps(res, ensure_ascii=False)[:250])
        res = db.rpc("tastecard_unban_member", {"p_gathering": GB, "p_target_user": U5})
        r.check("이미 해제된 사람을 다시 해제해도 오류 없음(unbanned=false)",
                res["ok"] and one(res, "result")["unbanned"] is False, json.dumps(res, ensure_ascii=False)[:200])
        db.as_user(U5)
        res = db.rpc("tastecard_join_gathering", {"p_slug": GB_SLUG, "p_invite_token": NEWGB, "p_consent": True})
        r.check("차단 해제 후 초대 링크로 다시 입장할 수 있다",
                res["ok"] and one(res, "result")["role"] == "guest", json.dumps(res, ensure_ascii=False)[:250])
        res = db.rpc("tastecard_save_card", {"p_gathering": GB, "p_payload": payload(name_ko="돌아온사람"), "p_consent": True})
        r.check("해제 후에는 카드도 다시 남길 수 있다", res["ok"], json.dumps(res, ensure_ascii=False)[:200])

        # 다시 내보내기 → 차단 재등록 (중복은 무시)
        db.as_user(U4)
        res = db.rpc("tastecard_kick_member", {"p_gathering": GB, "p_target_user": U5})
        r.check("다시 내보내면 차단이 다시 등록된다", res["ok"] and one(res, "result")["banned"] is True, json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select extract(epoch from banned_at)::float8 e from public.gathering_bans where gathering_id=$1 and user_id=$2", [GB, U5])
        e1 = one(res, "e")
        # 차단 직후 동시 요청이 멤버십을 남긴 상황을 재현합니다
        db.q("""insert into public.gathering_members (gathering_id, user_id, role)
                values ($1, $2, 'guest') on conflict (gathering_id, user_id) do nothing""", [GB, U5])
        db.as_user(U4)
        res = db.rpc("tastecard_kick_member", {"p_gathering": GB, "p_target_user": U5})
        r.check("이미 차단된 참석자를 다시 내보내도 오류 없이 무시(ON CONFLICT DO NOTHING)", res["ok"], json.dumps(res, ensure_ascii=False)[:200])
        r.check("중복 내보내기는 카드를 지우지 않는다(cards_deleted 0)", one(res, "result")["cards_deleted"] == 0, json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("""select count(*)::int n, extract(epoch from min(banned_at))::float8 e
                       from public.gathering_bans where gathering_id=$1 and user_id=$2""", [GB, U5])
        rr = one(res)
        r.check("차단 기록은 1건이고 최초 차단 시각이 유지된다",
                rr["n"] == 1 and e1 is not None and abs(rr["e"] - e1) < 0.001, f"n={rr['n']} e={rr['e']} first={e1}")
        db.as_user(U5)
        res = db.rpc("tastecard_join_gathering", {"p_slug": GB_SLUG, "p_invite_token": NEWGB, "p_consent": True})
        r.check("동시 요청으로 멤버십이 끼어들어도 재입장은 거부된다(차단 우회 불가)",
                not res["ok"] and err_hint(res) == "member_banned", json.dumps(res, ensure_ascii=False)[:250])

        # 실패한 내보내기는 차단을 남기지 않는다 (원자성)
        db.as_user(U7)
        res = db.rpc("tastecard_kick_member", {"p_gathering": GB, "p_target_user": U4})
        r.check("게스트의 내보내기 시도는 not_host", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select count(*)::int n from public.gathering_bans where gathering_id=$1 and user_id=$2", [GB, U4])
        r.check("거부된 내보내기는 차단 기록을 남기지 않는다", one(res, "n") == 0, json.dumps(res))
        db.as_user(U4)
        res = db.rpc("tastecard_kick_member", {"p_gathering": GB, "p_target_user": U2})
        r.check("모임에 없는 사람을 내보내면 target_not_member", not res["ok"] and err_hint(res) == "target_not_member", json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select count(*)::int n from public.gathering_bans where gathering_id=$1 and user_id=$2", [GB, U2])
        r.check("없는 참석자 내보내기도 차단을 남기지 않는다", one(res, "n") == 0, json.dumps(res))
        db.as_user(U4)
        res = db.rpc("tastecard_kick_member", {"p_gathering": GB, "p_target_user": U4})
        r.check("방장은 자신을 강제 퇴장(차단)할 수 없다", not res["ok"] and err_hint(res) == "cannot_kick_host", json.dumps(res, ensure_ascii=False)[:200])

        # 동시성 — 잠금과 검사 순서 (PGlite 는 단일 연결이라 본문으로 확인)
        r.section("동시성 — 차단 우회 방지 (잠금 · 검사 순서)")
        srck = db.source("tastecard_kick_member", "p_gathering uuid, p_target_user uuid")
        r.check("kick 이 gatherings 행을 FOR UPDATE 로 잠근다(join 과 직렬화)",
                srck and "where id = p_gathering for update" in srck.lower(), (srck or "")[:300])
        r.check("차단 등록이 카드·멤버 삭제보다 먼저 실행된다",
                srck and 0 <= srck.find("insert into public.gathering_bans") < srck.find("delete from public.gathering_members"),
                (srck or "")[:400])
        r.check("kick 은 ON CONFLICT DO NOTHING 으로 중복 차단을 무시한다",
                srck and "on conflict (gathering_id, user_id) do nothing" in srck.lower(), (srck or "")[:400])
        r.check("kick 은 카드와 card_private 를 모두 지운다",
                srck and "delete from public.cards" in srck and "delete from public.card_private" in srck, (srck or "")[:400])
        srcj = db.source("tastecard_join_gathering", "p_slug text, p_invite_token text, p_consent boolean")
        r.check("join 은 차단을 토큰 검사보다 먼저 확인한다",
                srcj and 0 <= srcj.find("from public.gathering_bans") < srcj.find("<> g.invite_token"), (srcj or "")[:400])
        r.check("join 은 차단을 정원 검사보다 먼저 확인한다",
                srcj and 0 <= srcj.find("from public.gathering_bans") < srcj.find("v_members >= g.max_members"), (srcj or "")[:400])
        r.check("join 은 차단 확인 전에 모임방 행을 잠근다",
                srcj and 0 <= srcj.find("for update") < srcj.find("from public.gathering_bans"), (srcj or "")[:400])

        # 모임 삭제 → 차단 기록 cascade
        db.as_user(U4)
        res = db.rpc("tastecard_delete_gathering", {"p_gathering": GB})
        r.check("모임을 삭제한다", res["ok"] and one(res, "result") is True, json.dumps(res, ensure_ascii=False)[:200])
        db.reset_role()
        res = db.q("select count(*)::int n from public.gathering_bans where gathering_id=$1", [GB])
        r.check("모임 삭제 시 차단 기록도 cascade 로 사라진다", one(res, "n") == 0, json.dumps(res))

        # ──────────────────────────────────────────────
        r.section("카드 저장 Rate Limit (분당 10회)")
        db.as_user(U4)
        res = db.rpc("tastecard_create_gathering", {"p_title": "레이트 리밋 방"})
        g2 = one(res, "result")
        db.reset_role()
        db.q("delete from public.tastecard_events where user_id=$1", [U6])
        db.as_user(U6)
        db.rpc("tastecard_join_gathering", {"p_slug": g2["slug"], "p_invite_token": g2["invite_token"], "p_consent": True})
        okn, last = 0, None
        for i in range(11):
            res = db.rpc("tastecard_save_card", {"p_gathering": g2["id"], "p_payload": payload(name_ko=f"N{i}"), "p_consent": True})
            if res["ok"]:
                okn += 1
            else:
                last = res
        r.check("분당 10회까지 저장되고 11번째는 rate_limited", okn == 10 and err_hint(last) == "rate_limited", f"ok={okn} last={json.dumps(last, ensure_ascii=False)[:160]}")

        # ──────────────────────────────────────────────
        r.section("카드 입력 검증")
        db.as_user(U4)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="가" * 31), "p_consent": True})
        r.check("이름 31자는 거부", not res["ok"] and err_hint(res) == "too_long", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(likes=["가" * 51]), "p_consent": True})
        r.check("항목 51자는 거부", not res["ok"] and err_hint(res) == "too_long", json.dumps(res, ensure_ascii=False)[:160])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(likes=[f"항목{i}" for i in range(21)]), "p_consent": True})
        r.check("배열 21개는 거부", not res["ok"] and err_hint(res) == "too_many_items", json.dumps(res, ensure_ascii=False)[:160])
        big = payload()
        big["junk"] = "x" * 9000
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": big, "p_consent": True})
        r.check("payload 8KB 초과는 거부", not res["ok"] and err_hint(res) == "payload_too_large", json.dumps(res, ensure_ascii=False)[:160])

        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="홍<img>길동", likes=["<script>alert(1)</script>", "고수"], contact="<b>x</b>@y", allergies=["<i>새우</i>"]), "p_consent": True})
        c = one(res, "result")
        r.check("HTML 태그가 저장 전에 제거된다",
                c["name_ko"] == "홍길동" and all("<" not in v for v in c["likes"]) and c["contact"] == "x@y" and c["allergies"] == ["새우"],
                json.dumps({k: c[k] for k in ("name_ko", "likes", "contact", "allergies")}, ensure_ascii=False)[:250])

        db.as_user(U2)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="비멤버"), "p_consent": True})
        r.check("비멤버는 카드 저장 불가", not res["ok"] and err_hint(res) == "not_member", json.dumps(res, ensure_ascii=False)[:200])

        # ──────────────────────────────────────────────
        r.section("카드 소유권")
        db.reset_role()
        res = db.q("select id, owner_id from public.cards where gathering_id=$1 and owner_id=$2", [G1, U4])
        card_id = one(res, "id")
        db.as_user(U4)
        res = db.rpc("tastecard_delete_card", {"p_id": card_id})
        r.check("본인 카드는 삭제 가능", res["ok"] and one(res, "result") is True, json.dumps(res, ensure_ascii=False)[:160])
        db.as_user(U1)
        db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="방장"), "p_consent": True})
        db.reset_role()
        res = db.q("select id from public.cards where gathering_id=$1 and owner_id=$2", [G1, U1])
        host_card = one(res, "id")
        db.as_user(U4)
        res = db.rpc("tastecard_delete_card", {"p_id": host_card})
        r.check("남의 카드는 삭제되지 않는다", res["ok"] and one(res, "result") is False, json.dumps(res, ensure_ascii=False)[:160])
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where id=$1", [host_card])
        r.check("남의 카드는 그대로 남아 있다", one(res, "n") == 1)

        # ──────────────────────────────────────────────
        r.section("모임 종료 / 삭제 (방장 권한 · closed 차단)")
        db.as_user(U4)
        res = db.rpc("tastecard_close_gathering", {"p_gathering": G1})
        r.check("게스트는 모임을 종료할 수 없다", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:160])
        res = db.rpc("tastecard_delete_gathering", {"p_gathering": G1})
        r.check("게스트는 모임을 삭제할 수 없다", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U1)
        res = db.rpc("tastecard_close_gathering", {"p_gathering": G1})
        r.check("방장이 모임을 종료한다", res["ok"] and one(res, "result")["status"] == "closed", json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U4)
        res = db.q("select count(*)::int n from public.gatherings where id=$1", [G1])
        r.check("종료된 모임도 멤버는 계속 조회 가능", one(res, "n") == 1)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="수정시도"), "p_consent": True})
        r.check("종료된 모임은 카드 수정 차단", not res["ok"] and err_hint(res) == "gathering_closed", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U7)
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": NEWTOK, "p_consent": True})
        r.check("종료된 모임에는 새로 입장 불가", not res["ok"] and err_hint(res) == "gathering_closed", json.dumps(res, ensure_ascii=False)[:160])
        r.check("종료 메시지는 '이미 종료된 모임입니다'", "이미 종료된 모임입니다" in err_msg(res), err_msg(res))
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": "0" * 32, "p_consent": True})
        r.check("종료된 모임은 토큰이 틀려도 종료 안내가 먼저 온다", err_hint(res) == "gathering_closed", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U1)
        res = db.rpc("tastecard_delete_gathering", {"p_gathering": G1})
        r.check("방장이 모임을 삭제한다", res["ok"] and one(res, "result") is True, json.dumps(res, ensure_ascii=False)[:160])
        db.reset_role()
        res = db.q("""
            select (select count(*) from public.gatherings where id=$1)::int g,
                   (select count(*) from public.cards where gathering_id=$1)::int c,
                   (select count(*) from public.gathering_members where gathering_id=$1)::int m,
                   (select count(*) from public.card_private where gathering_id=$1)::int p
        """, [G1])
        rr = one(res)
        r.check("모임 삭제 시 카드·멤버·민감정보도 함께 삭제(cascade)",
                rr["g"] == 0 and rr["c"] == 0 and rr["m"] == 0 and rr["p"] == 0, json.dumps(rr))

        # ──────────────────────────────────────────────
        r.section("만료 정리 (service_role 전용)")
        db.as_user(U3)
        res = db.rpc("tastecard_create_gathering", {"p_title": "만료 40일"})
        g4 = one(res, "result")
        db.reset_role()
        db.q("update public.gatherings set expires_at = now() - interval '40 days' where id=$1", [g4["id"]])
        db.as_user(U5)
        res = db.rpc("tastecard_create_gathering", {"p_title": "만료 하루"})
        g5 = one(res, "result")
        db.reset_role()
        db.q("update public.gatherings set expires_at = now() - interval '1 day' where id=$1", [g5["id"]])

        db.as_user(U1)
        res = db.rpc("tastecard_cleanup_expired", {})
        r.check("일반 사용자(authenticated)는 만료 정리를 실행할 수 없다",
                not res["ok"] and "permission denied" in err_msg(res).lower(), json.dumps(res, ensure_ascii=False)[:200])

        db.as_service()
        res = db.rpc("tastecard_cleanup_expired", {})
        r.check("service_role 은 만료 정리를 실행한다", res["ok"], json.dumps(res, ensure_ascii=False)[:200])
        n = one(res, "result") if res["ok"] else None
        db.reset_role()
        res = db.q("select (select count(*) from public.gatherings where id=$1)::int old40, (select count(*) from public.gatherings where id=$2)::int old1", [g4["id"], g5["id"]])
        rr = one(res)
        r.check("만료 37일 지난 모임은 삭제(30일+7일)", rr["old40"] == 0, json.dumps(rr))
        r.check("만료 1일 지난 모임은 유지(유예 7일)", rr["old1"] == 1, json.dumps(rr))
        r.check("cleanup 반환값이 삭제 수와 같다", n is not None and n >= 1, f"n={n}")

        # ──────────────────────────────────────────────
        r.section("v1 → v2.1 마이그레이션")
        db2 = Db(ctx.new_page())
        v1 = db2.boot_v1()
        r.check("v1 스키마 준비(공개 정책 · client_id · v1 RPC)", v1.get("ok"), json.dumps(v1, ensure_ascii=False)[:200])
        res = db2.q("select count(*)::int n from information_schema.columns where table_schema='public' and table_name='cards' and column_name='client_id'")
        r.check("v1 에는 client_id 가 있었다", one(res, "n") == 1)
        sigs = db2.signatures("tastecard_save_card")
        r.check("v1 에는 (uuid,text,jsonb) RPC 가 있었다", "p_gathering uuid, p_client_id text, p_payload jsonb" in sigs, str(sigs))

        mig = db2.run_schema()
        r.check("v1 데이터가 있는 DB 에 v2.1 스키마를 실행해도 성공", mig.get("ok"), json.dumps(mig, ensure_ascii=False)[:300])
        res = db2.q("select count(*)::int n from information_schema.columns where table_schema='public' and table_name='cards' and column_name='client_id'")
        r.check("마이그레이션 후 client_id 컬럼이 사라진다", one(res, "n") == 0, json.dumps(res))
        sigs = db2.signatures("tastecard_save_card")
        r.check("마이그레이션 후 v1 시그니처가 사라진다", sigs == ["p_gathering uuid, p_payload jsonb, p_consent boolean"], str(sigs))
        db2.reset_role()
        res = db2.q("select public.tastecard_save_card($1::uuid, $2::text, $3::jsonb) r",
                    [g4["id"], "cl_legacy", {}])
        r.check("v1 RPC 호출은 42883(undefined function) 으로 차단된다", err_code(res) == "42883", json.dumps(res, ensure_ascii=False)[:250])
        res = db2.q("select public.tastecard_delete_card($1::uuid, $2::text) r", [g4["id"], "cl_legacy"])
        r.check("v1 delete RPC 도 42883 으로 차단된다", err_code(res) == "42883", json.dumps(res, ensure_ascii=False)[:200])
        res = db2.q("""
            select column_name, is_nullable from information_schema.columns
             where table_schema='public' and table_name='gatherings'
               and column_name in ('owner_id','invite_token','status','max_members','expires_at','updated_at')
             order by column_name
        """)
        cols = {x["column_name"]: x["is_nullable"] for x in rows(res)}
        r.check("gatherings 에 v2 컬럼이 추가되고 NOT NULL",
                all(cols.get(c) == "NO" for c in ["owner_id", "invite_token", "status", "max_members", "expires_at", "updated_at"]), str(cols))
        res = db2.q("select owner_id, invite_token, length(invite_token) len from public.gatherings where slug='legacy01'")
        lg = one(res)
        r.check("v1 모임도 owner/token 이 채워진다(임의값)", lg["owner_id"] is not None and lg["len"] == 32, json.dumps({k: str(lg[k])[:12] for k in lg}))
        res = db2.q("select c.owner_id, p.contact from public.cards c join public.card_private p on p.card_id = c.id where c.name_ko='옛날사람'")
        rr = one(res)
        r.check("v1 카드도 owner_id 가 채워진다", rr and rr["owner_id"] is not None, json.dumps(rr))
        r.check("v1 카드의 연락처가 card_private 로 옮겨진다", rr and rr["contact"] == "legacy@example.com", json.dumps(rr))
        res = db2.q("select count(*)::int n from information_schema.columns where table_schema='public' and table_name='cards' and column_name in ('contact','allergies','allergy_none')")
        r.check("마이그레이션 후 cards 에서 민감정보 컬럼이 제거된다", one(res, "n") == 0, json.dumps(res))
        res = db2.q("select count(*)::int n from pg_policies where schemaname='public' and policyname='cards are public readable'")
        r.check("v1 공개 SELECT 정책이 제거된다", one(res, "n") == 0)
        res = db2.q("select has_table_privilege('anon','public.cards','SELECT') a")
        r.check("v1 의 anon SELECT 권한이 회수된다", one(res, "a") is False)

        db2.as_user(U1)
        res = db2.q("select count(*)::int n from public.gatherings")
        r.check("마이그레이션 후 v1 모임은 아무에게도 노출되지 않는다", one(res, "n") == 0, json.dumps(res))

        # ──────────────────────────────────────────────
        r.section("정리 RPC · 헬퍼")
        db2.reset_role()
        res = db2.q("select public.tastecard_clean_text('<b>굵게</b>   텍스트', 50) as v")
        r.check("clean_text 가 태그·중복 공백을 정리", one(res, "v") == "굵게 텍스트", json.dumps(rows(res), ensure_ascii=False))
        res = db2.q("select public.tastecard_clean_array('[\"a\",\"a\",\" b \",\"\"]'::jsonb, 5, 10) as v")
        r.check("clean_array 가 중복·공백을 정리", one(res, "v") == ["a", "b"], json.dumps(rows(res), ensure_ascii=False))
        res = db2.q("select public.tastecard_consent_version() v")
        r.check("동의 문구 버전이 노출된다(2026-12-v2.1)", one(res, "v") == "2026-12-v2.1", json.dumps(rows(res)))
        res = db2.q("select public.tastecard_is_host(gen_random_uuid()) h")
        r.check("is_host 헬퍼가 세션 없이도 안전하게 false", one(res, "h") is False, json.dumps(rows(res)))

        browser.close()

    print("\n" + "=" * 60)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    for name, detail in r.failed:
        print(f"  ✗ {name} :: {detail}")
    print("=" * 60)
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
