#!/usr/bin/env python3
"""TasteCard v3.0 Stage 4B.3 — 실제 PostgreSQL 다중 세션 동시성 검증 (브랜치 초안 적용 상태).

`v2.4 + v3/schema_v3.sql + migrations/v3.0/stage4b3_theme_color_draft.sql` 을 적용한
**로컬 PostgreSQL(pgserver)** 에서만 실행합니다(실제 Supabase DB 아님).

  1. Archive 보존 동의 철회(set_archive_consent(false)) ↔ 스냅샷 생성(unfollow) 경쟁
     → 동의 철회 뒤에는 preserced(cardColor 포함) 스냅샷이 절대 남지 않는다(Stage 3.1 잠금 유지 확인)
  2. 명함 삭제(delete_my_profile) ↔ 스냅샷 생성 경쟁
     → 삭제 뒤에는 어느 경우에도 card payload·cardColor 가 남지 않는다(purged/not_consented)
  3. 개인 명함 컬러 낙관적 동시성 — 두 세션이 같은 expected_version 으로 set_card_color
     → 정확히 하나만 성공(version +1), 다른 쪽은 version_conflict
  4. 참석자별 모임 명함 컬러 낙관적 동시성 + 참석자 간 독립
     → 같은 사용자의 동시 편집은 하나만 성공, 호스트/게스트가 각자 카드를 동시에 바꾸면 둘 다 성공
       하며 서로 영향을 주지 않는다.

실행:
    TASTECARD_PG_DSN="host=... user=... dbname=postgres" python3 tests/concurrency/run_v3_stage4b3_concurrency_tests.py
    (환경변수가 없으면 번들 PostgreSQL(pgserver)을 임시 데이터 디렉터리로 띄웁니다.)
"""
import json
import os
import sys
import tempfile
import threading
import time
import traceback

import psycopg2
from psycopg2.extras import Json

APP = os.path.join(os.path.dirname(__file__), "..", "..")

U1 = "e1000000-0000-4000-8000-000000000001"   # Archive 보관자(reader)
U2 = "e1000000-0000-4000-8000-000000000002"   # 명함 주인(동의/철회·삭제)
U3 = "e1000000-0000-4000-8000-000000000003"   # 호스트/개인 컬러 편집자
U4 = "e1000000-0000-4000-8000-000000000004"   # 게스트/개인 컬러 편집자

EMAILS = {U1: "c1@example.com", U2: "c2@example.com", U3: "c3@example.com", U4: "c4@example.com"}
HANDLES = {U1: "conc_c1", U2: "conc_c2", U3: "conc_c3", U4: "conc_c4"}

BASE_CARD = {
    "nameKo": "가상참석자", "nameEn": "Demo", "likes": ["프렌치"], "avoids": ["고수"],
    "notes": ["조용한 자리"], "into": ["골프"], "regions": ["강남"], "drinkPrefs": ["와인"],
    "noAlcohol": False, "role": "기획", "theme": "ivory",
}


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

    def section(self, t):
        print(f"\n== {t}")


def start_server():
    dsn = os.environ.get("TASTECARD_PG_DSN")
    if dsn:
        return dsn, None
    try:
        import pgserver
    except ImportError:
        print("pgserver 가 없습니다. `pip install pgserver psycopg2-binary` 또는 TASTECARD_PG_DSN 을 설정하세요.")
        sys.exit(2)
    data = os.environ.get("TASTECARD_PG_DATA") or tempfile.mkdtemp(prefix="tastecard-v3-4b3-pg-")
    srv = pgserver.get_server(data)
    return srv.get_uri(), srv


def connect(dsn, dbname=None, autocommit=False):
    kw = {"dbname": dbname} if dbname else {}
    c = psycopg2.connect(dsn, **kw)
    c.autocommit = autocommit
    return c


