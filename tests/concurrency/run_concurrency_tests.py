#!/usr/bin/env python3
"""TasteCard — 실제 PostgreSQL 다중 세션 경쟁 테스트 (v2.3).

PGlite 는 단일 연결이라 재현할 수 없는 행 잠금 경쟁을, 실제 PostgreSQL
서버(psycopg2 다중 연결)로 검증합니다.

  · 카드 저장 ↔ 동의 철회 : 철회가 저장에 덮이지 않는다
  · 동의 철회 ↔ 카드 저장 : 철회 뒤 저장은 consent_required
  · 강제 퇴장 ↔ 입장        : 잠금 뒤 재검증으로 유령 멤버가 되지 않는다
  · 정원 경쟁               : 마지막 자리에 동시에 들어와도 한 명만
  · 토큰 재발급 ↔ 입장      : 잠금 뒤 토큰을 다시 검증한다
  · 저장/철회 반복          : 교착 상태 없음

실행:
    TASTECARD_PG_DSN="host=... user=... dbname=postgres" python3 tests/concurrency/run_concurrency_tests.py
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

U1 = "11111111-1111-4111-8111-111111111111"
U2 = "22222222-2222-4222-8222-222222222222"
U3 = "33333333-3333-4333-8333-333333333333"
U4 = "44444444-4444-4444-8444-444444444444"
U5 = "55555555-5555-4555-8555-555555555555"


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


def plain_err(e):
    hint = ""
    msg = str(e)
    try:
        hint = e.diag.message_hint or ""
    except Exception:
        pass
    return {"message": msg.strip().splitlines()[0] if msg else "", "hint": hint}


def start_server():
    dsn = os.environ.get("TASTECARD_PG_DSN")
    if dsn:
        return dsn, None
    try:
        import pgserver
    except ImportError:
        print("pgserver 가 없습니다. `pip install pgserver psycopg2-binary` 또는 TASTECARD_PG_DSN 을 설정하세요.")
        sys.exit(2)
    data = os.environ.get("TASTECARD_PG_DATA") or tempfile.mkdtemp(prefix="tastecard-pg-")
    srv = pgserver.get_server(data)
    return srv.get_uri(), srv


def connect(dsn, dbname=None, autocommit=False):
    kw = {"dbname": dbname} if dbname else {}
    c = psycopg2.connect(dsn, **kw)
    c.autocommit = autocommit
    return c


def make_db(dsn):
    base = "tastecard_conc_%d" % os.getpid()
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
      do $$ begin
        if not exists (select 1 from pg_roles where rolname='anon') then create role anon nologin noinherit; end if;
        if not exists (select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin noinherit; end if;
        if not exists (select 1 from pg_roles where rolname='service_role') then create role service_role nologin noinherit bypassrls; end if;
      end $$;
      grant usage on schema public to anon, authenticated;
      grant usage on schema auth to anon, authenticated;
    """)
    with open(os.path.join(os.path.dirname(__file__), "..", "..", "supabase_schema.sql"), encoding="utf-8") as f:
        schema = f.read()
    cur.execute(schema)
    c.close()
    return base


class Session:
    """독립 연결 = 독립 세션. 각 트랜잭션마다 JWT claims 와 역할을 설정합니다."""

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

    def begin_service(self):
        """pg_cron·운영 작업처럼 service_role 로 실행합니다."""
        self.cur.execute("select set_config('request.jwt.claims', '', true)")
        self.cur.execute("set local role service_role")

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


def setup(dsn, dbname):
    admin = connect(dsn, dbname, True)
    cur = admin.cursor()
    U = {1: U1, 2: U2, 3: U3, 4: U4, 5: U5}
    for uid in U.values():
        cur.execute("insert into auth.users (id, is_anonymous, created_at) values (%s, true, now()) on conflict (id) do nothing", (uid,))
    admin.close()

    s = Session(dsn, dbname)
    s.begin(U1)
    g = s.rpc("tastecard_create_gathering", {"p_title": "동시성 모임", "p_max_members": 10, "p_adult_confirmed": True})
    s.commit()
    s.close()
    return g


