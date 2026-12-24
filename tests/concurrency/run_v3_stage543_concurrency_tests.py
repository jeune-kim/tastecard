#!/usr/bin/env python3
"""TasteCard v3.0 Stage 5.4.3 — 실제 PostgreSQL 다중 세션 경쟁 조건 검증 (세션 생존 · 메모 보존).

계정 삭제·로그아웃과 동시 쓰기:
  S1  delete(H) ↔ save_note(A→H) — 타인이 삭제자에게 쓰는 비공개 메모(보존 원칙)
  S2  delete(H) ↔ save_note(H→A) — 삭제자가 쓰는 메모(먼저 커밋돼도 삭제가 이어서 정리)
  S3  delete(H) ↔ unfollow(A→H) — Archive 스냅샷(preserved) 생성과 삭제(purged) 직렬화
  S4  로그아웃(A 세션 삭제) ↔ save_note(A→B) — 세션 삭제와 쓰기 경합(먼저 커밋 = 성공 · 뒤 = session_expired)

불변식: 교착(40P01) 0 · 삭제 뒤 H 계정/세션/쓴 메모 0 · A→H 보존 메모는 커밋됐으면 잔존 · 권한 우회 0.

실행:
    TASTECARD_PG_DSN="host=... user=... dbname=postgres" python3 tests/concurrency/run_v3_stage543_concurrency_tests.py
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
            print("  PASS  " + name)
        else:
            self.failed.append((name, detail))
            print("  FAIL  %s  %s" % (name, str(detail)[:500]))

    def section(self, t):
        print("\n== " + t)


def start_server():
    dsn = os.environ.get("TASTECARD_PG_DSN")
    if dsn:
        return dsn, None
    try:
        import pgserver
    except ImportError:
        print("pgserver 가 없습니다. `pip install pgserver psycopg2-binary` 또는 TASTECARD_PG_DSN 을 설정하세요.")
        sys.exit(2)
    data = os.environ.get("TASTECARD_PG_DATA") or tempfile.mkdtemp(prefix="tastecard-v3-543-pg-")
    srv = pgserver.get_server(data)
    return srv.get_uri(), srv


def connect(dsn, dbname=None, autocommit=False):
    kw = {"dbname": dbname} if dbname else {}
    c = psycopg2.connect(dsn, **kw)
    c.autocommit = autocommit
    return c


def make_db(dsn):
    base = "tastecard_v3_543_%d" % os.getpid()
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
      create or replace function auth.tc_test_session_sync() returns trigger language plpgsql as $$
      begin
        insert into auth.sessions (id, user_id) values (new.id, new.id) on conflict (id) do nothing;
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


def cnt(dsn, dbname, sql, params=None):
    return fetch1(dsn, dbname, sql, params)[0]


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


U = {"H1": "54300000-0000-4000-8000-000000000001", "H2": "54300000-0000-4000-8000-000000000002",
     "H3": "54300000-0000-4000-8000-000000000003", "A": "54300000-0000-4000-8000-000000000004",
     "B": "54300000-0000-4000-8000-000000000005"}


def prepare_user(dsn, dbname, uid, handle):
    admin_exec(dsn, dbname, "insert into auth.users (id, email, is_anonymous) values (%s,%s,false) on conflict (id) do nothing",
               (uid, handle + "@example.com"))
    admin_exec(dsn, dbname, """insert into public.profile_cards (user_id, handle, name_ko, name_en, version, adult_confirmed)
                               values (%s,%s,'동시성','Conc',1,true) on conflict (user_id) do nothing""", (uid, handle))


def main():
    r = Runner()
    dsn, srv = start_server()
    dbname = make_db(dsn)
    deadlocks = []
    try:
        for k, uid in U.items():
            prepare_user(dsn, dbname, uid, "c543_" + k.lower())
        H1, H2, H3, A, B = U["H1"], U["H2"], U["H3"], U["A"], U["B"]
        # 관계: A↔H1 (상호 팔로우), H2→A, A→B, H3→A
        admin_exec(dsn, dbname, "insert into public.follows (follower_id, followee_id) values (%s,%s),(%s,%s),(%s,%s),(%s,%s),(%s,%s) on conflict do nothing",
                   (A, H1, H1, A, H2, A, A, B, H3, A))

        # ============================================================
        r.section("S1. delete(H1) ↔ save_note(A→H1) — 타인이 삭제자에게 쓰는 비공개 메모")
        ev = threading.Event(); out = {}

        def t_del():
            s = Session(dsn, dbname); s.begin(H1)
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                ev.set(); time.sleep(0.3); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"
                if getattr(e, "pgcode", "") == "40P01": deadlocks.append("S1")
            s.close()

        def t_note():
            res = try_call(dsn, dbname, A, "tastecard_v3_save_note", {"p_user": H1, "p_note": "동시 A→H1 메모(보존 대상)"})
            out["note"] = res
            if res.get("code") == "40P01": deadlocks.append("S1")

        run_threads([t_del, t_note])
        note_ok = out.get("note", {}).get("status") == "ok"
        rows_a_h1 = cnt(dsn, dbname, "select count(*) from public.personal_notes where owner_id=%s and followee_id=%s", (A, H1))
        r.check("S1 삭제 성공 · 교착 0 · save_note 는 먼저 커밋되면 ok · 삭제 뒤면 not_followed/session_expired",
                out.get("del_status") == "ok" and not any(d == "S1" for d in deadlocks)
                and (note_ok or out.get("note", {}).get("hint") in ("not_followed", "session_expired", "auth_required", "")), out)
        r.check("S1 최종: H1 계정 0 · A→H1 메모는 커밋됐으면 보존(1) · 아니면 0 · H1 이 쓴 메모 0",
                cnt(dsn, dbname, "select count(*) from auth.users where id=%s", (H1,)) == 0
                and rows_a_h1 == (1 if note_ok else 0)
                and cnt(dsn, dbname, "select count(*) from public.personal_notes where owner_id=%s", (H1,)) == 0
                and cnt(dsn, dbname, "select count(*) from public.personal_notes where followee_id=%s and owner_id<>%s", (H1, A)) == 0,
                (note_ok, rows_a_h1))

        # ============================================================
        r.section("S2. delete(H2) ↔ save_note(H2→A) — 삭제자가 쓰는 메모는 먼저 커밋돼도 정리")
        out = {}
        ev = threading.Event()

        def t_del2():
            s = Session(dsn, dbname); s.begin(H2)
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                ev.set(); time.sleep(0.3); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"
                if getattr(e, "pgcode", "") == "40P01": deadlocks.append("S2")
            s.close()

        def t_note2():
            res = try_call(dsn, dbname, H2, "tastecard_v3_save_note", {"p_user": A, "p_note": "H2 가 A 에 쓴 동시 메모"})
            out["note"] = res
            if res.get("code") == "40P01": deadlocks.append("S2")

        run_threads([t_del2, t_note2])
        r.check("S2 삭제 성공 · 교착 0 · 최종 H2 쓴 메모 0(먼저 커밋돼도 삭제가 정리) · H2 계정 0",
                out.get("del_status") == "ok" and not any(d == "S2" for d in deadlocks)
                and cnt(dsn, dbname, "select count(*) from public.personal_notes where owner_id=%s", (H2,)) == 0
                and cnt(dsn, dbname, "select count(*) from auth.users where id=%s", (H2,)) == 0, out)

        # ============================================================
        r.section("S3. delete(H3) ↔ unfollow(A→H3) — Archive 스냅샷(preserved) 과 삭제(purged) 직렬화")
        admin_exec(dsn, dbname, "insert into public.archive_consents (user_id, allow_archive, policy_version, consented_at) values (%s,true,'2026-12-v3.0',now()) on conflict (user_id) do update set allow_archive=true", (H3,))
        admin_exec(dsn, dbname, "insert into public.personal_notes (owner_id, followee_id, note) values (%s,%s,'A→H3 기존 메모') on conflict (owner_id, followee_id) do update set note=excluded.note", (A, H3))
        out = {}

        def t_del3():
            s = Session(dsn, dbname); s.begin(H3)
            try:
                out["del"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
                time.sleep(0.3); s.commit(); out["del_status"] = "ok"
            except Exception as e:
                s.rollback(); out["del_status"] = "err"
                if getattr(e, "pgcode", "") == "40P01": deadlocks.append("S3")
            s.close()

        def t_unf():
            res = try_call(dsn, dbname, A, "tastecard_v3_unfollow", {"p_target": H3})
            out["unfollow"] = res
            if res.get("code") == "40P01": deadlocks.append("S3")

        run_threads([t_del3, t_unf])
        arch = fetch1(dsn, dbname, "select card_status, card, handle, name_ko from public.archive_entries where owner_id=%s and subject_id=%s", (A, H3))
        r.check("S3 삭제 성공 · 교착 0 · unfollow 는 성공 또는 session_expired",
                out.get("del_status") == "ok" and not any(d == "S3" for d in deadlocks)
                and (out.get("unfollow", {}).get("status") == "ok" or out.get("unfollow", {}).get("hint") in ("session_expired", "auth_required", "")), out)
        r.check("S3 최종: H3 계정 0 · Archive 스냅샷이 있으면 purged(카드·핸들·이름 null) · A→H3 기존 메모는 보존",
                cnt(dsn, dbname, "select count(*) from auth.users where id=%s", (H3,)) == 0
                and (arch is None or (arch[0] == "purged" and arch[1] is None and arch[2] is None and arch[3] is None))
                and cnt(dsn, dbname, "select count(*) from public.personal_notes where owner_id=%s and followee_id=%s", (A, H3)) == 1,
                arch)

        # ============================================================
        r.section("S4. 로그아웃(A 세션 행 삭제) ↔ save_note(A→B) — 세션 삭제와 쓰기 경합")
        out = {}

        def t_logout():
            c = connect(dsn, dbname, True); cur = c.cursor()
            cur.execute("delete from auth.sessions where id=%s", (A,))
            time.sleep(0.25)
            c.close(); out["logout"] = "ok"

        def t_write():
            res = try_call(dsn, dbname, A, "tastecard_v3_save_note", {"p_user": B, "p_note": "로그아웃 경합 메모"})
            out["write"] = res
            if res.get("code") == "40P01": deadlocks.append("S4")

        run_threads([t_logout, t_write])
        w = out.get("write", {})
        r.check("S4 교착 0 · save_note 는 로그아웃 커밋 전이면 ok · 뒤면 session_expired",
                not any(d == "S4" for d in deadlocks)
                and (w.get("status") == "ok" or w.get("hint") == "session_expired"), out)
        r.check("S4 최종: A 세션 0 · save_note 가 성공했으면 메모 잔존 · session_expired 면 메모 없음",
                cnt(dsn, dbname, "select count(*) from auth.sessions where user_id=%s", (A,)) == 0
                and cnt(dsn, dbname, "select count(*) from public.personal_notes where owner_id=%s and followee_id=%s", (A, B))
                == (1 if w.get("status") == "ok" else 0), w)
        # 세션이 사라진 A 의 다음 쓰기는 차단
        after = try_call(dsn, dbname, A, "tastecard_v3_save_note", {"p_user": B, "p_note": "로그아웃 뒤 쓰기"})
        r.check("S4 로그아웃 뒤 같은 토큰의 다음 쓰기는 session_expired",
                after.get("status") == "err" and after.get("hint") == "session_expired", after)
        r.check("전체 교착 0", not deadlocks, deadlocks)
    finally:
        if srv is not None:
            try:
                srv.cleanup()
            except Exception:
                pass

    print("\n" + "=" * 60)
    print("Stage 5.4.3 동시성 검증(실제 PostgreSQL): 통과 %d · 실패 %d" % (len(r.passed), len(r.failed)))
    print("=" * 60)
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