def make_db(dsn):
    base = "tastecard_v3_4b3_%d" % os.getpid()
    admin = connect(dsn, "postgres", True)
    cur = admin.cursor()
    cur.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname=%s", (base,))
    cur.execute('drop database if exists "%s"' % base)
    cur.execute('create database "%s"' % base)
    admin.close()

    c = connect(dsn, base, True)
    cur = c.cursor()
    cur.execute("""
      create schema if not exists auth;
      create table if not exists auth.users (
        id uuid primary key, email text,
        is_anonymous boolean not null default true,
        created_at timestamptz not null default now()
      );
      create or replace function auth.uid() returns uuid language sql stable as $$
        select (nullif(current_setting('request.jwt.claims', true), '')::jsonb->>'sub')::uuid
      $$;
      create or replace function auth.role() returns text language sql stable as $$
        select coalesce(nullif(current_setting('request.jwt.claims', true), '')::jsonb->>'role', 'anon')
      $$;
      do $$ begin
        if not exists (select 1 from pg_roles where rolname='anon') then create role anon nologin noinherit; end if;
        if not exists (select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin noinherit; end if;
        if not exists (select 1 from pg_roles where rolname='service_role') then create role service_role nologin noinherit bypassrls; end if;
      end $$;
      grant usage on schema public to anon, authenticated;
      grant usage on schema auth to anon, authenticated;
    """)
    for path in ("supabase_schema.sql", "v3/schema_v3.sql", "migrations/v3.0/stage4b3_theme_color_draft.sql"):
        with open(os.path.join(APP, path), encoding="utf-8") as f:
            cur.execute(f.read())
    c.close()
    return base


class Session:
    def __init__(self, dsn, dbname):
        self.c = connect(dsn, dbname)
        self.c.autocommit = False
        self.cur = self.c.cursor()
        self.cur.execute("set statement_timeout = '15s'")
        self.cur.execute("set lock_timeout = '8s'")

    def begin(self, uid):
        self.cur.execute("select set_config('request.jwt.claims', %s, true)",
                         (json.dumps({"sub": uid, "role": "authenticated"}),))
        self.cur.execute("set local role authenticated")

    def rpc(self, name, args=None):
        args = args or {}
        keys = list(args.keys())
        params = ", ".join("%s => %%s" % k for k in keys)
        self.cur.execute("select public.%s(%s) as result" % (name, params),
                         [Json(args[k]) if isinstance(args[k], (dict, list)) else args[k] for k in keys])
        row = self.cur.fetchone()
        return row[0] if row else None

    def commit(self):
        self.c.commit()

    def rollback(self):
        self.c.rollback()

    def close(self):
        try:
            self.c.close()
        except Exception:
            pass


def fetch1(dsn, dbname, sql, params=None):
    c = connect(dsn, dbname, True)
    cur = c.cursor()
    cur.execute(sql, params or [])
    row = cur.fetchone()
    c.close()
    return row


def admin_exec(dsn, dbname, sql, params=None):
    c = connect(dsn, dbname, True)
    cur = c.cursor()
    cur.execute(sql, params or [])
    c.close()


def run_threads(fns):
    barrier = threading.Barrier(len(fns))
    results = [None] * len(fns)
    errors = [None] * len(fns)

    def wrap(i, fn):
        try:
            barrier.wait(timeout=5)
            results[i] = fn()
        except Exception as e:
            errors[i] = e

    ts = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=25)
    return results, errors


def ensure_user(dsn, dbname, uid, color=None):
    admin_exec(dsn, dbname, "insert into auth.users (id, email, is_anonymous) values (%s,%s,false) "
                            "on conflict (id) do update set is_anonymous=false", (uid, EMAILS[uid]))
    s = Session(dsn, dbname)
    s.begin(uid)
    card = dict(BASE_CARD, nameKo=HANDLES[uid], cardColor=color or "Ivory")
    # 프로필이 없으면 생성, 있으면 현재 version 으로 컬러만 갱신
    cur = s.rpc("tastecard_v3_get_my_profile")
    if not cur.get("exists"):
        out = s.rpc("tastecard_v3_save_profile_card", {"p_card": card, "p_expected_version": 0,
                                                       "p_adult_confirmed": True, "p_handle": HANDLES[uid]})
    else:
        out = s.rpc("tastecard_v3_set_card_color", {"p_card_color": color or "Ivory"})
    s.commit()
    s.close()
    return out


def profile_state(dsn, dbname, uid):
    row = fetch1(dsn, dbname, "select card_color, version from public.profile_cards where user_id=%s", (uid,))
    return {"color": row[0], "version": row[1]} if row else None


def consent_version(dsn, dbname, uid):
    s = Session(dsn, dbname); s.begin(uid)
    st = s.rpc("tastecard_v3_archive_consent_state")
    s.commit(); s.close()
    return (st or {}).get("policyVersion") or "2026-12-v3.0"


def set_consent(dsn, dbname, uid, allow):
    v = consent_version(dsn, dbname, uid) if allow else None
    s = Session(dsn, dbname); s.begin(uid)
    out = s.rpc("tastecard_v3_set_archive_consent", {"p_allow": bool(allow), "p_policy_version": v})
    s.commit(); s.close()
    return out


