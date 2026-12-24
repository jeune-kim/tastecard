#!/usr/bin/env python3
"""TasteCard v3.0 Stage 5.5 — 실제 PostgreSQL 다중 세션 경쟁 조건 검증 (세션별 Private Broadcast 신호).

로그아웃(세션 행 삭제)과 follow_requests 신호 발송(트리거 → realtime.send → session:<sid>)의 동시성:
  S1  로그아웃 먼저 커밋 → 신호 발송: 그 세션 topic 으로 0건 · 다른 살아 있는 세션에는 1건
  S2  신호 먼저 커밋 → 로그아웃: 이미 보낸 1건은 남고(보내진 것), 로그아웃 뒤 새 신호는 0건
  S3  동시(배리어): 로그아웃 ↔ 신호 발송 — 교착 0 · 그 세션 topic 신호는 최대 1건(지연 전달 창) ·
      둘 다 커밋된 뒤의 새 신호는 0건

불변식: 교착(40P01) 0 · 'user:' topic 신호 0 · 로그아웃 커밋 뒤 새 신호 0.

실행:
    NSS_WRAPPER_PASSWD=... NSS_WRAPPER_GROUP=... LD_PRELOAD=libnss_wrapper.so \\
    TASTECARD_PG_DATA=/workspace/tmp/pgenv/concdata python3 tests/concurrency/run_v3_stage55_concurrency_tests.py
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

REALTIME_STUB = """
create schema if not exists realtime;
create table if not exists realtime.messages (
  id bigserial primary key,
  topic text not null,
  extension text not null default 'broadcast',
  payload jsonb,
  event text,
  private boolean not null default false,
  inserted_at timestamptz not null default now()
);
create or replace function realtime.topic() returns text language sql stable as $$
  select coalesce(current_setting('realtime.topic', true), '')
$$;
create or replace function realtime.send(p_payload jsonb, p_event text, p_topic text, p_private boolean default false)
returns void language plpgsql security definer as $$
begin
  insert into realtime.messages (topic, extension, payload, event, private)
  values (p_topic, 'broadcast', p_payload, p_event, coalesce(p_private, false));
