#!/usr/bin/env python3
"""TasteCard v3.0 Stage 4B.3 — 브랜치 초안 마이그레이션 검증 (PGlite · 실제 PostgreSQL 엔진).

짚희 독립 리뷰 P0-01 · P0-02 · P1-1..7 반영 개정안을 **로컬 PGlite 에서만** 검증합니다.
운영·테스트 어떤 Supabase DB 에도 실행하지 않습니다.

확인하는 것
  0. 적용 전 스키마 지문(함수 정의 해시 · 컬럼 · 제약 · 트리거 · 뷰 · 권한)
  1. 트랜잭션 실행(안에서 draft 적용 → 확인 → ROLLBACK 시 아무것도 남지 않음)
  2. 레거시 행 백필 — theme ivory/obsidian/이상값, 카드·Archive 색 누락/오류/소문자 HEX,
     preserved 인데 card 없음, 비보존 상태의 잔여 payload 정리
  3. 컬러 정규화/검증 · profile.save ↔ set_card_color 계약 정렬(같은 DTO·version) · 낙관적 동시성
  4. P1-1 최소 공개 프로필(minimal/request_stage/이름 검색/차단)에는 cardColor 없음
  5. P0-01 참석자별 모임 명함 컬러 — 익명 게스트 포함 자기 카드만 변경, 호스트도 남의 카드 불가,
     같은 사람의 다른 모임 컬러 독립, 개인 컬러와 독립, 버전 충돌
  6. P0-02 Archive 파기 정합성 — 단일 출처(card jsonb 의 cardColor) · 3경로(철회/삭제/차단) · CHECK
  7. 멱등 재실행(두 번째 적용도 성공하고 결과 동일)
  8. 롤백 스크립트 — 적용 전과 스키마 지문 완전 일치(재적용 라운드트립 포함)

실행:
    python3 tests/sql/run_v3_stage4b3_migration_tests.py     # 8811 포트에 정적 서버 필요
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_v3_sql_tests import Db, Runner, card_payload, err_code, err_hint, err_msg, result

DRAFT_PATH = "/migrations/v3.0/stage4b3_theme_color_draft.sql"
ROLLBACK_PATH = "/migrations/v3.0/stage4b3_theme_color_rollback_draft.sql"

PRESETS = ['Ivory', 'Obsidian', 'Burgundy', 'Sage', 'Navy', 'Rose', 'Sand', 'Lavender', 'Forest Green']

# --- 사용자 (가상 UUID 만) ---
U = {i: "d1000000-0000-4000-8000-%012d" % i for i in range(1, 10)}
V1 = "d2000000-0000-4000-8000-000000000001"
V2 = "d2000000-0000-4000-8000-000000000002"
V3 = "d2000000-0000-4000-8000-000000000003"
H = "d3000000-0000-4000-8000-000000000001"
G = "d3000000-0000-4000-8000-000000000002"
A = "d3000000-0000-4000-8000-000000000003"   # 익명 게스트
N = "d3000000-0000-4000-8000-000000000004"   # 비멤버
D1 = "d4000000-0000-4000-8000-000000000001"
S1 = "d4000000-0000-4000-8000-000000000002"
S2 = "d4000000-0000-4000-8000-000000000003"
S3 = "d4000000-0000-4000-8000-000000000004"

GID1 = "d5000000-0000-4000-8000-000000000001"
GID2 = "d5000000-0000-4000-8000-000000000002"
GID3 = "d5000000-0000-4000-8000-000000000003"
GID_LEG1 = "d6000000-0000-4000-8000-000000000001"
GID_LEG2 = "d6000000-0000-4000-8000-000000000002"
# R-01 레거시 호환 픽스처(비객체 card · JSON null/숫자/객체 cardColor)
W = {i: "d7000000-0000-4000-8000-%012d" % i for i in range(1, 7)}
# R-01 직접 INSERT/UPDATE CHECK 테스트용
RA = "d8000000-0000-4000-8000-000000000001"   # owner
RB = "d8000000-0000-4000-8000-000000000002"   # subject (preserved 행)
SUBS = ["d9000000-0000-4000-8000-%012d" % i for i in range(1, 21)]   # INSERT 시도용 subject


def jget(res, key="result"):
    rows = (res or {}).get("rows") or []
    if not rows:
        return {}
    v = rows[0].get(key)
    return v if isinstance(v, dict) else {}


def rows_of(res):
    return (res or {}).get("rows") or []


def one(db, sql, params=None):
    rr = rows_of(db.q(sql, params))
    return rr[0] if rr else {}


def ok(res):
    return bool((res or {}).get("ok"))


class Ctx:
    def __init__(self, page):
        self.p = page
        self.draft = page.evaluate("async (p) => await (await fetch(p)).text()", DRAFT_PATH)
        self.rollback = page.evaluate("async (p) => await (await fetch(p)).text()", ROLLBACK_PATH)

    def exec(self, sql):
        return self.p.evaluate("(s) => window.TC.exec(s)", sql)


def schema_fingerprint(db):
    funcs = rows_of(db.q("""
      select p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')' as sig,
             md5(pg_get_functiondef(p.oid)) as h,
             p.prosecdef as secdef,
             coalesce(array_to_string(p.proconfig, ','), '') as cfg
        from pg_proc p join pg_namespace n on n.oid = p.pronamespace
       where n.nspname = 'public'
       order by 1
    """))
    cols = rows_of(db.q("""
      select table_name, column_name, data_type, is_nullable, coalesce(column_default, '') as d
        from information_schema.columns
       where table_schema = 'public' and table_name in ('profile_cards','cards','archive_entries','gatherings')
       order by 1,2
    """))
    cons = rows_of(db.q("""
      select conrelid::regclass::text as t, conname, pg_get_constraintdef(oid) as def
        from pg_constraint
       where connamespace = 'public'::regnamespace
         and conrelid::regclass::text in ('profile_cards','cards','archive_entries','gatherings')
       order by 1,2
    """))
    trig = rows_of(db.q("""
      select tgrelid::regclass::text as t, tgname
        from pg_trigger where not tgisinternal
         and tgrelid::regclass::text in ('profile_cards','cards','archive_entries','gatherings')
       order by 1,2
    """))
    views = rows_of(db.q("""
      select column_name from information_schema.columns
       where table_schema = 'public' and table_name = 'cards_view' order by ordinal_position
    """))
    fpriv = rows_of(db.q("""
      select p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')' as sig,
             has_function_privilege('anon', p.oid, 'execute') as anon_ok,
             has_function_privilege('authenticated', p.oid, 'execute') as auth_ok
        from pg_proc p join pg_namespace n on n.oid = p.pronamespace
       where n.nspname = 'public' and p.proname like 'tastecard\\_v3\\_%'
       order by 1
    """))
    tpriv = rows_of(db.q("""
      select t, priv,
             has_table_privilege('authenticated', t, priv) as auth_ok,
             has_table_privilege('anon', t, priv) as anon_ok
        from unnest(array['public.profile_cards','public.cards','public.archive_entries','public.cards_view']) as t
       cross join unnest(array['select','insert','update','delete']) as priv
       order by 1,2
    """))
    return {
        "funcs": {x["sig"]: (x["h"], x["secdef"], x["cfg"]) for x in funcs},
        "cols": [(x["table_name"], x["column_name"], x["data_type"], x["is_nullable"], x["d"]) for x in cols],
        "cons": [(x["t"], x["conname"], x["def"]) for x in cons],
        "trig": [(x["t"], x["tgname"]) for x in trig],
        "view": [x["column_name"] for x in views],
        "fpriv": {x["sig"]: (x["anon_ok"], x["auth_ok"]) for x in fpriv},
        "tpriv": {(x["t"], x["priv"]): (x["auth_ok"], x["anon_ok"]) for x in tpriv},
    }


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        db = Db(page)

        # ============================================================
        r.section("0. 부트 · 적용 전 스키마 지문 · 초안 파일 확인")
        boot = db.boot()
        ctx = Ctx(page)
        r.check("M0-1 v2.4 + v3 스키마 부트", boot.get("ok") is True, json.dumps(boot, ensure_ascii=False)[:300])
        r.check("M0-2 초안·롤백 SQL 파일을 불러온다", len(ctx.draft) > 5000 and len(ctx.rollback) > 5000,
                (len(ctx.draft), len(ctx.rollback)))
        fp_before = schema_fingerprint(db)
        r.check("M0-3 적용 전에는 profile_cards/cards 에 card_color 컬럼이 없다",
                not any(c[1] == "card_color" for c in fp_before["cols"]),
                [c for c in fp_before["cols"] if c[1] == "card_color"])
        r.check("M0-4 적용 전에는 set_card_color · set_my_gathering_card_color 함수가 없다",
                not any(s.startswith("tastecard_v3_set_card_color") or s.startswith("tastecard_v3_set_my_gathering_card_color")
                        for s in fp_before["funcs"]),
                [s for s in fp_before["funcs"] if "card_color" in s])

        # ============================================================
        r.section("1. 트랜잭션 실행 (BEGIN → draft → 확인 → ROLLBACK)")
        db.as_owner()
        r.check("M1-1 BEGIN", ok(ctx.exec("begin")))
        tx = ctx.exec(ctx.draft)
        r.check("M1-2 트랜잭션 안에서 초안 SQL 이 오류 없이 실행된다", ok(tx), json.dumps(tx.get("error"), ensure_ascii=False)[:400])
        inside = one(db, """select count(*)::int as n from information_schema.columns
                             where table_schema='public' and table_name='profile_cards' and column_name='card_color'""")
        r.check("M1-3 트랜잭션 안에서는 새 컬럼이 보인다", (inside or {}).get("n") == 1, inside)
        r.check("M1-4 ROLLBACK", ok(ctx.exec("rollback")))
        after_rb = one(db, """select count(*)::int as n from information_schema.columns
                               where table_schema='public' and table_name='profile_cards' and column_name='card_color'""")
        r.check("M1-5 ROLLBACK 뒤에는 새 컬럼이 없다(트랜잭션으로 원자 실행)", (after_rb or {}).get("n") == 0, after_rb)
        fp_after_tx = schema_fingerprint(db)
        r.check("M1-6 ROLLBACK 뒤 스키마 지문이 적용 전과 같다", fp_after_tx == fp_before,
                [k for k in fp_before if fp_before[k] != fp_after_tx[k]])

        # ============================================================
        r.section("2. 레거시 행 준비 → 초안 적용 → 백필 검증")
        db.as_owner()
        # auth.users + profile_cards (card_color 컬럼 없음)
        ctx.exec("""
          insert into auth.users (id, email, is_anonymous) values
            ('%s','u1@example.com',false), ('%s','u2@example.com',false), ('%s','u3@example.com',false),
            ('%s','u4@example.com',false), ('%s','u5@example.com',false), ('%s','u6@example.com',false),
            ('%s',null,true), ('%s','u8@example.com',false), ('%s','u9@example.com',false)
          on conflict (id) do nothing;
          insert into public.profile_cards (user_id, name_ko, theme) values
            ('%s','레거시옵시디언','obsidian'),
            ('%s','레거시아이보리','ivory'),
            ('%s','레거시이상테마','weird'),
            ('%s','레거시아이보리2','obsidian')
          on conflict (user_id) do nothing;
        """ % (U[1], U[2], U[3], U[4], U[5], U[6], U[7], U[8], U[9], U[1], U[2], U[3], U[4]))
        # gatherings + cards (card_color 컬럼 없음)
        ctx.exec("""
          insert into public.gatherings (id, slug, title, owner_id) values
            ('%s','leg-g1','레거시 모임 1','%s'),
            ('%s','leg-g2','레거시 모임 2','%s');
          insert into public.gathering_members (gathering_id, user_id, role) values
            ('%s','%s','host'), ('%s','%s','guest'), ('%s','%s','guest'), ('%s','%s','guest'), ('%s','%s','guest'),
            ('%s','%s','host'), ('%s','%s','guest');
          insert into public.cards (gathering_id, owner_id, name_ko, name_en, theme) values
            ('%s','%s','카드옵시디언','C1','obsidian'),
            ('%s','%s','카드아이보리','C2','ivory'),
            ('%s','%s','카드비정상테마','C3','ivory'),
            ('%s','%s','카드프로필옵시디언','C4','ivory'),
            ('%s','%s','카드익명프로필없음','C5','ivory');
        """ % (GID_LEG1, U[1], GID_LEG2, U[8],
               GID_LEG1, U[1], GID_LEG1, U[2], GID_LEG1, U[3], GID_LEG1, U[4], GID_LEG1, U[7],
               GID_LEG2, U[1], GID_LEG2, U[7],
               GID_LEG1, U[1], GID_LEG1, U[2], GID_LEG1, U[3], GID_LEG1, U[4], GID_LEG1, U[7]))
        # archive_entries 레거시 행 (owner U9, subjects U1..U8)
        ctx.exec("""
          insert into public.archive_entries
            (owner_id, subject_id, card, handle, name_ko, name_en, card_updated_at, card_status, consent_version)
          values
            ('{o}','{u1}','{{"nameKo":"A1","theme":"obsidian"}}'::jsonb,'h1','A1','A1',now(),'preserved','2026-12-v3.0'),
            ('{o}','{u2}','{{"nameKo":"A2","theme":"ivory"}}'::jsonb,'h2','A2','A2',now(),'preserved','2026-12-v3.0'),
            ('{o}','{u3}','{{"nameKo":"A3","theme":"ivory","cardColor":"red"}}'::jsonb,'h3','A3','A3',now(),'preserved','2026-12-v3.0'),
            ('{o}','{u4}','{{"nameKo":"A4","theme":"ivory","cardColor":"#aabbcc"}}'::jsonb,'h4','A4','A4',now(),'preserved','2026-12-v3.0'),
            ('{o}','{u5}','{{"nameKo":"A5","theme":"ivory","cardColor":"Navy"}}'::jsonb,'h5','A5','A5',now(),'revoked','2026-12-v3.0'),
            ('{o}','{u6}','{{"nameKo":"A6","theme":"ivory","cardColor":"Rose"}}'::jsonb,'h6','A6','A6',now(),'not_consented','2026-12-v3.0'),
            ('{o}','{u7}',null,null,null,null,null,'preserved','2026-12-v3.0'),
            ('{o}','{u8}','{{"nameKo":"A8","theme":"obsidian","cardColor":"Forest Green"}}'::jsonb,'h8','A8','A8',now(),'preserved','2026-12-v3.0');
        """.format(o=U[9], u1=U[1], u2=U[2], u3=U[3], u4=U[4], u5=U[5], u6=U[6], u7=U[7], u8=U[8]))
        # [R-01] 레거시 preserved 변형: cardColor JSON null/숫자/객체, card 가 배열/문자열/숫자
        ctx.exec("""
          insert into auth.users (id, email, is_anonymous) values
            ('%s','w1@example.com',false), ('%s','w2@example.com',false), ('%s','w3@example.com',false),
            ('%s','w4@example.com',false), ('%s','w5@example.com',false), ('%s','w6@example.com',false)
          on conflict (id) do nothing;
        """ % (W[1], W[2], W[3], W[4], W[5], W[6]))
        ctx.exec("""
          insert into public.archive_entries
            (owner_id, subject_id, card, handle, name_ko, name_en, card_updated_at, card_status, consent_version)
          values
            ('{o}','{w1}','{{"nameKo":"A10","theme":"obsidian","cardColor":null}}'::jsonb,'h10','A10','A10',now(),'preserved','2026-12-v3.0'),
            ('{o}','{w2}','{{"nameKo":"A11","theme":"ivory","cardColor":123}}'::jsonb,'h11','A11','A11',now(),'preserved','2026-12-v3.0'),
            ('{o}','{w3}','{{"nameKo":"A12","theme":"ivory","cardColor":{{"x":1}}}}'::jsonb,'h12','A12','A12',now(),'preserved','2026-12-v3.0'),
            ('{o}','{w4}','["nameKo"]'::jsonb,'h13','A13','A13',now(),'preserved','2026-12-v3.0'),
            ('{o}','{w5}','"텍스트"'::jsonb,'h14','A14','A14',now(),'preserved','2026-12-v3.0'),
            ('{o}','{w6}','42'::jsonb,'h15','A15','A15',now(),'preserved','2026-12-v3.0');
        """.format(o=U[9], w1=W[1], w2=W[2], w3=W[3], w4=W[4], w5=W[5], w6=W[6]))
        pre = one(db, "select count(*)::int as n from public.profile_cards")
        r.check("M2-1 레거시 데이터 준비(프로필 4 · 카드 5 · Archive 14)", (pre or {}).get("n") == 4, pre)

        applied = ctx.exec(ctx.draft)
        r.check("M2-2 초안 SQL 이 PGlite 에서 구문·실행 오류 없이 적용된다", ok(applied),
                json.dumps(applied.get("error"), ensure_ascii=False)[:500])

        pc = {x["user_id"]: x["card_color"] for x in rows_of(db.q(
            "select user_id::text as user_id, card_color from public.profile_cards where user_id in ($1,$2,$3,$4)",
            [U[1], U[2], U[3], U[4]]))}
        r.check("M2-3 profile_cards 백필: obsidian→Obsidian · ivory→Ivory · 이상 theme→Ivory",
                pc.get(U[1]) == "Obsidian" and pc.get(U[2]) == "Ivory" and pc.get(U[3]) == "Ivory" and pc.get(U[4]) == "Obsidian", pc)
        cc = {(x["owner_id"], x["name_ko"]): x["card_color"] for x in rows_of(db.q(
            "select owner_id::text as owner_id, name_ko, card_color from public.cards where gathering_id = $1", [GID_LEG1]))}
        r.check("M2-4 cards 백필: 주인 개인 컬러 상속(Obsidian/Ivory) · 프로필 없는 익명→Ivory",
                cc.get((U[1], "카드옵시디언")) == "Obsidian" and cc.get((U[2], "카드아이보리")) == "Ivory"
                and cc.get((U[3], "카드비정상테마")) == "Ivory" and cc.get((U[4], "카드프로필옵시디언")) == "Obsidian"
                and cc.get((U[7], "카드익명프로필없음")) == "Ivory", cc)

        arch = {x["subject_id"]: x for x in rows_of(db.q("""
            select subject_id::text as subject_id, card_status, card, handle, name_ko, card_updated_at
              from public.archive_entries where owner_id = $1
        """, [U[9]]))}
        def acolor(sid):
            c = arch.get(sid, {}).get("card")
            return c.get("cardColor") if isinstance(c, dict) else None
        r.check("M2-5 Archive preserved 백필: theme obsidian→Obsidian · ivory→Ivory", acolor(U[1]) == "Obsidian" and acolor(U[2]) == "Ivory",
                (acolor(U[1]), acolor(U[2])))
        r.check("M2-6 Archive 잘못·소문자 cardColor: 이상값은 theme 로 대체, 소문자 HEX 는 대문자로",
                acolor(U[3]) == "Ivory" and acolor(U[4]) == "#AABBCC" and acolor(U[8]) == "Forest Green",
                (acolor(U[3]), acolor(U[4]), acolor(U[8])))
        a5 = arch.get(U[5], {})
        r.check("M2-7 비보존(revoked) 레거시 행: card·handle·name·card_updated_at 모두 NULL 로 정리(색도 함께 소멸)",
                a5.get("card_status") == "revoked" and a5.get("card") is None and a5.get("handle") is None
                and a5.get("name_ko") is None and a5.get("card_updated_at") is None, a5)
        a6 = arch.get(U[6], {})
        r.check("M2-8 비보존(not_consented) 레거시 행에 남은 payload 도 NULL 로 정리",
                a6.get("card") is None and a6.get("handle") is None and a6.get("name_ko") is None, a6)
        a7 = arch.get(U[7], {})
        r.check("M2-9 card 없는 preserved 레거시 행은 not_consented 로 내려간다",
                a7.get("card_status") == "not_consented" and a7.get("card") is None, a7)
        r.check("M2-10 Archive 에 별도 card_color 컬럼은 없다(단일 출처 = card jsonb)",
                one(db, """select count(*)::int as n from information_schema.columns
                            where table_schema='public' and table_name='archive_entries' and column_name='card_color'""").get("n") == 0)
        r.check("M2-11 모임 공용 gatherings.room_card_color 컬럼·상속 트리거가 없다",
                one(db, """select count(*)::int as n from information_schema.columns
                            where table_schema='public' and table_name='gatherings' and column_name='room_card_color'""").get("n") == 0
                and one(db, "select count(*)::int as n from pg_trigger where tgname='tastecard_v3_gatherings_room_color_trg'").get("n") == 0)

        # 컬럼 기본값·트리거 동작 (백필 뒤 새 INSERT)
        ctx.exec("""
          insert into public.cards (gathering_id, owner_id, name_ko) values ('%s','%s','새카드상속테스트'), ('%s','%s','새카드익명테스트');
        """ % (GID_LEG2, U[1], GID_LEG2, U[7]))
        nc = {x["name_ko"]: x["card_color"] for x in rows_of(db.q(
            "select name_ko, card_color from public.cards where gathering_id = $1", [GID_LEG2]))}
        r.check("M2-12 새 카드 INSERT 시 주인 개인 컬러 상속(트리거) · 프로필 없는 익명은 Ivory",
                nc.get("새카드상속테스트") == "Obsidian" and nc.get("새카드익명테스트") == "Ivory", nc)

        # [R-01] 기존 preserved 행 호환 — 비정한 cardColor 타입은 theme 로 유도, 비객체 card 는 not_consented 로 강등
        r.check("M2-13 [R-01] Archive preserved 백필: cardColor JSON null·숫자·객체 → theme 에서 유도(Obsidian/Ivory/Ivory)",
                acolor(W[1]) == "Obsidian" and acolor(W[2]) == "Ivory" and acolor(W[3]) == "Ivory",
                (acolor(W[1]), acolor(W[2]), acolor(W[3])))
        nonobj = [arch.get(W[i], {}) for i in (4, 5, 6)]
        r.check("M2-14 [R-01] preserved 인데 card 가 배열·문자열·숫자인 레거시 행은 not_consented 로 내리고 payload 를 NULL 로 정리",
                all(x.get("card_status") == "not_consented" and x.get("card") is None and x.get("handle") is None
                    and x.get("name_ko") is None and x.get("card_updated_at") is None for x in nonobj), nonobj)
        cdef = (one(db, """select pg_get_constraintdef(oid) as def from pg_constraint
                          where conname = 'archive_entries_card_color_valid_check'""") or {}).get("def", "") or ""
        r.check("M2-15 [R-01] CHECK 정의에 SQL NULL 차단 구문(IS NOT NULL)과 jsonb_typeof object/string 검증이 있다",
                "IS NOT NULL" in cdef and "jsonb_typeof(card) = 'object'" in cdef and "'string'" in cdef, cdef[:400])

        # ============================================================
        r.section("3. 컬러 정규화 · profile.save ↔ set_card_color 계약 · 낙관적 동시성 (P1-2 · P1-3)")
        db.as_perm(V1, "v1@example.com")
        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="브이원"), "p_expected_version": 0,
                                                        "p_adult_confirmed": True, "p_handle": "v1_draft"})
        out = jget(res)
        r.check("M3-1 기본 컬러는 Ivory · version=1 · cardColor 가 최상위와 card 안에 있다",
                out.get("ok") is True and out.get("version") == 1 and out.get("cardColor") == "Ivory"
                and (out.get("card") or {}).get("cardColor") == "Ivory", json.dumps(out, ensure_ascii=False)[:300])

        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="브이원", cardColor="burgundy"),
                                                        "p_expected_version": 1})
        save_out = jget(res)
        r.check("M3-2 profile.save 의 cardColor 검증·정규화(burgundy→Burgundy) · version 증가",
                save_out.get("ok") is True and save_out.get("cardColor") == "Burgundy"
                and (save_out.get("card") or {}).get("cardColor") == "Burgundy" and save_out.get("version") == 2,
                json.dumps(save_out, ensure_ascii=False)[:300])

        # set_card_color — 같은 검증·같은 반환 DTO·같은 version 필드
        res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": "#aBbCcD", "p_expected_version": 2})
        set_out = jget(res)
        r.check("M3-3 set_card_color: 소문자 HEX 대문자 정규화 · version=3",
                set_out.get("ok") is True and set_out.get("cardColor") == "#ABBCCD" and set_out.get("version") == 3
                and (set_out.get("card") or {}).get("cardColor") == "#ABBCCD",
                json.dumps(set_out, ensure_ascii=False)[:300])
        r.check("M3-4 profile.save 와 set_card_color 의 반환 DTO 키·version 필드가 같다",
                sorted(save_out.keys()) == sorted(set_out.keys()) and save_out.get("version") == 2
                and set_out.get("version") == 3 and save_out.get("created") is False and set_out.get("created") is False,
                (sorted(save_out.keys()), sorted(set_out.keys())))

        res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": "navy", "p_expected_version": 3})
        o = jget(res)
        r.check("M3-5 프리셋 소문자('navy')는 정규 이름 'Navy' 로 정규화", o.get("ok") is True and o.get("cardColor") == "Navy", o)
        res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": "forest_green", "p_expected_version": o.get("version")})
        o = jget(res)
        r.check("M3-6 프리셋 '_' 표기('forest_green')는 'Forest Green' 로 정규화", o.get("cardColor") == "Forest Green", o)

        cur_v = o.get("version")
        bads = ["red", "#12345", "#1234567", "rgb(0,0,0)", "", "   ", "112233", "javascript:alert(1)"]
        bad_ok = True
        bad_seen = []
        for b in bads:
            res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": b, "p_expected_version": cur_v})
            if err_hint(res) != "invalid_input" or err_code(res) != "22023":
                bad_ok = False
                bad_seen.append((b, err_hint(res), err_code(res)))
        r.check("M3-7 set_card_color 잘못된 값 8종 → 22023 invalid_input", bad_ok, bad_seen[:3])

        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="브이원", cardColor="red"),
                                                        "p_expected_version": cur_v})
        r.check("M3-8 profile.save 도 같은 규칙: 잘못된 cardColor → invalid_input(22023)",
                err_hint(res) == "invalid_input" and err_code(res) == "22023", (err_hint(res), err_code(res)))
        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="브이원", cardColor=""),
                                                        "p_expected_version": cur_v})
        r.check("M3-9 profile.save cardColor 빈 문자열도 invalid_input", err_hint(res) == "invalid_input", err_hint(res))

        # 버전 충돌(개인)
        res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": "Sage", "p_expected_version": cur_v - 1})
        conf = jget(res)
        r.check("M3-10 오래된 expected_version → {ok:false, hint:'version_conflict', serverVersion, serverCard}",
                conf.get("ok") is False and conf.get("hint") == "version_conflict"
                and conf.get("serverVersion") == cur_v and (conf.get("serverCard") or {}).get("version") == cur_v, conf)
        row = one(db, "select card_color, version from public.profile_cards where user_id = $1", [V1])
        r.check("M3-11 버전 충돌 시 색·버전은 바뀌지 않는다", row.get("card_color") == "Forest Green" and row.get("version") == cur_v, row)

        # save_profile_card: cardColor 없음/null 유지 · HEX 정규화
        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="브이원"), "p_expected_version": cur_v})
        o = jget(res)
        r.check("M3-12 profile.save 에서 cardColor 를 생략하면 기존 색 유지 · version+1",
                o.get("ok") is True and o.get("cardColor") == "Forest Green" and o.get("version") == cur_v + 1, o)
        p2 = card_payload(nameKo="브이원"); p2["cardColor"] = None
        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": p2, "p_expected_version": cur_v + 1})
        o = jget(res)
        r.check("M3-13 profile.save cardColor:null 도 기존 색 유지", o.get("ok") is True and o.get("cardColor") == "Forest Green", o)
        res = db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="브이원", cardColor="#12ab34"),
                                                        "p_expected_version": cur_v + 2})
        o = jget(res)
        r.check("M3-14 profile.save cardColor HEX 대문자 정규화", o.get("cardColor") == "#12AB34", o)

        # 내 프로필 조회
        prof = jget(db.rpc("tastecard_v3_get_my_profile", {}))
        r.check("M3-15 get_my_profile 에 cardColor(최상위·card) · version 이 일치",
                prof.get("cardColor") == "#12AB34" and (prof.get("card") or {}).get("cardColor") == "#12AB34"
                and prof.get("version") == (cur_v + 3), (prof.get("cardColor"), prof.get("version")))

        # ============================================================
        r.section("4. P1-1 최소 공개 프로필에는 cardColor 가 없습니다")
        db.as_owner()
        # V2 프로필(팔로워가 볼 대상)
        db.as_perm(V2, "v2@example.com")
        db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="브이투", nameEn="V2", cardColor="Rose"),
                                                  "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": "v2_draft"})
        db.as_perm(V3, "v3@example.com")
        db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo="브이쓰리", nameEn="V3", cardColor="Navy"),
                                                  "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": "v3_draft"})
        # V1 이 V2 를 팔로우하지 않은 상태 (minimal)
        db.as_perm(V1, "v1@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        minimal = jget(res)
        r.check("M4-1 비팔로워 minimal 뷰: 필드는 5개뿐 · cardColor 키 없음",
                minimal.get("view") == "minimal"
                and set(minimal.keys()) == {"view", "userId", "handle", "displayName", "relationship"}
                and "cardColor" not in json.dumps(minimal), json.dumps(minimal, ensure_ascii=False)[:200])

        # pending (요청자 V1 → 대상 V2)
        db.as_owner()
        ctx.exec("""insert into public.follow_requests (requester_id, target_id, status) values ('%s','%s','pending')""" % (V1, V2))
        db.as_perm(V1, "v1@example.com")
        pout = jget(db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2}))
        db.as_perm(V2, "v2@example.com")
        pin = jget(db.rpc("tastecard_v3_get_shared_profile", {"p_user": V1}))
        r.check("M4-2 요청 대기(pending_out) request_stage 뷰에 cardColor 없음 · card 없음",
                pout.get("view") == "request_stage" and "cardColor" not in json.dumps(pout) and "card" not in pout,
                json.dumps(pout, ensure_ascii=False)[:200])
        r.check("M4-3 요청 대기(pending_in) request_stage 뷰에 cardColor 없음 · card 없음",
                pin.get("view") == "request_stage" and "cardColor" not in json.dumps(pin) and "card" not in pin,
                json.dumps(pin, ensure_ascii=False)[:200])

        # 이름 검색 (기본 허용) — V1 이 V2 이름을 검색
        db.as_perm(V1, "v1@example.com")
        sr = jget(db.rpc("tastecard_v3_search_profiles", {"p_query": "브이투", "p_mode": "both"}))
        items = sr.get("items") or []
        r.check("M4-4 이름 검색 결과에 cardColor·card 키 없음 (최소 5필드)",
                len(items) >= 1 and all(set(x.keys()) == {"userId", "handle", "displayName", "matchKind", "relationship"} for x in items)
                and "cardColor" not in json.dumps(sr), items[:1])

        # 승인(following) — 이때만 cardColor 가 보인다
        db.as_owner()
        ctx.exec("""delete from public.follow_requests where requester_id='%s' and target_id='%s';
                    insert into public.follows (follower_id, followee_id) values ('%s','%s') on conflict do nothing;
                    insert into public.follow_permissions (follower_id, followee_id) values ('%s','%s') on conflict do nothing;"""
                 % (V1, V2, V1, V2, V1, V2))
        db.as_perm(V1, "v1@example.com")
        fol = jget(db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2}))
        r.check("M4-5 승인된 팔로워 following 뷰에만 cardColor(Rose) · card.cardColor 가 실린다",
                fol.get("view") == "following" and fol.get("cardColor") == "Rose"
                and (fol.get("card") or {}).get("cardColor") == "Rose", json.dumps({k: fol.get(k) for k in ("view", "cardColor")}))
        fl = jget(db.rpc("tastecard_v3_list_following", {}))
        fitems = fl.get("items") or []
        r.check("M4-6 list_following 항목 card 에 cardColor(Rose) 가 있다",
                len(fitems) >= 1 and all((x.get("card") or {}).get("cardColor") for x in fitems), fitems[:1])

        # 차단 — 오류만, payload 없음
        db.as_owner()
        ctx.exec("insert into public.blocks (blocker_id, blocked_id) values ('%s','%s') on conflict do nothing" % (V2, V1))
        db.as_perm(V1, "v1@example.com")
        res = db.rpc("tastecard_v3_get_shared_profile", {"p_user": V2})
        r.check("M4-7 차단 관계는 not_found(P0001) 로 닫힌다(응답에 cardColor 없음)",
                err_hint(res) == "not_found" and err_code(res) == "P0001", (err_hint(res), err_code(res)))
        db.as_owner()
        ctx.exec("delete from public.blocks where blocker_id='%s' and blocked_id='%s'" % (V2, V1))

        # card_json(uid,false) 에는 cardColor 없음 — 전체 보기에만
        small = jget(db.rpc("tastecard_v3_card_json", {"p": V2, "p_full": False}))
        full = jget(db.rpc("tastecard_v3_card_json", {"p": V2, "p_full": True}))
        r.check("M4-8 card_json(p_full=false) 최소 보기에는 cardColor 없음 · full 에는 있음",
                "cardColor" not in json.dumps(small) and full.get("cardColor") == "Rose"
                and (full.get("card") or {}).get("cardColor") == "Rose", (small, full.get("cardColor")))

        # ============================================================
        r.section("5. P0-01 참석자별 모임 명함 컬러 · 익명 게스트 · 버전")
        db.as_owner()
        # 정식 H(Burgundy), G(Sage), 익명 A(프로필 없음), 비멤버 N
        for uid, email, handle, color in ((H, "host@example.com", "host_draft", "Burgundy"),
                                          (G, "guest@example.com", "guest_draft", "Sage"),
                                          (N, "non@example.com", "non_draft", "Ivory")):
            db.as_perm(uid, email)
            db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo=handle, cardColor=color),
                                                      "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": handle})
        # 익명 게스트 A 는 참여 시 as_anon_user 로 auth.users 에 들어갑니다

        # H 모임 생성
        db.as_perm(H, "host@example.com")
        cr = jget(db.rpc("tastecard_create_gathering", {"p_title": "초안 모임 1", "p_adult_confirmed": True}))
        gid1, slug1, tok1 = cr.get("id"), cr.get("slug"), cr.get("invite_token")
        r.check("M5-1 (준비) H 가 모임 생성", bool(gid1 and slug1 and tok1), cr)

        def join_as(uid, slug, tok, is_perm_email=None):
            if is_perm_email:
                db.as_perm(uid, is_perm_email)
            else:
                db.as_anon_user(uid)
            at = jget(db.rpc("tastecard_begin_join_attempt", {"p_slug": slug}))
            return jget(db.rpc("tastecard_join_gathering", {"p_slug": slug, "p_invite_token": tok,
                                                             "p_consent": True, "p_attempt_id": at.get("attempt_id"),
                                                             "p_adult_confirmed": True}))

        r.check("M5-2 G(정식)·A(익명) 참여", bool(join_as(G, slug1, tok1, "guest@example.com")) and bool(join_as(A, slug1, tok1)), None)

        def save_gcard(uid, gid, name, is_perm_email=None):
            if is_perm_email:
                db.as_perm(uid, is_perm_email)
            else:
                db.as_anon_user(uid)
            return jget(db.rpc("tastecard_save_card", {
                "p_gathering": gid, "p_payload": {"name_ko": name, "name_en": name, "likes": ["가상"]}, "p_consent": True}))

        cH = save_gcard(H, gid1, "호스트", "host@example.com")
        cG = save_gcard(G, gid1, "게스트", "guest@example.com")
        cA = save_gcard(A, gid1, "익명게스트")
        r.check("M5-3 카드 INSERT 시 각자 개인 컬러 상속: H Burgundy · G Sage · 익명 A Ivory",
                cH.get("card_color") == "Burgundy" and cG.get("card_color") == "Sage" and cA.get("card_color") == "Ivory",
                (cH.get("card_color"), cG.get("card_color"), cA.get("card_color")))

        # 개인 컬러 변경 → 모임 명함 컬러 불변
        db.as_perm(H, "host@example.com")
        db.rpc("tastecard_v3_set_card_color", {"p_card_color": "Navy", "p_expected_version": 1})
        ownH = one(db, "select card_color from public.cards where gathering_id=$1 and owner_id=$2", [gid1, H])
        r.check("M5-4 개인 컬러를 Navy 로 바꿔도 모임 명함 컬러는 Burgundy 유지(독립)",
                ownH.get("card_color") == "Burgundy", ownH)

        # 같은 사람의 두 번째 모임 → 현재 개인 컬러(Navy) 상속, 첫 모임과 독립
        db.as_perm(H, "host@example.com")
        cr2 = jget(db.rpc("tastecard_create_gathering", {"p_title": "초안 모임 2", "p_adult_confirmed": True}))
        gid2, slug2, tok2 = cr2.get("id"), cr2.get("slug"), cr2.get("invite_token")
        cH2 = save_gcard(H, gid2, "호스트2", "host@example.com")
        rows = rows_of(db.q("select gathering_id::text as g, card_color from public.cards where owner_id=$1 and gathering_id in ($2,$3)", [H, gid1, gid2]))
        gmap = {x["g"]: x["card_color"] for x in rows}
        r.check("M5-5 같은 사람의 모임 명함 컬러는 모임마다 독립(모임1 Burgundy · 모임2 Navy 상속)",
                gmap.get(gid1) == "Burgundy" and gmap.get(gid2) == "Navy" and cH2.get("card_color") == "Navy", gmap)

        # 익명 A 가 자기 모임 명함 색 변경 — 정식 계정 요구 없음
        db.as_anon_user(A)
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "rose", "p_expected_version": 1})
        o = jget(res)
        r.check("M5-6 익명 게스트 A 도 자기 모임 명함 색을 바꿀 수 있다(rose→Rose, version 2)",
                o.get("ok") is True and o.get("cardColor") == "Rose" and o.get("version") == 2, o)
        cols = {x["owner_id"]: x["card_color"] for x in rows_of(db.q(
            "select owner_id::text as owner_id, card_color from public.cards where gathering_id=$1", [gid1]))}
        r.check("M5-7 A 변경 뒤에도 H(Burgundy)·G(Sage) 카드 색은 그대로",
                cols.get(A) == "Rose" and cols.get(H) == "Burgundy" and cols.get(G) == "Sage", cols)

        # G 변경 + 버전 충돌
        db.as_perm(G, "guest@example.com")
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "#1b2430", "p_expected_version": 1})
        o = jget(res)
        r.check("M5-8 G 모임 명함 컬러 자유 HEX(#1b2430→#1B2430) · version 2",
                o.get("ok") is True and o.get("cardColor") == "#1B2430" and o.get("version") == 2, o)
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Lavender", "p_expected_version": 1})
        conf = jget(res)
        r.check("M5-9 오래된 기대 버전 → version_conflict + serverVersion·serverCardColor",
                conf.get("ok") is False and conf.get("hint") == "version_conflict"
                and conf.get("serverVersion") == 2 and conf.get("serverCardColor") == "#1B2430", conf)
        g_row = one(db, "select card_color, card_color_version from public.cards where gathering_id=$1 and owner_id=$2", [gid1, G])
        r.check("M5-10 버전 충돌 시 G 카드 색·버전 불변", g_row.get("card_color") == "#1B2430" and g_row.get("card_color_version") == 2, g_row)
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Lavender", "p_expected_version": 2})
        r.check("M5-11 올바른 기대 버전이면 성공 · version 3", jget(res).get("ok") is True and jget(res).get("version") == 3, jget(res))

        # 호스트도 '남의 카드 색'은 바꿀 수 없다 — 인자에 대상이 없고, 직접 UPDATE 도 권한 거부
        db.as_perm(H, "host@example.com")
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Forest Green", "p_expected_version": 1})
        r.check("M5-12 호스트가 RPC 를 불러도 자기 카드만 바뀐다(H Forest Green · G Lavender · A Rose)",
                jget(res).get("ok") is True
                and {x["owner_id"]: x["card_color"] for x in rows_of(db.q(
                    "select owner_id::text as owner_id, card_color from public.cards where gathering_id=$1", [gid1]))}
                == {H: "Forest Green", G: "Lavender", A: "Rose"},
                rows_of(db.q("select owner_id::text as owner_id, card_color from public.cards where gathering_id=$1", [gid1])))
        upd = db.exec("update public.cards set card_color='Obsidian' where gathering_id='%s' and owner_id='%s'" % (gid1, G))
        r.check("M5-13 호스트(authenticated)의 cards 직접 UPDATE 는 권한 거부", upd.get("ok") is False
                and "permission denied" in (err_msg(upd) or upd.get("error", {}).get("message", "")).lower(), upd.get("error", {}).get("message", "")[:120])
        g_row2 = one(db, "select card_color from public.cards where gathering_id=$1 and owner_id=$2", [gid1, G])
        r.check("M5-14 직접 UPDATE 시도 뒤에도 G 카드 색 Lavender 유지", g_row2.get("card_color") == "Lavender", g_row2)

        # 비멤버 · 카드 없는 멤버 · 잘못된 값 · 닫힌 모임
        db.as_perm(N, "non@example.com")
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Sage", "p_expected_version": 1})
        r.check("M5-15 비멤버는 42501 not_member", err_code(res) == "42501" and err_hint(res) == "not_member", (err_code(res), err_hint(res)))

        join_as(G, slug2, tok2, "guest@example.com")  # G 가 모임2 참여하지만 카드 저장 전
        db.as_perm(G, "guest@example.com")
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid2, "p_card_color": "Sage", "p_expected_version": 1})
        r.check("M5-16 모임원이지만 카드 행이 없으면 not_found(먼저 카드 저장 필요)",
                err_hint(res) == "not_found", (err_hint(res), err_msg(res)[:100]))

        db.as_perm(G, "guest@example.com")
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "red", "p_expected_version": 3})
        r.check("M5-17 잘못된 컬러 값 → 22023 invalid_input", err_code(res) == "22023" and err_hint(res) == "invalid_input",
                (err_code(res), err_hint(res)))

        db.as_owner()
        ctx.exec("update public.gatherings set status='closed' where id='%s'" % gid2)
        db.as_perm(G, "guest@example.com")
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid2, "p_card_color": "Sage", "p_expected_version": 1})
        r.check("M5-18 닫힌 모임은 gathering_closed(또는 카드 없음 not_found 전에 상태 거부)",
                err_hint(res) in ("gathering_closed",), (err_hint(res), err_msg(res)[:100]))
        db.as_owner()
        ctx.exec("update public.gatherings set status='active' where id='%s'" % gid2)

        # get_my_gathering_card · list_gatherings (익명 포함)
        db.as_anon_user(A)
        mgc = jget(db.rpc("tastecard_v3_get_my_gathering_card", {"p_gathering": gid1}))
        r.check("M5-19 익명 A 도 get_my_gathering_card 로 자기 모임 카드 색(Rose)·version 을 읽는다",
                mgc.get("exists") is True and mgc.get("cardColor") == "Rose" and mgc.get("version") == 2
                and (mgc.get("card") or {}).get("cardColor") == "Rose", mgc)
        db.as_perm(G, "guest@example.com")
        lg = jget(db.rpc("tastecard_v3_list_gatherings", {}))
        lgi = next((x for x in (lg.get("items") or []) if x.get("id") == gid1), {})
        r.check("M5-20 list_gatherings: 내 모임 명함 색은 호출자 기준(myCardColor Lavender · version 3) · roomCardColor 없음",
                lgi.get("myCardColor") == "Lavender" and lgi.get("myCardColorVersion") == 3 and "roomCardColor" not in lgi, lgi)
        db.as_perm(H, "host@example.com")
        lgh = next((x for x in (jget(db.rpc("tastecard_v3_list_gatherings", {})).get("items") or []) if x.get("id") == gid1), {})
        r.check("M5-21 같은 모임이라도 호출자별 myCardColor 가 다르다(H Forest Green · A Rose)",
                lgh.get("myCardColor") == "Forest Green" and lgh.get("myCardColorVersion") == 2, lgh)

        # 함수 보안 속성(P1-6)
        sec = rows_of(db.q("""
          select p.proname, p.prosecdef, coalesce(array_to_string(p.proconfig, ','), '') as cfg,
                 has_function_privilege('anon', p.oid, 'execute') as anon_ok,
                 has_function_privilege('authenticated', p.oid, 'execute') as auth_ok
            from pg_proc p join pg_namespace n on n.oid = p.pronamespace
           where n.nspname='public' and p.proname in
             ('tastecard_v3_set_card_color','tastecard_v3_set_my_gathering_card_color',
              'tastecard_v3_normalize_card_color','tastecard_v3_cards_card_color_default')
           order by 1
        """))
        smap = {x["proname"]: x for x in sec}
        r.check("M5-22 신규 함수 4개 모두 SECURITY DEFINER + search_path=public, pg_temp",
                all(x["prosecdef"] is True and "search_path=public,pg_temp" in x["cfg"].replace(" ", "") for x in sec),
                sec)
        r.check("M5-23 공개 RPC 2개는 authenticated 만(anon 불가) · 내부 헬퍼/트리거 함수는 authenticated 도 불가",
                smap.get("tastecard_v3_set_card_color", {}).get("auth_ok") is True
                and smap.get("tastecard_v3_set_card_color", {}).get("anon_ok") is False
                and smap.get("tastecard_v3_set_my_gathering_card_color", {}).get("auth_ok") is True
                and smap.get("tastecard_v3_set_my_gathering_card_color", {}).get("anon_ok") is False
                and smap.get("tastecard_v3_normalize_card_color", {}).get("auth_ok") is False
                and smap.get("tastecard_v3_cards_card_color_default", {}).get("auth_ok") is False, sec)

        sigs = rows_of(db.q("""select pg_get_function_identity_arguments(p.oid) as args from pg_proc p
                                join pg_namespace n on n.oid=p.pronamespace
                               where n.nspname='public' and p.proname='tastecard_v3_set_my_gathering_card_color'"""))
        r.check("M5-24 set_my_gathering_card_color 인자에 대상 사용자/카드가 없다(자기 카드만: 모임·색·기대버전)",
                len(sigs) == 1 and sigs[0]["args"] == "p_gathering uuid, p_card_color text, p_expected_version integer", sigs)

        # ============================================================
        r.section("6. P0-02 Archive 파기 정합성 (3경로 + CHECK)")
        db.as_owner()
        for uid, email, handle, color in ((D1, "d1@example.com", "d1_draft", "Ivory"),
                                          (S1, "s1@example.com", "s1_draft", "Rose"),
                                          (S2, "s2@example.com", "s2_draft", "Navy")):
            db.as_perm(uid, email)
            db.rpc("tastecard_v3_save_profile_card", {"p_card": card_payload(nameKo=handle, cardColor=color),
                                                      "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": handle})
        # S1 동의 ON + D1→S1 팔로우
        db.as_perm(S1, "s1@example.com")
        db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2026-12-v3.0"})
        db.as_owner()
        ctx.exec("insert into public.follows (follower_id, followee_id) values ('%s','%s') on conflict do nothing" % (D1, S1))
        db.as_perm(D1, "d1@example.com")
        unf = jget(db.rpc("tastecard_v3_unfollow", {"p_target": S1}))
        ar1 = one(db, "select card_status, card from public.archive_entries where owner_id=$1 and subject_id=$2", [D1, S1])
        r.check("M6-1 언팔로우 → 보존 스냅샷 card 안에 그 시점 색(Rose)이 고정",
                unf.get("archived") == "preserved" and ar1.get("card_status") == "preserved"
                and (ar1.get("card") or {}).get("cardColor") == "Rose", ar1.get("card_status"))

        # 원 주인 개인 색 변경 → 스냅샷 불변
        db.as_perm(S1, "s1@example.com")
        db.rpc("tastecard_v3_set_card_color", {"p_card_color": "Sand", "p_expected_version": 1})
        db.as_owner()
        ar1b = one(db, "select card from public.archive_entries where owner_id=$1 and subject_id=$2", [D1, S1])
        r.check("M6-2 원 주인이 개인 색을 Sand 로 바꿔도 Archive 스냅샷 색은 Rose 유지",
                (ar1b.get("card") or {}).get("cardColor") == "Rose", (ar1b.get("card") or {}).get("cardColor"))

        # (a) 동의 철회 → 즉시 파기(card=null → 색도 소멸)
        db.as_perm(S1, "s1@example.com")
        res = db.rpc("tastecard_v3_set_archive_consent", {"p_allow": False})
        db.as_owner()
        ar2 = one(db, "select card_status, card, handle, name_ko, name_en, card_updated_at from public.archive_entries where owner_id=$1 and subject_id=$2", [D1, S1])
        r.check("M6-3 (a) 동의 철회 → card_status=revoked · card=null(색·payload 함께 NULL) · 이름·핸들 NULL",
                jget(res).get("ok") is True and ar2.get("card_status") == "revoked" and ar2.get("card") is None
                and ar2.get("handle") is None and ar2.get("name_ko") is None and ar2.get("card_updated_at") is None, ar2)
        # UI 가 보는 상세 응답에도 색이 없어야 한다
        db.as_perm(D1, "d1@example.com")
        det = jget(db.rpc("tastecard_v3_get_archive", {"p_subject": S1}))
        r.check("M6-4 철회 뒤 get_archive: cardStatus=revoked · card=null (cardColor 없음)",
                det.get("cardStatus") == "revoked" and det.get("card") is None and "cardColor" not in json.dumps(det), det.get("cardStatus"))

        # CHECK 제약이 파기·위조를 강제 (owner 직접 SQL)
        db.as_owner()
        c1 = ctx.exec("update public.archive_entries set card_status='not_consented', card='{\"nameKo\":\"위조\",\"theme\":\"ivory\",\"cardColor\":\"Ivory\"}'::jsonb where owner_id='%s' and subject_id='%s'" % (D1, S1))
        r.check("M6-5 CHECK: 비보존 상태로 card payload 를 남기면 거부(23514)", c1.get("ok") is False
                and str((c1.get("error") or {}).get("code")) == "23514", (c1.get("error") or {}).get("code"))
        c2 = ctx.exec("update public.archive_entries set card_status='preserved', card='{\"nameKo\":\"위조\",\"theme\":\"ivory\",\"cardColor\":\"red\"}'::jsonb where owner_id='%s' and subject_id='%s'" % (D1, S1))
        r.check("M6-6 CHECK: preserved 인데 잘못된 cardColor 면 거부(23514)", c2.get("ok") is False
                and str((c2.get("error") or {}).get("code")) == "23514", (c2.get("error") or {}).get("code"))
        c3 = ctx.exec("update public.archive_entries set card='{}'::jsonb where owner_id='%s' and subject_id='%s'" % (D1, S1))
        r.check("M6-7 CHECK: revoked 행에 card 를 다시 넣으면 거부(23514)", c3.get("ok") is False
                and str((c3.get("error") or {}).get("code")) == "23514", (c3.get("error") or {}).get("code"))

        # (b) 명함 삭제 → purged · card null
        db.as_perm(S1, "s1@example.com")
        db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2026-12-v3.0"})
        db.as_owner()
        ctx.exec("insert into public.follows (follower_id, followee_id) values ('%s','%s') on conflict do nothing" % (D1, S1))
        db.as_perm(D1, "d1@example.com")
        db.rpc("tastecard_v3_unfollow", {"p_target": S1})
        ar3 = one(db, "select card_status, card from public.archive_entries where owner_id=$1 and subject_id=$2", [D1, S1])
        r.check("M6-8 재보존 스냅샷(Sand)", ar3.get("card_status") == "preserved" and (ar3.get("card") or {}).get("cardColor") == "Sand", ar3.get("card_status"))
        db.as_perm(S1, "s1@example.com")
        res = db.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
        db.as_owner()
        ar4 = one(db, "select card_status, card, handle, name_ko, card_updated_at from public.archive_entries where owner_id=$1 and subject_id=$2", [D1, S1])
        r.check("M6-9 (b) 명함 삭제 → card_status=purged · card=null(색 포함) · 이름·핸들 NULL",
                jget(res).get("deleted") is True and ar4.get("card_status") == "purged" and ar4.get("card") is None
                and ar4.get("handle") is None and ar4.get("name_ko") is None and ar4.get("card_updated_at") is None, ar4)

        # (c) 차단 → 양쪽 Archive 행 삭제
        db.as_perm(S2, "s2@example.com")
        db.rpc("tastecard_v3_set_archive_consent", {"p_allow": True, "p_policy_version": "2026-12-v3.0"})
        db.as_owner()
        ctx.exec("insert into public.follows (follower_id, followee_id) values ('%s','%s') on conflict do nothing" % (D1, S2))
        db.as_perm(D1, "d1@example.com")
        db.rpc("tastecard_v3_unfollow", {"p_target": S2})
        ar5 = one(db, "select card_status, card from public.archive_entries where owner_id=$1 and subject_id=$2", [D1, S2])
        r.check("M6-10 차단 전 Archive 스냅샷 존재(Navy)", ar5.get("card_status") == "preserved" and (ar5.get("card") or {}).get("cardColor") == "Navy", ar5.get("card_status"))
        blk = jget(db.rpc("tastecard_v3_block_user", {"p_target": S2}))
        cnt = one(db, "select count(*)::int as n from public.archive_entries where (owner_id=$1 and subject_id=$2) or (owner_id=$2 and subject_id=$1)", [D1, S2])
        r.check("M6-11 (c) 차단 → 양방향 Archive 행 삭제(남은 색·payload 없음)",
                blk.get("ok") is True and cnt.get("n") == 0, cnt)

        # ============================================================
        r.section("7. 멱등 재실행")
        db.as_owner()
        snap_before = schema_fingerprint(db)
        data_before = rows_of(db.q("""select user_id::text as u, card_color, version from public.profile_cards
                                       where user_id in ('%s','%s','%s') order by 1""" % (V1, V2, H)))
        again = ctx.exec(ctx.draft)
        r.check("M7-1 초안을 두 번째 실행해도 오류가 없다", ok(again), json.dumps(again.get("error"), ensure_ascii=False)[:400])
        snap_after = schema_fingerprint(db)
        r.check("M7-2 재실행 뒤 스키마 지문이 같다(제약·함수·컬럼 중복 없음)", snap_after == snap_before,
                [k for k in snap_before if snap_before[k] != snap_after[k]])
        data_after = rows_of(db.q("""select user_id::text as u, card_color, version from public.profile_cards
                                      where user_id in ('%s','%s','%s') order by 1""" % (V1, V2, H)))
        r.check("M7-3 재실행이 데이터(컬러·버전)를 바꾸지 않는다", data_after == data_before, (data_before, data_after))

        # ============================================================
        r.section("8. 롤백 스크립트 — 적용 전 상태 복원")
        db.as_owner()
        rb = ctx.exec(ctx.rollback)
        r.check("M8-1 롤백 스크립트가 오류 없이 실행된다", ok(rb), json.dumps(rb.get("error"), ensure_ascii=False)[:500])
        fp_rb = schema_fingerprint(db)
        diff_cols = [k for k in ("cols", "cons", "trig", "view") if fp_rb[k] != fp_before[k]]
        r.check("M8-2 롤백 뒤 컬럼·제약·트리거·뷰가 적용 전과 완전히 같다", not diff_cols,
                {k: (fp_before[k], fp_rb[k]) for k in diff_cols})
        fdiff = [s for s in fp_before["funcs"] if fp_before["funcs"].get(s) != fp_rb["funcs"].get(s)]
        r.check("M8-3 롤백 뒤 public 함수 정의·시그니처가 적용 전과 완전히 같다(신규 함수 제거 · 패치 10개 원복)",
                not fdiff and set(fp_rb["funcs"].keys()) == set(fp_before["funcs"].keys()), fdiff[:5])
        r.check("M8-4 롤백 뒤 함수 실행 권한(anon/authenticated)이 적용 전과 같다", fp_rb["fpriv"] == fp_before["fpriv"],
                [s for s in fp_before["fpriv"] if fp_before["fpriv"].get(s) != fp_rb["fpriv"].get(s)][:5])
        r.check("M8-5 롤백 뒤 테이블 권한(SELECT 만)이 적용 전과 같다", fp_rb["tpriv"] == fp_before["tpriv"],
                [k for k in fp_before["tpriv"] if fp_before["tpriv"].get(k) != fp_rb["tpriv"].get(k)])
        new_left = rows_of(db.q("""select proname from pg_proc p join pg_namespace n on n.oid=p.pronamespace
                                    where n.nspname='public' and (proname like 'tastecard_v3_%card_color%'
                                       or proname in ('tastecard_v3_set_card_color','tastecard_v3_set_my_gathering_card_color'))"""))
        r.check("M8-6 롤백 뒤 신규 컬러 함수 4개가 남아 있지 않다", len(new_left) == 0, new_left)

        # 롤백 뒤 다시 적용(라운드트립)
        reapply = ctx.exec(ctx.draft)
        r.check("M8-7 롤백 뒤 초안을 다시 적용해도 성공한다(라운드트립)", ok(reapply),
                json.dumps(reapply.get("error"), ensure_ascii=False)[:400])
        col_ok = one(db, """select count(*)::int as n from information_schema.columns
                             where table_schema='public' and table_name='cards' and column_name='card_color'""")
        r.check("M8-8 재적용 뒤 카드 컬러 컬럼·제약이 다시 생긴다", col_ok.get("n") == 1, col_ok)

        # ============================================================
        r.section("9. [R-01] Archive CHECK — preserved 의 NULL·잘못된 타입·비객체 card 직접 INSERT/UPDATE 거부")
        db.as_owner()
        ctx.exec("""
          insert into auth.users (id, email, is_anonymous) values
            ('%s','r1@example.com',false), ('%s','r2@example.com',false)
          on conflict (id) do nothing;
        """ % (RA, RB))
        ctx.exec("""
          insert into auth.users (id, email, is_anonymous)
          select u, 'sub' || row_number() over (order by u) || '@example.com', false
            from unnest(array[%s]) as u
          on conflict (id) do nothing;
        """ % ",".join("'%s'" % s for s in SUBS))
        ins_ok = ctx.exec("""
          insert into public.archive_entries
            (owner_id, subject_id, card, handle, name_ko, name_en, card_updated_at, card_status, consent_version)
          values ('%s','%s',$j${"nameKo":"유효","theme":"ivory","cardColor":"Rose"}$j$::jsonb,'rose_h','유효','Y',now(),'preserved','2026-12-v3.0')
        """ % (RA, RB))
        r.check("M9-1 [R-01] 유효한 프리셋 cardColor 로 preserved 직접 INSERT 는 허용된다", ok(ins_ok),
                json.dumps(ins_ok.get("error"), ensure_ascii=False)[:200])
        hex_low = ctx.exec("""
          update public.archive_entries set card = $j${"nameKo":"유효","cardColor":"#a1b2c3"}$j$::jsonb
           where owner_id='%s' and subject_id='%s'
        """ % (RA, RB))
        r.check("M9-2 [R-01] 유효한 6자리 HEX(소문자)도 통과한다", ok(hex_low),
                json.dumps(hex_low.get("error"), ensure_ascii=False)[:200])
        ctx.exec("""
          update public.archive_entries set card = $j${"nameKo":"유효","theme":"ivory","cardColor":"Rose"}$j$::jsonb
           where owner_id='%s' and subject_id='%s'
        """ % (RA, RB))

        bad_cards = [
            ("cardColor 키 누락", '{"nameKo":"위조","theme":"ivory"}'),
            ("cardColor JSON null", '{"nameKo":"위조","cardColor":null}'),
            ("cardColor 숫자", '{"nameKo":"위조","cardColor":123}'),
            ("cardColor 불리언", '{"nameKo":"위조","cardColor":true}'),
            ("cardColor 배열", '{"nameKo":"위조","cardColor":["Rose"]}'),
            ("cardColor 객체", '{"nameKo":"위조","cardColor":{"x":"Rose"}}'),
            ("잘못된 HEX #12345", '{"nameKo":"위조","cardColor":"#12345"}'),
            ("잘못된 HEX #GGGGGG", '{"nameKo":"위조","cardColor":"#GGGGGG"}'),
            ("잘못된 값 red", '{"nameKo":"위조","cardColor":"red"}'),
            ("빈 문자열", '{"nameKo":"위조","cardColor":""}'),
            ("card 배열", '["nameKo"]'),
            ("card 문자열", '"텍스트"'),
            ("card 숫자", '42'),
            ("card 불리언", 'true'),
            ("card JSON null", 'null'),
        ]
        def is_23514(res):
            return (res or {}).get("ok") is False and str(((res or {}).get("error") or {}).get("code")) == "23514"

        upd_fail = []
        for label, js in bad_cards:
            res = ctx.exec("""
              update public.archive_entries set card = $j$%s$j$::jsonb
               where owner_id='%s' and subject_id='%s'
            """ % (js, RA, RB))
            if not is_23514(res):
                upd_fail.append((label, (res or {}).get("ok"), ((res or {}).get("error") or {}).get("code")))
        r.check("M9-3 [R-01] preserved 상태 직접 UPDATE: 카드Color 누락·JSON null·잘못된 타입 6종·잘못된 HEX 4종·card 비객체 5종 전부 23514 로 거부",
                not upd_fail, upd_fail[:5])

        ins_fail = []
        for i, (label, js) in enumerate(bad_cards):
            res = ctx.exec("""
              insert into public.archive_entries
                (owner_id, subject_id, card, handle, name_ko, name_en, card_updated_at, card_status, consent_version)
              values ('%s','%s',$j$%s$j$::jsonb,'h','위조','W',now(),'preserved','2026-12-v3.0')
            """ % (RA, SUBS[i], js))
            if not is_23514(res):
                ins_fail.append((label, (res or {}).get("ok"), ((res or {}).get("error") or {}).get("code")))
        r.check("M9-4 [R-01] preserved 상태 직접 INSERT 도 같은 15종을 전부 23514 로 거부",
                not ins_fail, ins_fail[:5])

        still = one(db, """select card->>'cardColor' as c, handle from public.archive_entries
                           where owner_id=$1 and subject_id=$2""", [RA, RB])
        r.check("M9-5 [R-01] 거부된 UPDATE 뒤에도 원래 유효 행(cardColor Rose · handle rose_h)이 그대로다",
                (still or {}).get("c") == "Rose" and (still or {}).get("handle") == "rose_h", still)
        leaked = one(db, """select count(*)::int as n from public.archive_entries
                           where subject_id = any($1::uuid[])""", [SUBS]) or {}
        r.check("M9-6 [R-01] 거부된 INSERT 로 행이 생기지 않았다", leaked.get("n") == 0, leaked)

        # 기존 not_consented / revoked / purged 의 NULL 강제 체크 (함께 유지 확인)
        fields = {"card": "'{}'::jsonb", "handle": "'h'", "name_ko": "'n'", "name_en": "'e'", "card_updated_at": "now()"}
        for si, st in enumerate(("not_consented", "revoked", "purged")):
            to_null = ctx.exec("""
              update public.archive_entries
                 set card_status='%s', card=null, handle=null, name_ko=null, name_en=null, card_updated_at=null
               where owner_id='%s' and subject_id='%s'
            """ % (st, RA, RB))
            accepted = []
            if not ok(to_null):
                accepted.append(("전이", ((to_null or {}).get("error") or {}).get("code")))
            for field, val in fields.items():
                res = ctx.exec("""
                  update public.archive_entries set %s = %s where owner_id='%s' and subject_id='%s'
                """ % (field, val, RA, RB))
                if not is_23514(res):
                    accepted.append((field, ((res or {}).get("error") or {}).get("code")))
                ctx.exec("""
                  update public.archive_entries set %s = null where owner_id='%s' and subject_id='%s'
                """ % (field, RA, RB))
            r.check("M9-%d [R-01] %s 상태: card·handle·name_ko·name_en·card_updated_at 중 하나라도 남기면 23514 (NULL 강제 유지)"
                    % (7 + si, st), not accepted, accepted)
        # 유효 preserved 행 복구
        ctx.exec("""
          update public.archive_entries
             set card_status='preserved', card=$j${"nameKo":"유효","theme":"ivory","cardColor":"Rose"}$j$::jsonb,
                 handle='rose_h', name_ko='유효', name_en='Y', card_updated_at=now()
           where owner_id='%s' and subject_id='%s'
        """ % (RA, RB))

        # ============================================================
        r.section("10. [R-02] p_expected_version 필수화 — NULL·생략·음수·오래된 버전 (DB 불변)")
        db.as_perm(V1, "v1@example.com")
        p_before = one(db, "select card_color, version from public.profile_cards where user_id = $1", [V1])
        vcur = p_before.get("version")

        res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": "Sage", "p_expected_version": None})
        r.check("M10-1 [R-02] set_card_color p_expected_version=NULL → 22023 version_required",
                err_code(res) == "22023" and err_hint(res) == "version_required", (err_code(res), err_hint(res)))
        res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": "Sage"})
        r.check("M10-2 [R-02] set_card_color p_expected_version 생략 → 22023 version_required (함수 미존재 오류 아님)",
                err_code(res) == "22023" and err_hint(res) == "version_required", (err_code(res), err_hint(res), err_msg(res)[:100]))
        res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": "Sage", "p_expected_version": -1})
        r.check("M10-3 [R-02] set_card_color p_expected_version 음수 → 22023 invalid_input",
                err_code(res) == "22023" and err_hint(res) == "invalid_input", (err_code(res), err_hint(res)))
        res = db.rpc("tastecard_v3_set_card_color", {"p_card_color": "Sage", "p_expected_version": vcur + 1})
        conf = jget(res)
        r.check("M10-4 [R-02] set_card_color 오래된/불일치 버전 → ok:false version_conflict (serverVersion)",
                conf.get("ok") is False and conf.get("hint") == "version_conflict" and conf.get("serverVersion") == vcur, conf)
        p_after = one(db, "select card_color, version from public.profile_cards where user_id = $1", [V1])
        r.check("M10-5 [R-02] NULL·생략·음수·불일치 모두 개인 명함 색·version 불변", p_after == p_before, (p_before, p_after))

        db.as_perm(G, "guest@example.com")
        g_before = one(db, "select card_color, card_color_version from public.cards where gathering_id=$1 and owner_id=$2", [gid1, G])
        gv = g_before.get("card_color_version")
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Navy", "p_expected_version": None})
        r.check("M10-6 [R-02] set_my_gathering_card_color NULL → 22023 version_required",
                err_code(res) == "22023" and err_hint(res) == "version_required", (err_code(res), err_hint(res)))
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Navy"})
        r.check("M10-7 [R-02] set_my_gathering_card_color 생략 → 22023 version_required",
                err_code(res) == "22023" and err_hint(res) == "version_required", (err_code(res), err_hint(res)))
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Navy", "p_expected_version": -5})
        r.check("M10-8 [R-02] set_my_gathering_card_color 음수 → 22023 invalid_input",
                err_code(res) == "22023" and err_hint(res) == "invalid_input", (err_code(res), err_hint(res)))
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Navy", "p_expected_version": gv + 1})
        gconf = jget(res)
        r.check("M10-9 [R-02] set_my_gathering_card_color 불일치 버전 → version_conflict + serverVersion·serverCardColor",
                gconf.get("ok") is False and gconf.get("hint") == "version_conflict"
                and gconf.get("serverVersion") == gv and gconf.get("serverCardColor") == g_before.get("card_color"), gconf)
        g_after = one(db, "select card_color, card_color_version from public.cards where gathering_id=$1 and owner_id=$2", [gid1, G])
        r.check("M10-10 [R-02] NULL·생략·음수·불일치 모두 모임 명함 색·card_color_version 불변", g_after == g_before, (g_before, g_after))

        # 익명 게스트도 같은 규칙
        db.as_anon_user(A)
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Navy"})
        r.check("M10-11 [R-02] 익명 게스트가 버전을 생략해도 22023 version_required",
                err_code(res) == "22023" and err_hint(res) == "version_required", (err_code(res), err_hint(res)))

        # 올바른 버전이면 성공(회귀 확인)
        db.as_perm(G, "guest@example.com")
        res = db.rpc("tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid1, "p_card_color": "Sage", "p_expected_version": gv})
        o = jget(res)
        r.check("M10-12 [R-02] 올바른 p_expected_version 이면 성공 · version +1",
                o.get("ok") is True and o.get("version") == gv + 1 and o.get("cardColor") == "Sage", o)

        sigs2 = rows_of(db.q("""
          select p.proname, pg_get_function_identity_arguments(p.oid) as args,
                 pg_get_function_arguments(p.oid) as full_args
            from pg_proc p join pg_namespace n on n.oid = p.pronamespace
           where n.nspname='public' and p.proname in ('tastecard_v3_set_card_color', 'tastecard_v3_set_my_gathering_card_color')
           order by 1
        """))
        sm = {x["proname"]: x for x in sigs2}
        r.check("M10-13 [R-02] 함수 시그니처(정체성 인자) 불변 · 기본값 NULL 유지로 PostgREST 명명 인자 호환",
                sm.get("tastecard_v3_set_card_color", {}).get("args") == "p_card_color text, p_expected_version integer"
                and sm.get("tastecard_v3_set_card_color", {}).get("full_args") == "p_card_color text, p_expected_version integer DEFAULT NULL::integer"
                and sm.get("tastecard_v3_set_my_gathering_card_color", {}).get("args") == "p_gathering uuid, p_card_color text, p_expected_version integer"
                and sm.get("tastecard_v3_set_my_gathering_card_color", {}).get("full_args") == "p_gathering uuid, p_card_color text, p_expected_version integer DEFAULT NULL::integer",
                sigs2)

        browser.close()

    passed = sum(1 for x in r.passed)
    failed = len(r.failed)
    print("\n" + "=" * 64)
    print("Stage 4B.3 마이그레이션 초안 검증(PGlite): 통과 %d · 실패 %d" % (passed, failed))
    print("=" * 64)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