def archive_state(dsn, dbname, owner, subject):
    row = fetch1(dsn, dbname, """
        select card_status, (card is not null) as has_card, card->>'cardColor' as color
          from public.archive_entries where owner_id=%s and subject_id=%s
    """, (owner, subject))
    if not row:
        return None
    return {"card_status": row[0], "has_card": row[1], "color": row[2]}


def reset_pair(dsn, dbname, a, b):
    admin_exec(dsn, dbname, """
        delete from public.archive_entries where (owner_id=%s and subject_id=%s) or (owner_id=%s and subject_id=%s);
        delete from public.follows where (follower_id=%s and followee_id=%s) or (follower_id=%s and followee_id=%s);
        delete from public.blocks where (blocker_id=%s and blocked_id=%s) or (blocker_id=%s and blocked_id=%s);
    """, (a, b, b, a, a, b, b, a, a, b, b, a))


def main():
    r = Runner()
    dsn, srv = start_server()
    dbname = make_db(dsn)
    try:
        # 준비: 프로필 4장 (U2 Rose, U3 Burgundy, U4 Sage)
        ensure_user(dsn, dbname, U1, "Ivory")
        ensure_user(dsn, dbname, U2, "Rose")
        ensure_user(dsn, dbname, U3, "Burgundy")
        ensure_user(dsn, dbname, U4, "Sage")

        # ============================================================
        r.section("1. Archive 동의 철회 ↔ 스냅샷 생성 경쟁 (P0-02)")
        violations, errs = [], []
        rounds = 12
        for i in range(rounds):
            reset_pair(dsn, dbname, U1, U2)
            set_consent(dsn, dbname, U2, True)
            admin_exec(dsn, dbname, "insert into public.follows (follower_id, followee_id) values (%s,%s) "
                                    "on conflict do nothing", (U1, U2))

            def do_unfollow():
                s = Session(dsn, dbname); s.begin(U1)
                try:
                    out = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
                    s.commit()
                    return out
                except Exception:
                    s.rollback(); raise
                finally:
                    s.close()

            def do_revoke():
                s = Session(dsn, dbname); s.begin(U2)
                try:
                    out = s.rpc("tastecard_v3_set_archive_consent", {"p_allow": False})
                    s.commit()
                    return out
                except Exception:
                    s.rollback(); raise
                finally:
                    s.close()

            res, errors = run_threads([do_unfollow, do_revoke])
            if any(errors):
                errs.append([str(e)[:200] for e in errors if e])
            st = archive_state(dsn, dbname, U1, U2)
            # 동의 철회가 끝난 뒤에는 preserved 스냅샷(색 포함)이 절대 남으면 안 된다.
            if st is not None and (st["card_status"] == "preserved" or st["has_card"] or st["color"] is not None):
                violations.append((i, st))
            if st is None and res and res[0] and res[0].get("archived") == "preserved":
                # unfollow 는 'preserved' 를 돌려줬는데 행이 사라진 것은 아니다 — 실제로는 남아 있어야 한다.
                violations.append((i, "row missing after preserved unfollow"))

        r.check("R1-1 %d회 동시 실행에서 오류 없이 끝난다" % rounds, not errs, errs[:2])
        r.check("R1-2 동의 철회 ↔ 스냅샷 생성 경쟁 후 preserved(색 포함) 스냅샷 누출 0", not violations, violations[:3])
        # outcome 분포 확인(적어도 한 번은 각 경로가 실제로 일어났는지 — 경쟁이 실제로 겹쳤는지)
        st = archive_state(dsn, dbname, U1, U2)
        r.check("R1-3 마지막 회차 Archive 행은 card 없음(cardColor 없음)", st is None or (not st["has_card"] and st["color"] is None), st)

        # ============================================================
        r.section("2. 명함 삭제(delete_my_profile) ↔ 스냅샷 생성 경쟁 (P0-02)")
        viol2, errs2 = [], []
        rounds2 = 6
        for i in range(rounds2):
            reset_pair(dsn, dbname, U1, U2)
            ensure_user(dsn, dbname, U2, "Rose")
            set_consent(dsn, dbname, U2, True)
            admin_exec(dsn, dbname, "insert into public.follows (follower_id, followee_id) values (%s,%s) "
                                    "on conflict do nothing", (U1, U2))

            def do_unfollow2():
                s = Session(dsn, dbname); s.begin(U1)
                try:
                    out = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
                    s.commit(); return out
                except Exception:
                    s.rollback(); raise
                finally:
                    s.close()

            def do_delete():
                s = Session(dsn, dbname); s.begin(U2)
                try:
                    out = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                    s.commit(); return out
                except Exception:
                    s.rollback(); raise
                finally:
                    s.close()

            res, errors = run_threads([do_unfollow2, do_delete])
            if any(errors):
                errs2.append([str(e)[:200] for e in errors if e])
            st = archive_state(dsn, dbname, U1, U2)
            if st is not None and (st["has_card"] or st["color"] is not None or st["card_status"] == "preserved"):
                viol2.append((i, st))
        # 지운 뒤 다음 회차를 위해 프로필 복구
        ensure_user(dsn, dbname, U2, "Rose")
        r.check("R2-1 %d회 동시 실행에서 오류 없이 끝난다" % rounds2, not errs2, errs2[:2])
        r.check("R2-2 명함 삭제 ↔ 스냅샷 생성 경쟁 후 card·cardColor 잔존 0", not viol2, viol2[:3])

        # ============================================================
        r.section("3. 개인 명함 컬러 낙관적 동시성 (P1-3)")
        ok_wins, conflicts, bad = 0, 0, []
        v_start = profile_state(dsn, dbname, U3)["version"]
        for i in range(5):
            cur = profile_state(dsn, dbname, U3)
            v = cur["version"]

            def set_color(color):
                def fn():
                    s = Session(dsn, dbname); s.begin(U3)
                    try:
                        out = s.rpc("tastecard_v3_set_card_color", {"p_card_color": color, "p_expected_version": v})
                        s.commit(); return out
                    except Exception:
                        s.rollback(); raise
                    finally:
                        s.close()
                return fn

            res, errors = run_threads([set_color("Navy"), set_color("Sage")])
            if any(errors):
                bad.append((i, [str(e)[:120] for e in errors if e])); continue
            oks = [x for x in res if x and x.get("ok") is True]
            cfs = [x for x in res if x and x.get("ok") is False and x.get("hint") == "version_conflict"]
            after = profile_state(dsn, dbname, U3)
            if len(oks) == 1 and len(cfs) == 1 and after["version"] == v + 1 and after["color"] == oks[0].get("cardColor"):
                ok_wins += 1
            else:
                bad.append((i, res, after))
        r.check("R3-1 5회 동시 편집 모두 정확히 하나만 성공·하나는 version_conflict", ok_wins == 5 and not bad, bad[:2])
        r.check("R3-2 5회 성공이 정확히 5만큼만 version 을 증가시켰다",
                profile_state(dsn, dbname, U3)["version"] == v_start + 5, (v_start, profile_state(dsn, dbname, U3)))

        # ============================================================
        r.section("4. 참석자별 모임 명함 컬러 — 동시 편집·독립 (P0-01 · P1-3)")
        s = Session(dsn, dbname); s.begin(U3)
        cr = s.rpc("tastecard_create_gathering", {"p_title": "동시성 모임", "p_adult_confirmed": True})
        s.commit(); s.close()
        gid, slug, tok = cr["id"], cr["slug"], cr["invite_token"]

        # U4 참여
        s = Session(dsn, dbname); s.begin(U4)
        at = s.rpc("tastecard_begin_join_attempt", {"p_slug": slug}); s.commit(); s.close()
        s = Session(dsn, dbname); s.begin(U4)
        joined = s.rpc("tastecard_join_gathering", {"p_slug": slug, "p_invite_token": tok, "p_consent": True,
                                                    "p_attempt_id": at["attempt_id"], "p_adult_confirmed": True})
        s.commit(); s.close()

        def save_g(uid, name):
            s = Session(dsn, dbname); s.begin(uid)
            out = s.rpc("tastecard_save_card", {"p_gathering": gid,
                                                "p_payload": {"name_ko": name, "name_en": name, "likes": ["가상"]},
                                                "p_consent": True})
            s.commit(); s.close()
            return out

        u3_color = profile_state(dsn, dbname, U3)["color"]
        rc3 = save_g(U3, "동시호스트")
        rc4 = save_g(U4, "동시게스트")
        r.check("R4-1 카드 저장 시 각자 개인 컬러 상속(U3 %s · U4 Sage)" % u3_color,
                rc3.get("card_color") == u3_color and rc4.get("card_color") == "Sage", (rc3.get("card_color"), rc4.get("card_color")))

        s = Session(dsn, dbname); s.begin(U3)
        mine = s.rpc("tastecard_v3_get_my_gathering_card", {"p_gathering": gid})
        s.commit(); s.close()
        v0 = mine.get("version")
        r.check("R4-2 get_my_gathering_card: cardColor·version 반환", mine.get("cardColor") == u3_color and v0 == 1, mine)

        def set_g(color, expected):
            def fn():
                s = Session(dsn, dbname); s.begin(U3)
                try:
                    out = s.rpc("tastecard_v3_set_my_gathering_card_color",
                                {"p_gathering": gid, "p_card_color": color, "p_expected_version": expected})
                    s.commit(); return out
                except Exception:
                    s.rollback(); raise
                finally:
                    s.close()
            return fn

        res, errors = run_threads([set_g("Navy", v0), set_g("Forest Green", v0)])
        oks = [x for x in res if x and x.get("ok") is True]
        cfs = [x for x in res if x and x.get("ok") is False and x.get("hint") == "version_conflict"]
        g_state = fetch1(dsn, dbname, "select card_color, card_color_version from public.cards where gathering_id=%s and owner_id=%s", (gid, U3))
        r.check("R4-3 같은 사용자의 모임 컬러 동시 편집: 하나만 성공 · 다른 하나 version_conflict",
                not any(errors) and len(oks) == 1 and len(cfs) == 1, (res, [str(e)[:120] for e in errors if e]))
        r.check("R4-4 최종 모임 카드 색·버전이 성공한 쪽과 일치(version +1)",
                g_state[1] == v0 + 1 and g_state[0] == oks[0].get("cardColor") if oks else False, (g_state, oks))

        # 호스트(U3)와 게스트(U4)가 각자 자기 카드를 동시에 바꾼다 — 둘 다 성공, 서로 독립
        v3now = g_state[1]
        s = Session(dsn, dbname); s.begin(U4)
        mine4 = s.rpc("tastecard_v3_get_my_gathering_card", {"p_gathering": gid})
        s.commit(); s.close()
        v4now = mine4.get("version")

        def set_own(uid, color, expected):
            def fn():
                s = Session(dsn, dbname); s.begin(uid)
                try:
                    out = s.rpc("tastecard_v3_set_my_gathering_card_color",
                                {"p_gathering": gid, "p_card_color": color, "p_expected_version": expected})
                    s.commit(); return out
                except Exception:
                    s.rollback(); raise
                finally:
                    s.close()
            return fn

        res, errors = run_threads([set_own(U3, "Lavender", v3now), set_own(U4, "#1b2430", v4now)])
        rows = fetch1(dsn, dbname, "select json_object_agg(owner_id::text, card_color) from public.cards where gathering_id=%s", (gid,))[0]
        r.check("R4-5 호스트·게스트가 각자 자기 모임 명함 색을 동시에 바꾸면 둘 다 성공",
                not any(errors) and all(x and x.get("ok") is True for x in res) and rows[U3] == "Lavender" and rows[U4] == "#1B2430",
                (res, rows))
        s = Session(dsn, dbname); s.begin(U3)
        try:
            s.cur.execute("update public.cards set card_color='Obsidian' where gathering_id=%s and owner_id=%s", (gid, U4))
            denied = False
        except Exception as e:
            s.rollback()
            denied = "permission denied" in str(e).lower()
        finally:
            s.close()
        r.check("R4-6 호스트(U3)도 게스트(U4)의 cards 행을 직접 UPDATE 할 수 없다(권한 거부)",
                denied, "expected permission denied")
        rows2 = fetch1(dsn, dbname, "select json_object_agg(owner_id::text, card_color) from public.cards where gathering_id=%s", (gid,))[0]
        r.check("R4-7 직접 UPDATE 시도 뒤에도 게스트 카드 색 #1B2430 유지", rows2[U4] == "#1B2430", rows2)

    finally:
        try:
            admin = connect(dsn, "postgres", True)
            cur = admin.cursor()
            cur.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname=%s", (dbname,))
            cur.execute('drop database if exists "%s"' % dbname)
            admin.close()
        except Exception:
            traceback.print_exc()
        if srv is not None:
            try:
                srv.cleanup()
            except Exception:
                pass

    print("\n" + "=" * 60)
    print(f"Stage 4B.3 동시성(초안 적용): 통과 {len(r.passed)} · 실패 {len(r.failed)}")
    print("=" * 60)
    for name, detail in r.failed:
        print(" -", name, str(detail)[:300])
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