def begin_attempt(dsn, dbname, uid, slug):
    s = Session(dsn, dbname)
    s.begin(uid)
    a = s.rpc("tastecard_begin_join_attempt", {"p_slug": slug})
    s.commit()
    s.close()
    return a["attempt_id"]


def add_member(dsn, dbname, uid, slug, token, consent=True, contact=False, allergy=False):
    aid = begin_attempt(dsn, dbname, uid, slug)
    s = Session(dsn, dbname)
    s.begin(uid)
    r = s.rpc("tastecard_join_gathering", {
        "p_slug": slug, "p_invite_token": token, "p_consent": consent,
        "p_contact_consent": contact, "p_allergy_consent": allergy, "p_attempt_id": aid,
        "p_allergy_collect": bool(allergy), "p_adult_confirmed": True
    })
    s.commit()
    s.close()
    return r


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
        t.join(timeout=20)
    return results, errors


def fetch1(dsn, dbname, sql, params=None):
    c = connect(dsn, dbname, True)
    cur = c.cursor()
    cur.execute(sql, params or [])
    row = cur.fetchone()
    c.close()
    return row


def main():
    r = Runner()
    dsn, srv = start_server()
    dbname = make_db(dsn)
    try:
        g = setup(dsn, dbname)
        global GID
        GID = g["id"]
        slug, token = g["slug"], g["invite_token"]
        add_member(dsn, dbname, U2, slug, token, True, True, True)
        c = connect(dsn, dbname, True)
        cur = c.cursor()
        cur.execute("""
          select consent_shared, consent_contact, consent_allergy
            from public.gathering_members where gathering_id=%s and user_id=%s
        """, (GID, U2))
        print("setup member consent:", cur.fetchone())
        c.close()

        # ──────────────────────────────────────────────
        r.section("카드 저장 ↔ 동의 철회")
        locked = threading.Event()
        timeline = {}

        def save_fn():
            s = Session(dsn, dbname)
            s.begin(U2)
            s.rpc("tastecard_save_card", {"p_gathering": GID, "p_payload": {"name_ko": "저장"}, "p_consent": True})
            locked.set()
            time.sleep(0.5)
            s.commit()
            s.close()
            return "saved"

        def revoke_fn():
            locked.wait(10)
            s = Session(dsn, dbname)
            s.begin(U2)
            t0 = time.time()
            s.rpc("tastecard_set_consent", {"p_gathering": GID, "p_card": False})
            timeline["wait"] = time.time() - t0
            s.commit()
            s.close()
            return "revoked"

        res, errs = run_threads([save_fn, revoke_fn])
        r.check("저장과 철회가 모두 오류 없이 끝난다", not any(errs), [str(e) for e in errs if e])
        r.check("철회가 저장을 기다렸다(행 잠금 직렬화)", timeline.get("wait", 0) >= 0.15, timeline)
        row = fetch1(dsn, dbname, "select consent_shared from public.gathering_members where gathering_id=%s and user_id=%s", [GID, U2])
        r.check("나중에 실행된 철회가 최종 상태로 남는다(저장이 되살리지 않음)", row and row[0] is False, row)
        row = fetch1(dsn, dbname, "select count(*) from public.cards where gathering_id=%s and owner_id=%s", [GID, U2])
        r.check("카드 데이터는 남아 있다", row[0] == 1, row)

        # ──────────────────────────────────────────────
        r.section("동의 철회 ↔ 카드 저장")
        s = Session(dsn, dbname)
        s.begin(U2)
        s.rpc("tastecard_set_consent", {"p_gathering": GID, "p_card": True})
        s.commit()
        s.close()
        locked2 = threading.Event()
        saved = {}

        def revoke_first():
            s2 = Session(dsn, dbname)
            s2.begin(U2)
            s2.rpc("tastecard_set_consent", {"p_gathering": GID, "p_card": False})
            locked2.set()
            time.sleep(0.5)
            s2.commit()
            s2.close()
            return "revoked"

        def save_after():
            locked2.wait(10)
            s2 = Session(dsn, dbname)
            s2.begin(U2)
            try:
                s2.rpc("tastecard_save_card", {"p_gathering": GID, "p_payload": {"name_ko": "덮어쓰기"}, "p_consent": False})
                saved["result"] = "ok"
                s2.commit()
            except Exception as e:
                saved["error"] = plain_err(e)
                s2.rollback()
            s2.close()
            return "save"

        run_threads([revoke_first, save_after])
        r.check("철회 뒤 동의 없는 저장은 consent_required 로 거부된다",
                saved.get("error", {}).get("hint") == "consent_required", saved)
        row = fetch1(dsn, dbname, "select consent_shared from public.gathering_members where gathering_id=%s and user_id=%s", [GID, U2])
        r.check("철회 상태가 유지된다", row and row[0] is False, row)

        # ──────────────────────────────────────────────
        r.section("강제 퇴장 ↔ 입장")
        add_member(dsn, dbname, U3, slug, token, True)
        sid = Session(dsn, dbname)
        sid.begin(U3)
        sid.rpc("tastecard_save_card", {"p_gathering": GID, "p_payload": {"name_ko": "퇴장될 사람"}, "p_consent": True})
        sid.commit()
        sid.close()
        aid3 = begin_attempt(dsn, dbname, U3, slug)
        kick_locked = threading.Event()
        kick_commit = threading.Event()
        join_out = {}

        def kick_fn():
            s3 = Session(dsn, dbname)
            s3.begin(U1)
            s3.rpc("tastecard_kick_member", {"p_gathering": GID, "p_target_user": U3})
            kick_locked.set()
            time.sleep(0.35)
            s3.commit()
            s3.close()
            kick_commit.set()
            return "kicked"

        def join_fn():
            kick_locked.wait(10)
            s3 = Session(dsn, dbname)
            s3.begin(U3)
            try:
                s3.rpc("tastecard_join_gathering", {
                    "p_slug": slug, "p_invite_token": token, "p_consent": True,
                    "p_contact_consent": True, "p_allergy_consent": True,
                    "p_allergy_collect": True, "p_adult_confirmed": True,
                    "p_attempt_id": aid3
                })
                join_out["result"] = "ok"
                s3.commit()
            except Exception as e:
                join_out["error"] = plain_err(e)
                s3.rollback()
            s3.close()
            return "joined"

        run_threads([kick_fn, join_fn])
        r.check("강제 퇴장 중 대기하던 입장은 재입장 차단(member_banned)으로 끝난다",
                join_out.get("error", {}).get("hint") == "member_banned", join_out)
        row = fetch1(dsn, dbname, "select count(*) from public.gathering_members where gathering_id=%s and user_id=%s", [GID, U3])
        r.check("유령 멤버가 남지 않는다", row[0] == 0, row)
        row = fetch1(dsn, dbname, "select count(*) from public.cards where gathering_id=%s and owner_id=%s", [GID, U3])
        r.check("퇴장자의 카드도 남지 않는다", row[0] == 0, row)
        row = fetch1(dsn, dbname, "select count(*) from public.gathering_bans where gathering_id=%s and user_id=%s", [GID, U3])
        r.check("차단 기록이 남는다", row[0] == 1, row)

        # ──────────────────────────────────────────────
        r.section("정원 경쟁 — 마지막 한 자리")
        sg = Session(dsn, dbname)
        sg.begin(U1)
        small = sg.rpc("tastecard_create_gathering", {"p_title": "정원 2명 경쟁", "p_max_members": 2, "p_adult_confirmed": True})
        sg.commit()
        sg.close()
        small_id, small_slug, small_tok = small["id"], small["slug"], small["invite_token"]
        a4 = begin_attempt(dsn, dbname, U4, small_slug)
        a5 = begin_attempt(dsn, dbname, U5, small_slug)
        cap = {}

        def join_small(uid, aid, key):
            s4 = Session(dsn, dbname)
            s4.begin(uid)
            try:
                s4.rpc("tastecard_join_gathering", {
                    "p_slug": small_slug, "p_invite_token": small_tok, "p_consent": True,
                    "p_contact_consent": False, "p_allergy_consent": False, "p_adult_confirmed": True, "p_attempt_id": aid
                })
                cap[key] = "ok"
                s4.commit()
            except Exception as e:
                cap[key] = plain_err(e).get("hint", "error")
                s4.rollback()
            s4.close()

        run_threads([lambda: join_small(U4, a4, "u4"), lambda: join_small(U5, a5, "u5")])
        r.check("동시에 마지막 자리를 노려도 한 명만 성공", sorted(cap.values()) == ["gathering_full", "ok"], cap)
        row = fetch1(dsn, dbname, "select count(*) from public.gathering_members where gathering_id=%s", [small_id])
        r.check("정원을 넘지 않는다", row[0] == 2, row)

        # ──────────────────────────────────────────────
        r.section("토큰 재발급 ↔ 입장")
        a5b = begin_attempt(dsn, dbname, U5, slug)
        rot_locked = threading.Event()
        rot_done = threading.Event()
        old_join = {}

        def rotate_fn():
            s5 = Session(dsn, dbname)
            s5.begin(U1)
            s5.rpc("tastecard_rotate_invite_token", {"p_gathering": GID})
            rot_locked.set()
            time.sleep(0.35)
            s5.commit()
            s5.close()
            rot_done.set()
            return "rotated"

        def join_old_fn():
            rot_locked.wait(10)
            s5 = Session(dsn, dbname)
            s5.begin(U5)
            try:
                s5.rpc("tastecard_join_gathering", {
                    "p_slug": slug, "p_invite_token": token, "p_consent": True,
                    "p_contact_consent": False, "p_allergy_consent": False, "p_adult_confirmed": True, "p_attempt_id": a5b
                })
                old_join["result"] = "ok"
                s5.commit()
            except Exception as e:
                old_join["error"] = plain_err(e)
                s5.rollback()
            s5.close()
            return "join"

        run_threads([rotate_fn, join_old_fn])
        r.check("재발급과 동시에 들어온 이전 토큰 입장은 invalid_token", old_join.get("error", {}).get("hint") == "invalid_token", old_join)
        row = fetch1(dsn, dbname, "select count(*) from public.gathering_members where gathering_id=%s and user_id=%s", [GID, U5])
        r.check("이전 토큰으로 멤버가 되지 않는다", row[0] == 0, row)

        # ──────────────────────────────────────────────
        r.section("저장·철회 반복 — 교착 상태 없음")
        c = connect(dsn, dbname, True)
        c.cursor().execute("delete from public.tastecard_events where action in ('save_card','set_consent')")
        c.close()
        errors = []
        lock = threading.Lock()

        def loop_save():
            s6 = Session(dsn, dbname)
            for i in range(8):
                s6.begin(U2)
                try:
                    s6.rpc("tastecard_save_card", {"p_gathering": GID, "p_payload": {"name_ko": "반복"}, "p_consent": True})
                    s6.commit()
                except Exception as e:
                    errors.append(plain_err(e))
                    s6.rollback()
            s6.close()

        def loop_revoke():
            s6 = Session(dsn, dbname)
            for i in range(10):
                s6.begin(U2)
                try:
                    s6.rpc("tastecard_set_consent", {"p_gathering": GID, "p_card": False})
                    s6.commit()
                except Exception as e:
                    errors.append(plain_err(e))
                    s6.rollback()
            s6.close()

        run_threads([loop_save, loop_revoke])
        deadlocks = [e for e in errors if "deadlock" in (e.get("message", "") + e.get("hint", "")).lower()]
        r.check("8회 저장·철회 동시 실행에 교착 상태가 없다", not deadlocks, deadlocks[:2])
        r.check("반복 실행에서 예상 밖 오류가 없다", not errors, errors[:2])
        row = fetch1(dsn, dbname, "select count(*) from public.cards where gathering_id=%s and owner_id=%s", [GID, U2])
        r.check("반복 실행 뒤 카드가 하나만 남는다(중복 없음)", row[0] == 1, row)
        row = fetch1(dsn, dbname, "select count(*) from public.card_contact where gathering_id=%s and owner_id=%s", [GID, U2])
        r.check("민감정보 행도 중복되지 않는다", row[0] == 1, row)

        # ──────────────────────────────────────────────
        r.section("v2.4 — 삭제 코드 생성 경쟁 · 익명 정리 경쟁")
        # 앞선 반복 테스트로 쌓인 Rate Limit 기록을 비웁니다(같은 사용자로 계속 실행).
        admin0 = connect(dsn, dbname, True)
        acur0 = admin0.cursor()
        acur0.execute("delete from public.tastecard_events where user_id = %s", (U2,))
        admin0.commit()
        admin0.close()

        # (1) 같은 카드를 동시에 처음 저장 — 코드는 정확히 하나만 발급되어야 합니다
        s = Session(dsn, dbname)
        s.begin(U2)
        s.rpc("tastecard_delete_card", {"p_id": fetch1(dsn, dbname,
              "select id from public.cards where gathering_id=%s and owner_id=%s", [GID, U2])[0]})
        s.commit()
        s.close()

        codes = []
        lock = threading.Lock()

        def first_save(tag):
            s2 = Session(dsn, dbname)
            s2.begin(U2)
            out = s2.rpc("tastecard_save_card", {
                "p_gathering": GID, "p_payload": {"name_ko": "동시" + tag},
                "p_consent": True, "p_allergy_collect": True, "p_allergy_consent": False
            })
            s2.commit()
            s2.close()
            with lock:
                codes.append((out or {}).get("deletion_code"))
            return out

        res, errs = run_threads([lambda: first_save("A"), lambda: first_save("B")])
        r.check("동시 첫 저장이 모두 오류 없이 끝난다", not any(errs), [str(e) for e in errs if e])
        issued = [c for c in codes if c]
        r.check("동시 저장에서 삭제 코드는 한 번만 발급된다", len(issued) == 1, codes)
        row = fetch1(dsn, dbname, "select count(*) from public.card_deletion_codes where gathering_id=%s", [GID])
        r.check("코드 행도 카드당 하나만 남는다", row[0] == 1, row)

        # (3) 수집 철회 ↔ 알레르기 포함 저장 — 마지막 상태에 알레르기가 남지 않아야 합니다
        locked3 = threading.Event()

        def save_with_allergy():
            s4 = Session(dsn, dbname)
            s4.begin(U2)
            s4.rpc("tastecard_save_card", {
                "p_gathering": GID, "p_payload": {"name_ko": "알레르기저장", "allergies": ["땅콩"]},
                "p_consent": True, "p_allergy_collect": True, "p_allergy_consent": False
            })
            locked3.set()
            time.sleep(0.4)
            s4.commit()
            s4.close()
            return "saved"

        def withdraw_collect():
            locked3.wait(10)
            s5 = Session(dsn, dbname)
            s5.begin(U2)
            s5.rpc("tastecard_set_consent", {"p_gathering": GID, "p_allergy_collect": False})
            s5.commit()
            s5.close()
            return "withdrawn"

        res, errs = run_threads([save_with_allergy, withdraw_collect])
        r.check("수집 철회와 저장이 모두 오류 없이 끝난다", not any(errs), [str(e) for e in errs if e])
        row = fetch1(dsn, dbname, "select count(*) from public.card_allergy where gathering_id=%s and owner_id=%s", [GID, U2])
        r.check("수집 철회가 이기면 알레르기 행이 남지 않는다", row[0] == 0, row)
        row = fetch1(dsn, dbname, "select allergy_collect_consent, allergy_share_consent from public.gathering_members where gathering_id=%s and user_id=%s", [GID, U2])
        r.check("수집·공유 동의도 함께 꺼진 상태로 끝난다", row and row[0] is False and row[1] is False, row)

        # (4) 삭제 시도 등록 제한 — 동시에 몰려도 시간당 10회를 넘지 않습니다
        ok_begins = []
        lock2 = threading.Lock()

        def begin_del(tag):
            s6 = Session(dsn, dbname)
            s6.begin(U2)
            try:
                out = s6.rpc("tastecard_begin_delete_attempt", {"p_slug": slug})
                s6.commit()
                with lock2:
                    ok_begins.append(out)
                return "ok"
            except Exception as e:
                s6.rollback()
                with lock2:
                    ok_begins.append({"error": plain_err(e).get("hint", "")})
                return "err"
            finally:
                s6.close()

        run_threads([lambda i=i: begin_del(str(i)) for i in range(14)])
        ok_count = len([x for x in ok_begins if not (isinstance(x, dict) and x.get("error"))])
        limited = len([x for x in ok_begins if isinstance(x, dict) and x.get("error") == "rate_limited"])
        r.check("동시 삭제 시도도 시간당 10회에서 막힌다", ok_count <= 10 and limited >= 4, f"ok={ok_count} limited={limited}")

        # (5) 90일 익명 계정 정리 ↔ 모임 개설 — 살아 있는 사용자를 지우지 않습니다
        old_uid = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
        admin = connect(dsn, dbname, True)
        acur = admin.cursor()
        acur.execute("""insert into auth.users (id, is_anonymous, created_at)
                        values (%s, true, now() - interval '120 days')
                        on conflict (id) do nothing""", (old_uid,))
        admin.commit()
        admin.close()

        raced = {}

        def cleanup_run():
            s7 = Session(dsn, dbname)
            s7.begin_service()
            s7.cur.execute("select public.tastecard_cleanup_orphan_anon_users(false)")
            raced["cleanup"] = s7.cur.fetchone()[0]
            s7.commit()
            s7.close()
            return "cleanup"

        def create_run():
            s8 = Session(dsn, dbname)
            s8.begin(old_uid)
            try:
                out = s8.rpc("tastecard_create_gathering", {"p_title": "정리 경쟁", "p_adult_confirmed": True})
                s8.commit()
                raced["created"] = out
                return "created"
            except Exception as e:
                raced["create_error"] = plain_err(e)
                s8.rollback()
                return "error"
            finally:
                s8.close()

        run_threads([cleanup_run, create_run])
        user_row = fetch1(dsn, dbname, "select count(*) from auth.users where id=%s", [old_uid])
        gathering_row = fetch1(dsn, dbname, "select count(*) from public.gatherings where owner_id=%s", [old_uid])
        r.check("정리와 개설이 동시에 일어나도 고아 모임을 만들지 않는다",
                not (gathering_row[0] > 0 and user_row[0] == 0),
                json.dumps({"user": user_row[0], "gatherings": gathering_row[0], "raced": {k: (v if k != 'created' else 'ok') for k, v in raced.items()}}, ensure_ascii=False, default=str)[:400])
        r.check("경쟁 뒤에도 결과가 일관된다(개설 성공 시 계정 유지 / 실패 시 계정 삭제)",
                (user_row[0] == 1 and gathering_row[0] == 1) or (user_row[0] == 0 and gathering_row[0] == 0),
                json.dumps({"user": user_row[0], "gatherings": gathering_row[0]}, default=str))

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
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    print("=" * 60)
    for name, detail in r.failed:
        print(" -", name, detail)
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
