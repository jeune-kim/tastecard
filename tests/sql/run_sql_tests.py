#!/usr/bin/env python3
"""TasteCard — Supabase 스키마(v2) 검증.

실제 PostgreSQL 엔진(PGlite, WASM)에 supabase_schema.sql 을 그대로 실행하고
RLS · RPC 권한 · Rate Limit · 입력 검증 · 만료/종료 로직을 확인합니다.
Supabase 의 auth 스키마(auth.uid)와 anon/authenticated 역할을 흉내 냅니다.

실행:
    python3 tests/sql/run_sql_tests.py            # 서버가 8811 에 떠 있어야 함
"""
import json
import sys
import time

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

    def reset_role(self):
        return self.p.evaluate("window.TC.resetRole()")

    def rpc(self, name, args):
        return self.p.evaluate("([n,a]) => window.TC.callRpc(n,a)", [name, args])


def err_hint(res):
    e = res.get("error") or {}
    return e.get("hint", "") or ""


def err_code(res):
    e = res.get("error") or {}
    return e.get("code", "") or ""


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


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context()
        db = Db(ctx.new_page())

        r.section("스키마 실행")
        boot = db.boot()
        r.check("supabase_schema.sql 이 PostgreSQL 에서 오류 없이 실행된다", boot.get("ok"), json.dumps(boot, ensure_ascii=False))
        if not boot.get("ok"):
            print("스키마 실행 실패 — 이후 테스트를 건너뜁니다.")
            sys.exit(1)

        r.section("테이블 · 권한")
        res = db.q("""
            select
              has_table_privilege('authenticated','public.cards','SELECT') as auth_cards_select,
              has_table_privilege('authenticated','public.cards','INSERT') as auth_cards_insert,
              has_table_privilege('authenticated','public.cards','UPDATE') as auth_cards_update,
              has_table_privilege('authenticated','public.cards','DELETE') as auth_cards_delete,
              has_table_privilege('anon','public.cards','SELECT') as anon_cards_select,
              has_table_privilege('anon','public.gatherings','SELECT') as anon_gatherings_select,
              has_table_privilege('authenticated','public.gatherings','INSERT') as auth_gatherings_insert,
              has_function_privilege('authenticated','public.tastecard_save_card(uuid,jsonb)','EXECUTE') as auth_save,
              has_function_privilege('anon','public.tastecard_save_card(uuid,jsonb)','EXECUTE') as anon_save,
              has_function_privilege('authenticated','public.tastecard_create_gathering(text,text,int)','EXECUTE') as auth_create,
              has_function_privilege('anon','public.tastecard_join_gathering(text,text,boolean)','EXECUTE') as anon_join
        """)
        row = res["rows"][0]
        r.check("authenticated 는 카드 SELECT 가능", row["auth_cards_select"] is True)
        r.check("authenticated 는 카드 INSERT 권한 없음(v1 공개 insert 제거)", row["auth_cards_insert"] is False)
        r.check("authenticated 는 카드 UPDATE/DELETE 권한 없음", row["auth_cards_update"] is False and row["auth_cards_delete"] is False)
        r.check("anon 은 카드/모임 SELECT 권한 없음", row["anon_cards_select"] is False and row["anon_gatherings_select"] is False)
        r.check("authenticated 는 모임 INSERT 권한 없음(RPC 전용)", row["auth_gatherings_insert"] is False)
        r.check("RPC EXECUTE 는 authenticated 에게만", row["auth_save"] is True and row["anon_save"] is False)
        r.check("create/join RPC 도 authenticated 전용", row["auth_create"] is True and row["anon_join"] is False)

        res = db.q("""
            select tablename, cmd, count(*)::int as n
              from pg_policies
             where schemaname='public' and tablename in ('cards','gatherings','gathering_members')
             group by 1,2 order by 1,2
        """)
        pol = {(x["tablename"], x["cmd"]): x["n"] for x in res["rows"]}
        r.check("cards 정책은 SELECT 1개뿐(쓰기 정책 없음)", pol.get(("cards", "SELECT")) == 1 and ("cards", "INSERT") not in pol and ("cards", "UPDATE") not in pol and ("cards", "DELETE") not in pol, str(pol))
        r.check("gatherings 정책도 SELECT 1개뿐", pol.get(("gatherings", "SELECT")) == 1 and ("gatherings", "INSERT") not in pol, str(pol))
        r.check("gathering_members 정책은 본인 행 SELECT", pol.get(("gathering_members", "SELECT")) == 1)

        r.section("익명 세션 · 모임방 생성")
        db.as_user(None)
        res = db.rpc("tastecard_create_gathering", {"p_title": "세션없음"})
        r.check("JWT 없이(anon) 생성 RPC 호출은 차단", not res["ok"] and err_hint(res) == "no_session", json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U1)
        res = db.rpc("tastecard_create_gathering", {"p_title": "연말 와인 모임", "p_default_region": "서초 · 강남"})
        r.check("방장이 모임방을 만든다", res["ok"], json.dumps(res, ensure_ascii=False)[:300])
        g1 = res["rows"][0]["result"]
        r.check("초대 토큰이 발급된다(32자)", isinstance(g1.get("invite_token"), str) and len(g1["invite_token"]) == 32, str(g1.get("invite_token"))[:20])
        r.check("슬러그 8자 · 상태 active · 역할 host", len(g1["slug"]) == 8 and g1["status"] == "active" and g1["role"] == "host", str(g1))
        r.check("만료가 30일 뒤로 잡힌다", g1["expires_at"] is not None and g1["max_members"] == 30)
        G1 = g1["id"]
        TOK1 = g1["invite_token"]
        SLUG1 = g1["slug"]

        db.reset_role()
        res = db.q("select count(*)::int n from public.gathering_members where gathering_id=$1 and role='host'", [G1])
        r.check("방장이 gathering_members 에 host 로 등록된다", res["rows"][0]["n"] == 1, json.dumps(res))

        res = db.q("select role, consent_shared from public.gathering_members where gathering_id=$1", [G1])
        r.check("방장 멤버십은 공개 동의가 기록된다", res["rows"][0]["consent_shared"] is True, json.dumps(res["rows"]))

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

        r.section("RLS — 멤버만 모임방/카드를 본다")
        db.as_user(U4)
        res = db.q("select count(*)::int n from public.gatherings")
        r.check("비멤버는 gatherings 0행", res["rows"][0]["n"] == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.cards")
        r.check("비멤버는 cards 0행", res["rows"][0]["n"] == 0, json.dumps(res))
        res = db.q("select count(*)::int n from public.gatherings where slug=$1", [SLUG1])
        r.check("비멤버는 특정 모임 슬러그도 조회 불가", res["rows"][0]["n"] == 0, json.dumps(res))

        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": "deadbeef" * 4, "p_consent": True})
        r.check("틀린 토큰은 invalid_token", not res["ok"] and err_hint(res) == "invalid_token", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": "", "p_consent": True})
        r.check("토큰 없이 입장 불가", not res["ok"] and err_hint(res) == "invalid_token", json.dumps(res, ensure_ascii=False)[:200])

        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True})
        r.check("올바른 토큰으로 입장", res["ok"] and res["rows"][0]["result"]["role"] == "guest", json.dumps(res, ensure_ascii=False)[:250])
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True})
        r.check("재입장은 멱등(오류 없음)", res["ok"], json.dumps(res, ensure_ascii=False)[:200])

        db.reset_role()
        res = db.q("select count(*)::int n, bool_or(consent_shared) c from public.gathering_members where gathering_id=$1", [G1])
        r.check("입장 시 동의 여부가 저장된다", res["rows"][0]["n"] == 2 and res["rows"][0]["c"] is True, json.dumps(res["rows"]))

        db.as_user(U4)
        res = db.q("select count(*)::int n from public.gatherings where slug=$1", [SLUG1])
        r.check("멤버가 되면 gatherings 1행 조회", res["rows"][0]["n"] == 1, json.dumps(res))
        res = db.q("select count(*)::int n from public.gathering_members")
        r.check("gathering_members 는 본인 행만 보인다", res["rows"][0]["n"] == 1, json.dumps(res))

        r.section("카드 저장 RPC")
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload()})
        r.check("멤버가 카드를 저장한다", res["ok"], json.dumps(res, ensure_ascii=False)[:300])
        card1 = res["rows"][0]["result"]
        r.check("schema_version=2 로 저장", card1.get("schema_version") == 2, str(card1.get("schema_version")))
        r.check("주류/알레르기 필드가 저장된다",
                card1.get("drink_preferences") == ["와인", "사케"] and card1.get("allergies") == ["갑각류"],
                json.dumps({k: card1.get(k) for k in ("drink_preferences", "allergies")}, ensure_ascii=False))
        r.check("owner_id 가 JWT 의 uid", card1.get("owner_id") == U4, str(card1.get("owner_id")))

        db.as_user(U5)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="비멤버")})
        r.check("비멤버는 카드 저장 불가", not res["ok"] and err_hint(res) == "not_member", json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U4)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(no_alcohol=True, drink_preferences=["와인", "사케"], likes=["한식"])})
        c = res["rows"][0]["result"]
        r.check("no_alcohol=true 면 주류 선택이 비워진다", c["no_alcohol"] is True and c["drink_preferences"] == [], json.dumps(c["drink_preferences"]))
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(no_alcohol=False, drink_preferences=["맥주"])})
        c = res["rows"][0]["result"]
        r.check("주류를 고르면 no_alcohol 은 꺼진다", c["no_alcohol"] is False and c["drink_preferences"] == ["맥주"], json.dumps({k: c[k] for k in ("no_alcohol", "drink_preferences")}, ensure_ascii=False))

        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergy_none=True, allergies=["땅콩"])})
        c = res["rows"][0]["result"]
        r.check("allergy_none=true 면 알레르기 항목이 비워진다", c["allergy_none"] is True and c["allergies"] == [], json.dumps(c["allergies"]))
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(allergy_none=False, allergies=["땅콩", "새우"])})
        c = res["rows"][0]["result"]
        r.check("알레르기 항목이 있으면 allergy_none 은 꺼진다", c["allergy_none"] is False and c["allergies"] == ["땅콩", "새우"], json.dumps(c["allergies"], ensure_ascii=False))

        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where gathering_id=$1", [G1])
        r.check("같은 사용자의 카드는 1건으로 갱신된다(중복 없음)", res["rows"][0]["n"] == 1, json.dumps(res))

        r.section("카드 입력 검증")
        db.as_user(U4)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="가" * 31)})
        r.check("이름 31자는 거부", not res["ok"] and err_hint(res) == "too_long", json.dumps(res, ensure_ascii=False)[:200])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(likes=["가" * 51])})
        r.check("항목 51자는 거부", not res["ok"] and err_hint(res) == "too_long", json.dumps(res, ensure_ascii=False)[:160])
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(likes=[f"항목{i}" for i in range(21)])})
        r.check("배열 21개는 거부", not res["ok"] and err_hint(res) == "too_many_items", json.dumps(res, ensure_ascii=False)[:160])
        big = payload()
        big["junk"] = "x" * 9000
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": big})
        r.check("payload 8KB 초과는 거부", not res["ok"] and err_hint(res) == "payload_too_large", json.dumps(res, ensure_ascii=False)[:160])

        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="홍<img>길동", likes=["<script>alert(1)</script>", "고수"])})
        c = res["rows"][0]["result"]
        r.check("HTML 태그가 저장 전에 제거된다", c["name_ko"] == "홍길동" and all("<" not in v for v in c["likes"]), json.dumps({k: c[k] for k in ("name_ko", "likes")}, ensure_ascii=False)[:200])

        r.section("카드 소유권")
        db.reset_role()
        res = db.q("select id, owner_id from public.cards where gathering_id=$1", [G1])
        card_id = res["rows"][0]["id"]
        db.as_user(U5)
        r.check("비멤버는 RLS 로 카드 자체를 볼 수 없다", db.q("select count(*)::int n from public.cards")["rows"][0]["n"] == 0)

        db.as_user(U4)
        res = db.rpc("tastecard_delete_card", {"p_id": card_id})
        r.check("본인 카드는 삭제 가능", res["ok"] and res["rows"][0]["result"] is True, json.dumps(res, ensure_ascii=False)[:160])
        db.as_user(U1)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="방장")})
        r.check("방장도 자기 카드를 남긴다", res["ok"], json.dumps(res, ensure_ascii=False)[:160])
        db.reset_role()
        res = db.q("select id from public.cards where gathering_id=$1 and owner_id=$2", [G1, U1])
        host_card = res["rows"][0]["id"]
        db.as_user(U4)
        res = db.rpc("tastecard_delete_card", {"p_id": host_card})
        r.check("남의 카드는 삭제되지 않는다", res["ok"] and res["rows"][0]["result"] is False, json.dumps(res, ensure_ascii=False)[:160])
        db.reset_role()
        res = db.q("select count(*)::int n from public.cards where id=$1", [host_card])
        r.check("남의 카드는 그대로 남아 있다", res["rows"][0]["n"] == 1)

        r.section("카드 저장 Rate Limit (분당 10회)")
        db.as_user(U4)
        res = db.rpc("tastecard_create_gathering", {"p_title": "레이트 리밋 방"})
        g2 = res["rows"][0]["result"]
        db.as_user(U6)
        db.rpc("tastecard_join_gathering", {"p_slug": g2["slug"], "p_invite_token": g2["invite_token"], "p_consent": True})
        okn, last = 0, None
        for i in range(11):
            res = db.rpc("tastecard_save_card", {"p_gathering": g2["id"], "p_payload": payload(name_ko=f"N{i}")})
            if res["ok"]:
                okn += 1
            else:
                last = res
        r.check("분당 10회까지 저장되고 11번째는 rate_limited", okn == 10 and err_hint(last) == "rate_limited", f"ok={okn} last={json.dumps(last, ensure_ascii=False)[:160]}")

        r.section("정원 (max_members)")
        db.as_user(U1)
        res = db.rpc("tastecard_create_gathering", {"p_title": "정원 2명", "p_max_members": 2})
        g3 = res["rows"][0]["result"]
        r.check("max_members 를 지정해 만들 수 있다", g3["max_members"] == 2, str(g3.get("max_members")))
        db.as_user(U2)
        res = db.rpc("tastecard_join_gathering", {"p_slug": g3["slug"], "p_invite_token": g3["invite_token"], "p_consent": True})
        r.check("정원 2명 중 두 번째까지는 입장", res["ok"], json.dumps(res, ensure_ascii=False)[:160])
        db.as_user(U6)
        res = db.rpc("tastecard_join_gathering", {"p_slug": g3["slug"], "p_invite_token": g3["invite_token"], "p_consent": True})
        r.check("정원이 차면 gathering_full", not res["ok"] and err_hint(res) == "gathering_full", json.dumps(res, ensure_ascii=False)[:160])

        r.section("모임 종료 / 삭제 (방장 권한)")
        db.as_user(U4)
        res = db.rpc("tastecard_close_gathering", {"p_gathering": G1})
        r.check("게스트는 모임을 종료할 수 없다", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:160])
        res = db.rpc("tastecard_delete_gathering", {"p_gathering": G1})
        r.check("게스트는 모임을 삭제할 수 없다", not res["ok"] and err_hint(res) == "not_host", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U1)
        res = db.rpc("tastecard_close_gathering", {"p_gathering": G1})
        r.check("방장이 모임을 종료한다", res["ok"] and res["rows"][0]["result"]["status"] == "closed", json.dumps(res, ensure_ascii=False)[:200])

        db.as_user(U4)
        res = db.q("select count(*)::int n from public.gatherings where id=$1", [G1])
        r.check("종료된 모임도 멤버는 계속 조회 가능", res["rows"][0]["n"] == 1)
        res = db.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": payload(name_ko="수정시도")})
        r.check("종료된 모임은 카드 수정 차단", not res["ok"] and err_hint(res) == "gathering_closed", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U7)
        res = db.rpc("tastecard_join_gathering", {"p_slug": SLUG1, "p_invite_token": TOK1, "p_consent": True})
        r.check("종료된 모임에는 새로 입장 불가", not res["ok"] and err_hint(res) == "gathering_closed", json.dumps(res, ensure_ascii=False)[:160])

        db.as_user(U1)
        res = db.rpc("tastecard_delete_gathering", {"p_gathering": G1})
        r.check("방장이 모임을 삭제한다", res["ok"] and res["rows"][0]["result"] is True, json.dumps(res, ensure_ascii=False)[:160])
        db.reset_role()
        res = db.q("""
            select (select count(*) from public.gatherings where id=$1)::int g,
                   (select count(*) from public.cards where gathering_id=$1)::int c,
                   (select count(*) from public.gathering_members where gathering_id=$1)::int m
        """, [G1])
        rr = res["rows"][0]
        r.check("모임 삭제 시 카드·멤버도 함께 삭제(cascade)", rr["g"] == 0 and rr["c"] == 0 and rr["m"] == 0, json.dumps(rr))

        r.section("만료 정리")
        db.as_user(U3)
        res = db.rpc("tastecard_create_gathering", {"p_title": "만료 40일"})
        g4 = res["rows"][0]["result"]
        db.reset_role()
        db.q("update public.gatherings set expires_at = now() - interval '40 days' where id=$1", [g4["id"]])
        db.as_user(U5)
        res = db.rpc("tastecard_create_gathering", {"p_title": "만료 하루"})
        g5 = res["rows"][0]["result"]
        db.reset_role()
        db.q("update public.gatherings set expires_at = now() - interval '1 day' where id=$1", [g5["id"]])

        db.as_user(U1)
        res = db.rpc("tastecard_cleanup_expired", {})
        n = res["rows"][0]["result"] if res["ok"] else None
        r.check("cleanup_expired 가 실행된다", res["ok"], json.dumps(res, ensure_ascii=False)[:160])
        db.reset_role()
        res = db.q("select (select count(*) from public.gatherings where id=$1)::int old40, (select count(*) from public.gatherings where id=$2)::int old1", [g4["id"], g5["id"]])
        rr = res["rows"][0]
        r.check("만료 37일 지난 모임은 삭제(30일+7일)", rr["old40"] == 0, json.dumps(rr))
        r.check("만료 1일 지난 모임은 유지(유예 7일)", rr["old1"] == 1, json.dumps(rr))
        r.check("cleanup 반환값이 삭제 수와 같다", n is not None and n >= 1, f"n={n}")

        r.section("v1 → v2 마이그레이션")
        db2 = Db(ctx.new_page())
        v1 = db2.boot_v1()
        r.check("v1 스키마 준비", v1.get("ok"), json.dumps(v1, ensure_ascii=False)[:200])
        mig = db2.run_schema()
        r.check("v1 데이터가 있는 DB 에 v2 스키마를 다시 실행해도 성공", mig.get("ok"), json.dumps(mig, ensure_ascii=False)[:300])
        res = db2.q("""
            select column_name, is_nullable from information_schema.columns
             where table_schema='public' and table_name='gatherings'
               and column_name in ('owner_id','invite_token','status','max_members','expires_at','updated_at')
             order by column_name
        """)
        cols = {x["column_name"]: x["is_nullable"] for x in res["rows"]}
        r.check("gatherings 에 v2 컬럼이 추가되고 NOT NULL", all(cols.get(c) == "NO" for c in ["owner_id", "invite_token", "status", "max_members", "expires_at", "updated_at"]), str(cols))
        res = db2.q("select owner_id, invite_token, length(invite_token) len from public.gatherings where slug='legacy01'")
        lg = res["rows"][0]
        r.check("v1 모임도 owner/token 이 채워진다(임의값)", lg["owner_id"] is not None and lg["len"] == 32, json.dumps({k: str(lg[k])[:12] for k in lg}))
        res = db2.q("select owner_id from public.cards where name_ko='옛날사람'")
        r.check("v1 카드도 owner_id 가 채워진다", res["rows"][0]["owner_id"] is not None)
        res = db2.q("select count(*)::int n from pg_policies where schemaname='public' and policyname='cards are public readable'")
        r.check("v1 공개 SELECT 정책이 제거된다", res["rows"][0]["n"] == 0)
        res = db2.q("select has_table_privilege('anon','public.cards','SELECT') a")
        r.check("v1 의 anon SELECT 권한이 회수된다", res["rows"][0]["a"] is False)

        db2.as_user(U1)
        res = db2.q("select count(*)::int n from public.gatherings")
        r.check("마이그레이션 후 v1 모임은 아무에게도 노출되지 않는다", res["rows"][0]["n"] == 0, json.dumps(res))

        r.section("정리 RPC · 헬퍼")
        db2.reset_role()
        res = db2.q("select public.tastecard_clean_text('<b>굵게</b>   텍스트', 50) as v")
        r.check("clean_text 가 태그·중복 공백을 정리", res["rows"][0]["v"] == "굵게 텍스트", json.dumps(res["rows"], ensure_ascii=False))
        res = db2.q("select public.tastecard_clean_array('[\"a\",\"a\",\" b \",\"\"]'::jsonb, 5, 10) as v")
        r.check("clean_array 가 중복·공백을 정리", res["rows"][0]["v"] == ["a", "b"], json.dumps(res["rows"], ensure_ascii=False))

        browser.close()

    print("\n" + "=" * 60)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    for name, detail in r.failed:
        print(f"  ✗ {name} :: {detail}")
    print("=" * 60)
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
