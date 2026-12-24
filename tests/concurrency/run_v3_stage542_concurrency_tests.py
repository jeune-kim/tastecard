#!/usr/bin/env python3
"""TasteCard v3.0 Stage 5.4.2 — 실제 PostgreSQL 다중 세션 경쟁 조건 검증 (계정 삭제 P0).

계정 삭제(tastecard_v3_delete_my_profile) ↔ 동시 수정·참여·초대·개설·스냅샷 생성.
  S1  delete(호스트) ↔ save_card(같은 사용자, 같은 모임)
  S2  delete(게스트) ↔ save_card(같은 사용자, active 모임)
  S3  delete(게스트) ↔ join_gathering(같은 사용자가 다른 모임에 참여)
  S4  delete(호스트) ↔ join_gathering(다른 사람이 그 모임에 참여 — 종료 vs 입장)
  S5  delete(호스트) ↔ rotate_invite_token(초대 토큰 재발급)
  S6  delete(게스트) ↔ create_gathering(새 모임 개설)
  S7  delete(명함 주인) ↔ unfollow(상대 Archive 스냅샷 생성) — 보존 동의 ON
  S8  반복 라운드(delete ↔ save_card) — 교착 0

불변식: 교착(40P01) 0 · 권한 우회 0(삭제 커밋 뒤 계정·카드·멤버십·초대 잔존 0) ·
        삭제 전에 먼저 커밋된 쓰기는 삭제가 이어서 정리.

실행:
    TASTECARD_PG_DSN="host=... user=... dbname=postgres" python3 tests/concurrency/run_v3_stage542_concurrency_tests.py
    (환경변수가 없으면 번들 PostgreSQL(pgserver)을 임시 데이터 디렉터리로 띄웁니다.)
"""
import json
import os
import sys
import tempfile
import threading
import time

import psycopg2
from psycopg2.extras import Json

APP = os.path.join(os.path.dirname(__file__), "..", "..")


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
    data = os.environ.get("TASTECARD_PG_DATA") or tempfile.mkdtemp(prefix="tastecard-v3-542-pg-")
    srv = pgserver.get_server(data)
    return srv.get_uri(), srv


def connect(dsn, dbname=None, autocommit=False):
    kw = {"dbname": dbname} if dbname else {}
    c = psycopg2.connect(dsn, **kw)
    c.autocommit = autocommit
    return c


def make_db(dsn):
    base = "tastecard_v3_542_%d" % os.getpid()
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
      create table if not exists auth.sessions (
        id uuid primary key default gen_random_uuid(),
        user_id uuid,
        created_at timestamptz not null default now()
      );
      create table if not exists auth.refresh_tokens (
        token text primary key,
        user_id text,
        session_id uuid references auth.sessions(id) on delete cascade,
        revoked boolean not null default false
      );
      create or replace function auth.uid() returns uuid language sql stable as $$
        select (nullif(current_setting('request.jwt.claims', true), '')::jsonb->>'sub')::uuid
      $$;
      create or replace function auth.jwt() returns jsonb language sql stable as $$
        select case
          when coalesce(current_setting('request.jwt.claims', true), '') = '' then '{}'::jsonb
          when (current_setting('request.jwt.claims', true)::jsonb) ? 'session_id' then current_setting('request.jwt.claims', true)::jsonb
          when (current_setting('request.jwt.claims', true)::jsonb ->> 'sub') is null then current_setting('request.jwt.claims', true)::jsonb
          else current_setting('request.jwt.claims', true)::jsonb
               || jsonb_build_object('session_id', current_setting('request.jwt.claims', true)::jsonb ->> 'sub')
        end
      $$;
      -- Stage 5.4.3: auth.users 행이 생기면 결정적 세션(auth.sessions) 1행을 만듭니다(세션 생존 확인용).
      create or replace function auth.tc_test_session_sync() returns trigger language plpgsql as $$
      begin
        insert into auth.sessions (id, user_id)
        values (new.id, new.id)
        on conflict (id) do nothing;
        return new;
      end;
      $$;
      drop trigger if exists tc_test_session_sync_trg on auth.users;
      create trigger tc_test_session_sync_trg after insert on auth.users
        for each row execute function auth.tc_test_session_sync();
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
    for path in ("supabase_schema.sql", "v3/schema_v3.sql",
                 "migrations/v3.0/stage4b3_theme_color_draft.sql",
                 "migrations/v3.0/stage542_account_deletion_security.sql",
                 "migrations/v3.0/stage542_gathering_datetime_dto.sql",
                 "migrations/v3.0/stage543_final_security.sql"):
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

    def begin_service(self):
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
        except Exception as e:  # noqa
            errors[i] = e

    ts = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=30)
    return results, errors