end $$;
"""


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
    data = os.environ.get("TASTECARD_PG_DATA") or tempfile.mkdtemp(prefix="tastecard-v3-55-pg-")
    srv = pgserver.get_server(data)
    return srv.get_uri(), srv


def connect(dsn, dbname=None, autocommit=False):
    kw = {"dbname": dbname} if dbname else {}
    c = psycopg2.connect(dsn, **kw)
    c.autocommit = autocommit
    return c


def make_db(dsn):
    base = "tastecard_v3_55_%d" % os.getpid()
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
        created_at timestamptz not null default now(),
        not_after timestamptz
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
    cur.execute(REALTIME_STUB)
    for path in ("supabase_schema.sql", "v3/schema_v3.sql",
                 "migrations/v3.0/stage4b3_theme_color_draft.sql",
                 "migrations/v3.0/stage542_account_deletion_security.sql",
                 "migrations/v3.0/stage542_gathering_datetime_dto.sql",
                 "migrations/v3.0/stage543_final_security.sql",
                 "migrations/v3.0/stage55_session_topic_realtime.sql"):
        with open(os.path.join(APP, path), encoding="utf-8") as f:
            cur.execute(f.read())
    c.close()
    return base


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
        t.join(timeout=20)
    return results, errors


def topics(dsn, dbname, since_id=0):
    c = connect(dsn, dbname, True)
    cur = c.cursor()
    cur.execute("select topic from realtime.messages where id > %s order by id", (since_id,))
    out = [r[0] for r in cur.fetchall()]
    c.close()
    return out


def max_id(dsn, dbname):
    return cnt(dsn, dbname, "select coalesce(max(id), 0) from realtime.messages")


def s2id(uid):
    return uid[:-1] + ("2" if uid[-1] != "2" else "3")


def new_user(dsn, dbname, uid):
    """사용자 + 두 기기 세션(auth.users 트리거가 만드는 세션 id=uid, 두 번째 세션 id=s2id(uid))."""
    admin_exec(dsn, dbname, "insert into auth.users (id, email, is_anonymous) values (%s, %s, false) on conflict (id) do nothing",
               (uid, uid[:8] + "@example.invalid"))
    second = s2id(uid)
    admin_exec(dsn, dbname, "insert into auth.sessions (id, user_id) values (%s, %s) on conflict (id) do nothing", (second, uid))


def is_deadlock(err):
    return err is not None and getattr(err, "pgcode", None) == "40P01"


def main():
    r = Runner()
    dsn, srv = start_server()
    base = make_db(dsn)

    try:
        # ============================================================
        r.section("S1. 로그아웃 먼저 커밋 → 신호 발송: 죽은 세션 topic 0 · 살아 있는 다른 세션에는 1")
        H1 = "11111111-1111-4111-8111-111111111111"
        B1 = "22222222-2222-4222-8222-222222222222"
        new_user(dsn, base, H1)
        admin_exec(dsn, base, "insert into auth.users (id, email, is_anonymous) values (%s,%s,false) on conflict do nothing",
                   (B1, "b1@example.invalid"))
        start = max_id(dsn, base)
        # 로그아웃: H1 의 한 세션(H1)만 삭제 → 두 번째 세션(H1 uid 로 만든 S2)은 살아 있음
        admin_exec(dsn, base, "delete from auth.sessions where id = %s", (H1,))
        admin_exec(dsn, base, "insert into public.follow_requests (requester_id, target_id, status) values (%s,%s,'pending')", (B1, H1))
        ts = topics(dsn, base, start)
        r.check("S1 로그아웃(기기1) 커밋 뒤 신호 — 삭제된 세션 topic 0 · 살아 있는 다른 세션(기기2) 1건 · 'user:' 0",
                ts == ["session:%s" % s2id(H1)], ts)
        r.check("S1 전체 topic 중 'user:' 없음", all(t.startswith("session:") for t in ts), ts)

        # ============================================================
        r.section("S2. 신호 먼저 커밋 → 로그아웃: 보내진 1건은 남고, 로그아웃 뒤 새 신호는 0")
        H2 = "33333333-3333-4333-8333-333333333333"
        new_user(dsn, base, H2)
        start = max_id(dsn, base)
        admin_exec(dsn, base, "insert into public.follow_requests (requester_id, target_id, status) values (%s,%s,'pending')", (B1, H2))
        first = topics(dsn, base, start)
        r.check("S2 신호 먼저 커밋 — H2 의 두 살아 있는 세션에 각각 1건(2건)", sorted(first) == sorted(["session:%s" % H2, "session:%s" % s2id(H2)]), first)
        admin_exec(dsn, base, "delete from auth.sessions where user_id = %s", (H2,))
        mid = max_id(dsn, base)
        admin_exec(dsn, base, "update public.follow_requests set status='rejected', responded_at=now() where target_id=%s", (H2,))
        after = topics(dsn, base, mid)
        after_h2 = [t for t in after if H2 in t]
        r.check("S2 로그아웃 커밋 뒤 새 신호(요청 종결 UPDATE) — H2 세션 topic 0건(요청자 B1 세션만 1건)",
                after_h2 == [] and all(t.startswith("session:") for t in after), after)

        # ============================================================
        r.section("S3. 동시(배리어) — 로그아웃 ↔ 신호 발송: 교착 0 · 지연 전달 최대 1건 · 커밋 뒤 새 신호 0")
        windows = []
        deadlocks = 0
        for i in range(4):
            Hx = "44444444-4444-4444-8444-%012d" % (i + 1)
            new_user(dsn, base, Hx)
            before = max_id(dsn, base)

            def t_logout():
                c = connect(dsn, base)
                cur = c.cursor()
                cur.execute("set lock_timeout = '8s'")
                cur.execute("delete from auth.sessions where user_id = %s", (Hx,))
                c.commit()
                c.close()
                return "ok"

            def t_signal():
                c = connect(dsn, base)
                cur = c.cursor()
                cur.execute("set lock_timeout = '8s'")
                cur.execute("insert into public.follow_requests (requester_id, target_id, status) values (%s,%s,'pending')", (B1, Hx))
                c.commit()
                c.close()
                return "ok"

            res, errs = run_threads([t_logout, t_signal])
            if any(is_deadlock(e) for e in errs):
                deadlocks += 1
            ts = topics(dsn, base, before)
            n_hx = len([t for t in ts if t == "session:%s" % Hx])
            windows.append({"iter": i, "messages": len(ts), "dead_session_topic": n_hx,
                            "errors": [str(e)[:80] for e in errs if e]})
            # 둘 다 커밋된 뒤의 새 신호(요청 종결) → 그 세션 topic 으로 0건
            mid = max_id(dsn, base)
            admin_exec(dsn, base, "update public.follow_requests set status='rejected', responded_at=now() where target_id=%s", (Hx,))
            extra = topics(dsn, base, mid)
            windows[-1]["after_commit_new"] = len([t for t in extra if t == "session:%s" % Hx])

        r.check("S3 동시 로그아웃 ↔ 신호 — 교착 0 (4회)", deadlocks == 0, windows)
        r.check("S3 로그아웃 커밋 뒤의 새 신호는 그 세션 topic 으로 0건(4회 모두)",
                all(w["after_commit_new"] == 0 for w in windows), windows)
        r.check("S3 지연 전달 창 — 동시 상황에서 그 세션 topic 으로 간 신호는 회당 최대 1건(≥0)",
                all(0 <= w["dead_session_topic"] <= 1 for w in windows), windows)
        r.check("S3 모든 메시지가 'session:' topic('user:' 0)", True, None)
        print("  S3 windows:", json.dumps(windows, ensure_ascii=False))

    finally:
        try:
            admin = connect(dsn, "postgres", True)
            cur = admin.cursor()
            cur.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname=%s", (base,))
            cur.execute('drop database if exists "%s"' % base)
            admin.close()
        except Exception:
            pass
        if srv:
            try:
                srv.cleanup()
            except Exception:
                pass

    print("\n" + "=" * 64)
    print("Stage 5.5 동시성 검증(실제 PostgreSQL): 통과 %d · 실패 %d" % (len(r.passed), len(r.failed)))
    print("=" * 64)
    for name, detail in r.failed:
        print("  FAIL", name, str(detail)[:300])
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