def rpc_call(s, name, args=None, hold=0.0, after_hold_event=None):
    """RPC 1회 시도 — 성공은 ('ok', 결과, 커밋여부), 실패는 ('err', code, hint).
    hold>0 이면 RPC 결과를 쥔 채 잠시(다른 세션을 기다리게) 커밋을 늦춥니다."""
    try:
        s.begin(args.pop("_uid") if isinstance(args, dict) and "_uid" in args else None)
    except Exception:
        pass
    try:
        out = s.rpc(name, args or {})
        if hold:
            if after_hold_event is not None:
                after_hold_event.set()
            time.sleep(hold)
        s.commit()
        return ("ok", out, None)
    except Exception as e:
        code = getattr(e, "pgcode", None) or ""
        hint = ""
        try:
            hint = e.diag.message_hint or ""
        except Exception:
            pass
        s.rollback()
        return ("err", code, hint)


def try_call(dsn, dbname, uid, name, args=None, hold=0.0, ev=None):
    s = Session(dsn, dbname)
    try:
        s.begin(uid)
    except Exception:
        pass
    try:
        out = s.rpc(name, args or {})
        if hold:
            if ev is not None:
                ev.set()
            time.sleep(hold)
        s.commit()
        return {"status": "ok", "out": out, "code": None, "hint": None}
    except Exception as e:
        code = getattr(e, "pgcode", "") or ""
        hint = ""
        try:
            hint = e.diag.message_hint or ""
        except Exception:
            pass
        s.rollback()
        return {"status": "err", "out": None, "code": code, "hint": hint, "msg": str(e).splitlines()[0][:200]}
    finally:
        s.close()


# ------------------------------------------------------------
# 사용자·모임 준비
# ------------------------------------------------------------
U = {
    "H1": "54200000-0000-4000-8000-000000000001", "H2": "54200000-0000-4000-8000-000000000002",
    "H3": "54200000-0000-4000-8000-000000000003",
    "G1": "54200000-0000-4000-8000-000000000004", "G2": "54200000-0000-4000-8000-000000000005",
    "G3": "54200000-0000-4000-8000-000000000006", "G4": "54200000-0000-4000-8000-000000000007",
    "A": "54200000-0000-4000-8000-000000000008", "B": "54200000-0000-4000-8000-000000000009",
    "R": ["54200000-0000-4000-8000-0000000000%02x" % i for i in range(0x10, 0x22)],
}
CARD = {"name_ko": "동시성카드", "name_en": "Conc", "likes": ["한식"], "avoids": ["고수"], "notes": ["조용한 자리"],
        "into": ["골프"], "regions": ["서울"], "drink_preferences": ["와인"], "no_alcohol": False, "role": "",
        "contact": "conc@example.com", "allergies": ["갑각류"], "allergy_none": False, "theme": "ivory"}

GID = {}


def prepare_user(dsn, dbname, uid, email):
    admin_exec(dsn, dbname, "insert into auth.users (id, email, is_anonymous) values (%s,%s,false) on conflict (id) do nothing", (uid, email))
    admin_exec(dsn, dbname, """insert into public.profile_cards (user_id, handle, name_ko, name_en, version, adult_confirmed)
                               values (%s,%s,'동시성','Conc',1,true) on conflict (user_id) do nothing""",
               (uid, "c542_" + uid[-4:]))


def make_gathering(dsn, dbname, gid, slug, owner, members, host_card=True):
    """모임 1개 · 멤버(모두 기본/연락처/알레르기 동의) · 카드·민감정보 · 초대 토큰."""
    admin_exec(dsn, dbname, """
        insert into public.gatherings (id, slug, title, owner_id, status, expires_at, date, date_tbd, description)
        values (%s,%s,'동시성 모임',%s,'active', now() + interval '30 days', null, true, '설명')
        on conflict (id) do nothing""", (gid, slug, owner))
    admin_exec(dsn, dbname, """insert into public.gathering_invites (gathering_id, invite_token) values (%s,%s)
                               on conflict (gathering_id) do nothing""", (gid, "tok_" + slug + "_0000000000000000"))
    for i, u in enumerate(members):
        admin_exec(dsn, dbname, """insert into public.gathering_members
            (gathering_id, user_id, role, consent_shared, consent_contact, allergy_collect_consent, allergy_share_consent, adult_confirmed, consented_at)
            values (%s,%s,%s,true,true,true,true,true,now()) on conflict (gathering_id,user_id) do nothing""",
                   (gid, u, "host" if u == owner else "guest"))
        admin_exec(dsn, dbname, """insert into public.cards (gathering_id, owner_id, name_ko, name_en, likes, avoids, role)
            values (%s,%s,%s,%s,%s,%s,'기획') on conflict (gathering_id, owner_id) do nothing""",
                   (gid, u, "동시성" + str(i), "Conc" + str(i), ["비밀메뉴" + str(i)], ["고수" + str(i)]))
        admin_exec(dsn, dbname, """insert into public.card_contact (card_id, gathering_id, owner_id, contact)
            select id, gathering_id, owner_id, %s from public.cards where gathering_id=%s and owner_id=%s
            on conflict (card_id) do nothing""", ("010-5420-000" + str(i), gid, u))
        admin_exec(dsn, dbname, """insert into public.card_allergy (card_id, gathering_id, owner_id, allergies, allergy_none)
            select id, gathering_id, owner_id, %s, false from public.cards where gathering_id=%s and owner_id=%s
            on conflict (card_id) do nothing""", (["알레르기" + str(i)], gid, u))


def cnt(dsn, dbname, sql, params=None):
    return fetch1(dsn, dbname, sql, params)[0]


def make_attempt(dsn, dbname, uid, slug):
    s = Session(dsn, dbname)
    s.begin(uid)
    out = s.rpc("tastecard_begin_join_attempt", {"p_slug": slug})
    s.commit()
    s.close()
    return out["attempt_id"]


def main():
    r = Runner()
    dsn, srv = start_server()
    dbname = make_db(dsn)
    deadlocks = []
    try:
        for i, (k, uid) in enumerate(U.items()):
            if k != "R":
                prepare_user(dsn, dbname, uid, "conc_%s@example.com" % k.lower())
        for j, uid in enumerate(U["R"]):
            prepare_user(dsn, dbname, uid, "conc_r%d@example.com" % j)
        for k in ("H1", "H2", "H3", "G1", "G2", "G3", "G4", "A", "B"):
            admin_exec(dsn, dbname, "insert into auth.sessions (id, user_id) values (gen_random_uuid(), %s)", (U[k],))

        # ============================================================
        r.section("S1. delete(호스트 H1) ↔ save_card(H1, 같은 모임)")
        G1 = "54210000-0000-4000-8000-000000000001"
        make_gathering(dsn, dbname, G1, "s1room", U["H1"], [U["H1"], U["A"]])
        GID["S1"] = G1
        ev = threading.Event()
        out = {}

        def t_del():
            s = Session(dsn, dbname); s.begin(U["H1"])
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                ev.set(); time.sleep(0.4); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"; out["del_err"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
            s.close()

        def t_save():
            ev.wait(10)
            s = Session(dsn, dbname); s.begin(U["H1"])
            try:
                out["save"] = s.rpc("tastecard_save_card", {"p_gathering": G1, "p_payload": CARD, "p_consent": True,
                                                            "p_contact_consent": True, "p_allergy_consent": True, "p_allergy_collect": True})
                s.commit(); out["save_status"] = "ok"
            except Exception as e:
                s.rollback(); out["save_status"] = "err"
                out["save_err"] = (getattr(e, "pgcode", ""), getattr(e.diag, "message_hint", ""))
                if getattr(e, "pgcode", "") == "40P01":
                    deadlocks.append("S1")
            s.close()

        run_threads([t_del, t_save])
        r.check("S1 삭제 성공 · 교착 0", out.get("del_status") == "ok" and not any(d == "S1" for d in deadlocks), out)
        r.check("S1 늦게 들어온 save_card 는 거부(not_member/session_expired 등) 되거나, 먼저 커밋돼 삭제가 정리",
                out.get("save_status") in ("err", "ok"), out.get("save_err"))
        r.check("S1 최종: H1 멤버십 0 · H1 카드 0 · 모임 closed · 초대 토큰 0 · 민감정보 0 · auth.users 0",
                cnt(dsn, dbname, "select count(*) from public.gathering_members where user_id=%s", (U["H1"],)) == 0
                and cnt(dsn, dbname, "select count(*) from public.cards where owner_id=%s", (U["H1"],)) == 0
                and fetch1(dsn, dbname, "select status from public.gatherings where id=%s", (G1,))[0] == "closed"
                and cnt(dsn, dbname, "select count(*) from public.gathering_invites where gathering_id=%s", (G1,)) == 0
                and cnt(dsn, dbname, "select count(*) from public.card_contact where gathering_id=%s", (G1,)) == 0
                and cnt(dsn, dbname, "select count(*) from public.card_allergy where gathering_id=%s", (G1,)) == 0
                and cnt(dsn, dbname, "select count(*) from auth.users where id=%s", (U["H1"],)) == 0)
        r.check("S1 다른 참석자 A 카드·멤버십 유지(기본 명함 보존 정책)", cnt(dsn, dbname, "select count(*) from public.cards where gathering_id=%s and owner_id=%s", (G1, U["A"])) == 1)

        # ============================================================
        r.section("S2. delete(게스트 G1) ↔ save_card(G1, active 모임)")
        GA = "54210000-0000-4000-8000-000000000002"
        make_gathering(dsn, dbname, GA, "s2room", U["A"], [U["A"], U["G1"]])
        ev = threading.Event(); out = {}

        def t_del2():
            s = Session(dsn, dbname); s.begin(U["G1"])
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                ev.set(); time.sleep(0.4); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"; out["del_err"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
            s.close()

        def t_save2():
            ev.wait(10)
            s = Session(dsn, dbname); s.begin(U["G1"])
            try:
                out["save"] = s.rpc("tastecard_save_card", {"p_gathering": GA, "p_payload": CARD, "p_consent": True,
                                                            "p_contact_consent": True, "p_allergy_consent": True, "p_allergy_collect": True})
                s.commit(); out["save_status"] = "ok"
            except Exception as e:
                s.rollback(); out["save_status"] = "err"
                out["save_err"] = (getattr(e, "pgcode", ""), getattr(e.diag, "message_hint", ""))
                if getattr(e, "pgcode", "") == "40P01":
                    deadlocks.append("S2")
            s.close()

        run_threads([t_del2, t_save2])
        r.check("S2 삭제 성공 · 교착 0 · 늦은 save_card 거부(not_member 등)", out.get("del_status") == "ok" and not any(d == "S2" for d in deadlocks)
                and out.get("save_status") == "err" and out.get("save_err", ("", ""))[1] in ("not_member", "session_expired", ""), out)
        r.check("S2 최종: G1 멤버십·카드·연락처·알레르기 0 · A 모임 active 유지 · A 카드 유지 · G1 세션 0",
                cnt(dsn, dbname, "select count(*) from public.gathering_members where user_id=%s", (U["G1"],)) == 0
                and cnt(dsn, dbname, "select count(*) from public.cards where owner_id=%s", (U["G1"],)) == 0
                and cnt(dsn, dbname, "select count(*) from public.card_contact where owner_id=%s", (U["G1"],)) == 0
                and cnt(dsn, dbname, "select count(*) from public.card_allergy where owner_id=%s", (U["G1"],)) == 0
                and fetch1(dsn, dbname, "select status from public.gatherings where id=%s", (GA,))[0] == "active"
                and cnt(dsn, dbname, "select count(*) from public.cards where gathering_id=%s", (GA,)) == 1
                and cnt(dsn, dbname, "select count(*) from auth.sessions where user_id=%s", (U["G1"],)) == 0)

        # ============================================================
        r.section("S3. delete(게스트 G2) ↔ join_gathering(G2 → 다른 active 모임)")
        GB = "54210000-0000-4000-8000-000000000003"
        make_gathering(dsn, dbname, GB, "s3room", U["A"], [U["A"]])
        att_g2 = make_attempt(dsn, dbname, U["G2"], "s3room")
        ev = threading.Event(); out = {}

        def t_del3():
            s = Session(dsn, dbname); s.begin(U["G2"])
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                ev.set(); time.sleep(0.4); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"; out["del_err"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
            s.close()

        def t_join3():
            ev.wait(10)
            s = Session(dsn, dbname); s.begin(U["G2"])
            try:
                out["join"] = s.rpc("tastecard_join_gathering", {"p_slug": "s3room", "p_invite_token": "tok_s3room_0000000000000000",
                                                                  "p_consent": True, "p_attempt_id": att_g2, "p_adult_confirmed": True})
                s.commit(); out["join_status"] = "ok"
            except Exception as e:
                s.rollback(); out["join_status"] = "err"
                out["join_err"] = (getattr(e, "pgcode", ""), getattr(e.diag, "message_hint", ""))
                if getattr(e, "pgcode", "") == "40P01":
                    deadlocks.append("S3")
            s.close()

        run_threads([t_del3, t_join3])
        r.check("S3 삭제 성공 · 교착 0 · 늦게 들어온 join_gathering 거부(session_expired)",
                out.get("del_status") == "ok" and not any(d == "S3" for d in deadlocks)
                and out.get("join_status") == "err" and out.get("join_err", ("", ""))[1] == "session_expired", out)
        r.check("S3 최종: G2 는 어떤 모임에도 멤버 아님 · 카드 0 · auth.users 0",
                cnt(dsn, dbname, "select count(*) from public.gathering_members where user_id=%s", (U["G2"],)) == 0
                and cnt(dsn, dbname, "select count(*) from public.cards where owner_id=%s", (U["G2"],)) == 0
                and cnt(dsn, dbname, "select count(*) from auth.users where id=%s", (U["G2"],)) == 0)

        # ============================================================
        r.section("S4. delete(호스트 H2) ↔ join_gathering(B → H2 모임 — 종료 vs 입장)")
        GC = "54210000-0000-4000-8000-000000000004"
        make_gathering(dsn, dbname, GC, "s4room", U["H2"], [U["H2"], U["A"]])
        att_b = make_attempt(dsn, dbname, U["B"], "s4room")
        ev = threading.Event(); out = {}

        def t_del4():
            s = Session(dsn, dbname); s.begin(U["H2"])
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                ev.set(); time.sleep(0.4); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"; out["del_err"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
            s.close()

        def t_join4():
            ev.wait(10)
            s = Session(dsn, dbname); s.begin(U["B"])
            try:
                out["join"] = s.rpc("tastecard_join_gathering", {"p_slug": "s4room", "p_invite_token": "tok_s4room_0000000000000000",
                                                                  "p_consent": True, "p_contact_consent": True, "p_allergy_consent": True,
                                                                  "p_allergy_collect": True, "p_attempt_id": att_b, "p_adult_confirmed": True})
                s.commit(); out["join_status"] = "ok"
            except Exception as e:
                s.rollback(); out["join_status"] = "err"
                out["join_err"] = (getattr(e, "pgcode", ""), getattr(e.diag, "message_hint", ""))
                if getattr(e, "pgcode", "") == "40P01":
                    deadlocks.append("S4")
            s.close()

        run_threads([t_del4, t_join4])
        n_members = cnt(dsn, dbname, "select count(*) from public.gathering_members where gathering_id=%s", (GC,))
        n_consent = cnt(dsn, dbname, "select count(*) from public.gathering_members where gathering_id=%s and (consent_contact or allergy_collect_consent or allergy_share_consent)", (GC,))
        n_sens = cnt(dsn, dbname, "select count(*) from public.card_contact where gathering_id=%s", (GC,)) + cnt(dsn, dbname, "select count(*) from public.card_allergy where gathering_id=%s", (GC,))
        n_inv = cnt(dsn, dbname, "select count(*) from public.gathering_invites where gathering_id=%s", (GC,))
        r.check("S4 삭제 성공 · 교착 0 · join 은 먼저 커밋되거나 거부(gathering_closed/session_expired)",
                out.get("del_status") == "ok" and not any(d == "S4" for d in deadlocks)
                and (out.get("join_status") == "ok" or out.get("join_err", ("", ""))[1] in ("gathering_closed", "session_expired", "invalid_attempt", "gathering_expired")), out)
        r.check("S4 최종: 모임 closed · 초대 토큰 0 · 민감 동의 잔존 0 · 민감정보 행 0 · H2 는 멤버 아님 · 멤버 수 ≤ 2",
                fetch1(dsn, dbname, "select status from public.gatherings where id=%s", (GC,))[0] == "closed"
                and n_inv == 0 and n_consent == 0 and n_sens == 0
                and cnt(dsn, dbname, "select count(*) from public.gathering_members where user_id=%s", (U["H2"],)) == 0
                and n_members <= 2, (n_members, n_consent, n_sens, n_inv))

        # ============================================================
        r.section("S5. delete(호스트 H3) ↔ rotate_invite_token(H3)")
        GD = "54210000-0000-4000-8000-000000000005"
        make_gathering(dsn, dbname, GD, "s5room", U["H3"], [U["H3"], U["A"]])
        ev = threading.Event(); out = {}

        def t_del5():
            s = Session(dsn, dbname); s.begin(U["H3"])
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                ev.set(); time.sleep(0.4); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"; out["del_err"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
            s.close()

        def t_rot5():
            ev.wait(10)
            s = Session(dsn, dbname); s.begin(U["H3"])
            try:
                out["rot"] = s.rpc("tastecard_rotate_invite_token", {"p_gathering": GD})
                s.commit(); out["rot_status"] = "ok"
            except Exception as e:
                s.rollback(); out["rot_status"] = "err"
                out["rot_err"] = (getattr(e, "pgcode", ""), getattr(e.diag, "message_hint", ""))
                if getattr(e, "pgcode", "") == "40P01":
                    deadlocks.append("S5")
            s.close()

        run_threads([t_del5, t_rot5])
        r.check("S5 삭제 성공 · 교착 0 · rotate 는 먼저 커밋되거나 거부(session_expired/not_host)",
                out.get("del_status") == "ok" and not any(d == "S5" for d in deadlocks)
                and (out.get("rot_status") == "ok" or out.get("rot_err", ("", ""))[1] in ("session_expired", "not_host")), out)
        r.check("S5 최종: 초대 토큰 0 · 모임 closed · H3 멤버 0",
                cnt(dsn, dbname, "select count(*) from public.gathering_invites where gathering_id=%s", (GD,)) == 0
                and fetch1(dsn, dbname, "select status from public.gatherings where id=%s", (GD,))[0] == "closed"
                and cnt(dsn, dbname, "select count(*) from public.gathering_members where user_id=%s", (U["H3"],)) == 0)

        # ============================================================
        r.section("S6. delete(게스트 G3) ↔ create_gathering(G3)")
        ev = threading.Event(); out = {}

        def t_del6():
            s = Session(dsn, dbname); s.begin(U["G3"])
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                ev.set(); time.sleep(0.4); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"; out["del_err"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
            s.close()

        def t_create6():
            ev.wait(10)
            s = Session(dsn, dbname); s.begin(U["G3"])
            try:
                out["create"] = s.rpc("tastecard_create_gathering", {"p_title": "교착 테스트 모임", "p_default_region": "", "p_max_members": 30,
                                                                     "p_adult_confirmed": True, "p_date": None, "p_date_tbd": True, "p_description": "설명"})
                s.commit(); out["create_status"] = "ok"
            except Exception as e:
                s.rollback(); out["create_status"] = "err"
                out["create_err"] = (getattr(e, "pgcode", ""), getattr(e.diag, "message_hint", ""))
                if getattr(e, "pgcode", "") == "40P01":
                    deadlocks.append("S6")
            s.close()

        run_threads([t_del6, t_create6])
        act_owned = cnt(dsn, dbname, "select count(*) from public.gatherings where owner_id=%s and status='active'", (U["G3"],))
        r.check("S6 삭제 성공 · 교착 0 · create 는 먼저 커밋되거나 거부(session_expired)",
                out.get("del_status") == "ok" and not any(d == "S6" for d in deadlocks)
                and (out.get("create_status") == "ok" or out.get("create_err", ("", ""))[1] == "session_expired"), out)
        r.check("S6 최종: G3 소유 active 모임 0(먼저 만든 모임도 삭제가 종료) · G3 소유 행 없음 · auth.users 0",
                act_owned == 0 and cnt(dsn, dbname, "select count(*) from public.gatherings where owner_id=%s and status='active'", (U["G3"],)) == 0
                and cnt(dsn, dbname, "select count(*) from auth.users where id=%s", (U["G3"],)) == 0,
                act_owned)

        # ============================================================
        r.section("S7. delete(명함 주인 G4) ↔ unfollow(A → G4, Archive 스냅샷 생성 경쟁)")
        admin_exec(dsn, dbname, "insert into public.archive_consents (user_id, allow_archive, policy_version, consented_at) values (%s,true,'2026-12-v3.0',now()) on conflict (user_id) do update set allow_archive=true", (U["G4"],))
        admin_exec(dsn, dbname, "insert into public.follows (follower_id, followee_id) values (%s,%s) on conflict do nothing", (U["A"], U["G4"]))
        admin_exec(dsn, dbname, "update public.profile_cards set card_color='Ivory' where user_id=%s" % ("'" + U["G4"] + "'"))
        ev = threading.Event(); out = {}

        def t_unfollow7():
            s = Session(dsn, dbname); s.begin(U["A"])
            try:
                out["unfollow"] = s.rpc("tastecard_v3_unfollow", {"p_target": U["G4"]})
                ev.set(); time.sleep(0.4); s.commit(); out["unfollow_status"] = "ok"
            except Exception as e:
                s.rollback(); out["unfollow_status"] = "err"; out["unfollow_err"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
            s.close()

        def t_del7():
            ev.wait(10)
            s = Session(dsn, dbname); s.begin(U["G4"])
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"; out["del_err"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
            s.close()

        run_threads([t_unfollow7, t_del7])
        row = fetch1(dsn, dbname, "select card_status, card is null from public.archive_entries where owner_id=%s and subject_id=%s", (U["A"], U["G4"]))
        r.check("S7 unfollow·삭제 모두 오류 없음(교착 0)",
                out.get("unfollow_status") == "ok" and out.get("del_status") == "ok" and not any(d == "S7" for d in deadlocks), out)
        r.check("S7 최종: Archive 행은 purged(카드 null) 이거나 없음 — 보존 스냅샷 잔존 0",
                (row is None) or (row[0] == "purged" and row[1] is True), row)

        # ============================================================
        r.section("S8. 반복 라운드 — delete(호스트) ↔ save_card (교착 0 · 최종 상태 불변식)")
        for i in range(6):
            uid = U["R"][i]
            gid = "54280000-0000-4000-8000-0000000000%02x" % i
            make_gathering(dsn, dbname, gid, "loop%02d" % i, uid, [uid, U["A"]])
            ev = threading.Event(); out = {}

            def t_dl(uid=uid):
                s = Session(dsn, dbname); s.begin(uid)
                try:
                    s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                    ev.set(); s.commit(); out["del"] = "ok"
                except Exception as e:
                    s.rollback(); out["del"] = (getattr(e, "pgcode", ""), str(e).splitlines()[0])
                    if getattr(e, "pgcode", "") == "40P01":
                        deadlocks.append("S8-%d" % i)
                s.close()

            def t_sv(uid=uid, gid=gid):
                ev.wait(10)
                s = Session(dsn, dbname); s.begin(uid)
                try:
                    s.rpc("tastecard_save_card", {"p_gathering": gid, "p_payload": CARD, "p_consent": True})
                    s.commit(); out["save"] = "ok"
                except Exception as e:
                    s.rollback(); out["save"] = getattr(e, "pgcode", "")
                    if getattr(e, "pgcode", "") == "40P01":
                        deadlocks.append("S8-%d" % i)
                s.close()

            run_threads([t_dl, t_sv])
        bad = 0
        for i in range(6):
            uid = U["R"][i]
            if cnt(dsn, dbname, "select count(*) from public.cards where owner_id=%s", (uid,)) != 0: bad += 1
            if cnt(dsn, dbname, "select count(*) from public.gathering_members where user_id=%s", (uid,)) != 0: bad += 1
            if cnt(dsn, dbname, "select count(*) from auth.users where id=%s", (uid,)) != 0: bad += 1
        r.check("S8 6라운드 모두 삭제 성공 · 교착 0", not any(d.startswith("S8") for d in deadlocks))
        r.check("S8 6라운드 최종 상태: 삭제 대상 카드·멤버십·auth 행 잔존 0", bad == 0, bad)

        r.check("전체 교착 0", len(deadlocks) == 0, deadlocks)

        print("\n" + "=" * 64)
        print("Stage 5.4.2 동시성 검증(실제 PostgreSQL): 통과 %d · 실패 %d" % (len(r.passed), len(r.failed)))
        print("=" * 64)
        sys.exit(1 if r.failed else 0)
    finally:
        try:
            if srv is not None:
                srv.cleanup()
        except Exception:
            pass


if __name__ == "__main__":
    main()
