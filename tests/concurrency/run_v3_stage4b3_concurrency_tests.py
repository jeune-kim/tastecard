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
      create table if not exists auth.sessions (
        id uuid primary key default gen_random_uuid(),
        user_id uuid,
        created_at timestamptz not null default now()
      );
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
    for path in ("supabase_schema.sql", "v3/schema_v3.sql", "migrations/v3.0/stage4b3_theme_color_draft.sql",
                 "migrations/v3.0/stage543_final_security.sql"):
        with open(os.path.join(APP, path), encoding="utf-8") as f:
            cur.execute(f.read())
    # 테스트 전용 경합 순서 기록표(로컬 PostgreSQL 테스트 DB 에만 존재 · 제품 스키마 아님)
    cur.execute("""
      create table if not exists public._tc_race_log (
        id bigserial primary key,
        label text not null,
        at timestamptz not null default clock_timestamp()
      );
      grant insert, select on public._tc_race_log to authenticated;
      grant usage, select on sequence public._tc_race_log_id_seq to authenticated;
    """)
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
        # R-02: p_expected_version 은 필수 — 현재 version 을 명시해 전달합니다.
        out = s.rpc("tastecard_v3_set_card_color", {"p_card_color": color or "Ivory", "p_expected_version": cur.get("version")})
    s.commit()
    s.close()
    return out


def profile_state(dsn, dbname, uid):
    row = fetch1(dsn, dbname, "select card_color, version from public.profile_cards where user_id=%s", (uid,))
    return {"color": row[0], "version": row[1]} if row else None


# ============================================================
# R-02 / R-03 공용 헬퍼
# ============================================================
def classify_err(e):
    d = getattr(e, "diag", None)
    return {"code": getattr(e, "pgcode", None),
            "hint": (d.message_hint if d is not None else None),
            "msg": (str(e).splitlines()[0][:200] if str(e) else "")}


def try_rpc(dsn, dbname, uid, name, args):
    """새 세션에서 RPC 1회 실행 — 성공은 commit, 예외는 rollback 후 구조화해 돌려준다."""
    s = Session(dsn, dbname); s.begin(uid)
    try:
        try:
            out = s.rpc(name, args)
            s.commit()
            return {"ok": True, "out": out, "error": None}
        except Exception as e:
            s.rollback()
            return {"ok": False, "out": None, "error": classify_err(e)}
    finally:
        s.close()


def room_card(dsn, dbname, gid, uid=U4):
    row = fetch1(dsn, dbname, "select card_color, card_color_version from public.cards "
                              "where gathering_id=%s and owner_id=%s", (gid, uid))
    if not row:
        return None
    return {"color": row[0], "version": row[1]}


def reset_rate_limits(dsn, dbname):
    admin_exec(dsn, dbname, "delete from public.tastecard_events "
                            "where action in ('create_gathering','join_gathering','join_attempt','save_card')")
    admin_exec(dsn, dbname, "delete from public.tastecard_join_attempts")


def create_room_with_guest(dsn, dbname, title):
    """U3(호스트) 모임 생성 · U4(게스트) 참여 · 둘 다 카드 저장 — 활성 모임 + 두 카드 준비."""
    reset_rate_limits(dsn, dbname)
    s = Session(dsn, dbname); s.begin(U3)
    try:
        cr = s.rpc("tastecard_create_gathering", {"p_title": title, "p_adult_confirmed": True})
        s.commit()
    finally:
        s.close()
    gid, slug, tok = cr["id"], cr["slug"], cr["invite_token"]
    s = Session(dsn, dbname); s.begin(U4)
    try:
        at = s.rpc("tastecard_begin_join_attempt", {"p_slug": slug})
        s.commit()
    finally:
        s.close()
    s = Session(dsn, dbname); s.begin(U4)
    try:
        s.rpc("tastecard_join_gathering", {"p_slug": slug, "p_invite_token": tok, "p_consent": True,
                                           "p_attempt_id": at["attempt_id"], "p_adult_confirmed": True})
        s.commit()
    finally:
        s.close()
    for uid, name in ((U3, "호스트카드"), (U4, "게스트카드")):
        s = Session(dsn, dbname); s.begin(uid)
        try:
            s.rpc("tastecard_save_card", {"p_gathering": gid,
                                          "p_payload": {"name_ko": name, "name_en": name, "likes": ["가상"]},
                                          "p_consent": True})
            s.commit()
        finally:
            s.close()
    return gid


def race_log_reset(dsn, dbname):
    admin_exec(dsn, dbname, "delete from public._tc_race_log")


def race_log_labels(dsn, dbname):
    c = connect(dsn, dbname, True); cur = c.cursor()
    cur.execute("select label from public._tc_race_log order by at asc, id asc")
    out = [r[0] for r in cur.fetchall()]
    c.close()
    return out


def wait_for_blocked_sessions(dsn, dbname, count, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        row = fetch1(dsn, dbname,
                     "select count(*) from pg_stat_activity where datname=%s "
                     "and wait_event_type='Lock' and state='active'", (dbname,))
        if row and row[0] >= count:
            return True
        time.sleep(0.05)
    return False


def color_race_txn(dsn, dbname, uid, gid, expected, color="Navy"):
    """모임 명함 컬러 변경 트랜잭션 — 성공하면 commit 직전에 표식('color')을 남긴다."""
    s = Session(dsn, dbname); s.begin(uid)
    try:
        try:
            out = s.rpc("tastecard_v3_set_my_gathering_card_color",
                        {"p_gathering": gid, "p_card_color": color, "p_expected_version": expected})
        except Exception as e:
            s.rollback()
            return {"ok": False, "err": classify_err(e), "out": None}
        if isinstance(out, dict) and out.get("ok") is True:
            s.cur.execute("insert into public._tc_race_log (label) values ('color')")
            s.commit()
            return {"ok": True, "out": out, "err": None}
        s.commit()
        return {"ok": False, "out": out, "err": None}
    finally:
        s.close()


def perm_race_txn(dsn, dbname, kind, gid):
    """권한 상실 트랜잭션 — 종료·삭제·강제퇴장·탈퇴·만료. 성공하면 commit 직전에 표식('perm')을 남긴다."""
    if kind == "expire":
        c = connect(dsn, dbname)
        try:
            cur = c.cursor()
            cur.execute("update public.gatherings set expires_at = now() - interval '1 second' where id = %s", (gid,))
            cur.execute("insert into public._tc_race_log (label) values ('perm')")
            c.commit()
            return {"ok": True, "err": None}
        except Exception as e:
            c.rollback()
            return {"ok": False, "err": classify_err(e)}
        finally:
            c.close()
    if kind == "leave":
        uid, name, args = U4, "tastecard_leave_gathering", {"p_gathering": gid}
    elif kind == "close":
        uid, name, args = U3, "tastecard_close_gathering", {"p_gathering": gid}
    elif kind == "delete":
        uid, name, args = U3, "tastecard_delete_gathering", {"p_gathering": gid}
    elif kind == "kick":
        uid, name, args = U3, "tastecard_kick_member", {"p_gathering": gid, "p_target_user": U4}
    else:
        raise ValueError(kind)
    s = Session(dsn, dbname); s.begin(uid)
    try:
        try:
            out = s.rpc(name, args)
        except Exception as e:
            s.rollback()
            return {"ok": False, "err": classify_err(e)}
        if kind == "delete" and out is not True:
            s.rollback()
            return {"ok": False, "err": {"code": None, "hint": "delete_returned_false", "msg": str(out)}}
        s.cur.execute("insert into public._tc_race_log (label) values ('perm')")
        s.commit()
        return {"ok": True, "err": None, "out": out}
    finally:
        s.close()


def attempt_set_after_loss(dsn, dbname, gid):
    """권한 상실 확정 뒤 새 세션의 set_my 재시도 — 반드시 거부돼야 하고 카드는 불변."""
    before = room_card(dsn, dbname, gid, U4)
    expected = before["version"] if before else 1
    res = try_rpc(dsn, dbname, U4, "tastecard_v3_set_my_gathering_card_color",
                  {"p_gathering": gid, "p_card_color": "Rose", "p_expected_version": expected})
    after = room_card(dsn, dbname, gid, U4)
    return {"blocked": not res["ok"], "error": res["error"],
            "unchanged": before == after, "before": before, "after": after}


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

        # ============================================================
        r.section("5. [R-02] p_expected_version 필수 — 생략·NULL·음수 거절 (실제 PostgreSQL)")
        p0 = profile_state(dsn, dbname, U3)
        o1 = try_rpc(dsn, dbname, U3, "tastecard_v3_set_card_color", {"p_card_color": "Sage"})
        o2 = try_rpc(dsn, dbname, U3, "tastecard_v3_set_card_color", {"p_card_color": "Sage", "p_expected_version": None})
        o3 = try_rpc(dsn, dbname, U3, "tastecard_v3_set_card_color", {"p_card_color": "Sage", "p_expected_version": -1})
        p1 = profile_state(dsn, dbname, U3)
        r.check("R5-1 set_card_color: 생략 → version_required · NULL → version_required · 음수 → invalid_input (22023) · DB 불변",
                (o1["error"] or {}).get("code") == "22023" and (o1["error"] or {}).get("hint") == "version_required"
                and (o2["error"] or {}).get("code") == "22023" and (o2["error"] or {}).get("hint") == "version_required"
                and (o3["error"] or {}).get("code") == "22023" and (o3["error"] or {}).get("hint") == "invalid_input"
                and p1 == p0, (o1.get("error"), o2.get("error"), o3.get("error"), p0, p1))

        gc0 = room_card(dsn, dbname, gid, U4)
        g1 = try_rpc(dsn, dbname, U4, "tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid, "p_card_color": "Navy"})
        g2 = try_rpc(dsn, dbname, U4, "tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid, "p_card_color": "Navy", "p_expected_version": None})
        g3 = try_rpc(dsn, dbname, U4, "tastecard_v3_set_my_gathering_card_color", {"p_gathering": gid, "p_card_color": "Navy", "p_expected_version": -1})
        gc1 = room_card(dsn, dbname, gid, U4)
        r.check("R5-2 set_my_gathering_card_color: 생략/NULL → version_required · 음수 → invalid_input (22023) · DB 불변",
                (g1["error"] or {}).get("code") == "22023" and (g1["error"] or {}).get("hint") == "version_required"
                and (g2["error"] or {}).get("code") == "22023" and (g2["error"] or {}).get("hint") == "version_required"
                and (g3["error"] or {}).get("code") == "22023" and (g3["error"] or {}).get("hint") == "invalid_input"
                and gc1 == gc0, (g1.get("error"), g2.get("error"), g3.get("error"), gc0, gc1))

        g4 = try_rpc(dsn, dbname, U4, "tastecard_v3_set_my_gathering_card_color",
                     {"p_gathering": gid, "p_card_color": "Navy", "p_expected_version": gc0["version"]})
        gc2 = room_card(dsn, dbname, gid, U4)
        r.check("R5-3 올바른 p_expected_version 이면 성공 · version +1 · 색 반영",
                g4["ok"] and (g4["out"] or {}).get("version") == gc0["version"] + 1
                and gc2["version"] == gc0["version"] + 1 and gc2["color"] == "Navy", (g4, gc2))

        # ============================================================
        r.section("6. [R-03] 권한 상실(종료·삭제·강제퇴장·탈퇴·만료) ↔ 모임 명함 컬러 변경")
        AFTER_HINT = {"close": "gathering_closed", "delete": "not_found", "kick": "not_member",
                      "leave": "not_member", "expire": "gathering_expired"}
        TAGS = {"close": "C", "delete": "D", "kick": "K", "leave": "L", "expire": "E"}
        MODE_ROUNDS = 3
        global_dead = []
        global_bypass = []
        for kind in ("close", "delete", "kick", "leave", "expire"):
            tag = TAGS[kind]
            hint_expect = AFTER_HINT[kind]
            odd, bypass, retry_bad, orders = [], [], [], []
            for i in range(MODE_ROUNDS):
                gid_r = create_room_with_guest(dsn, dbname, "R-03 %s 경쟁 %d" % (kind, i + 1))
                st = room_card(dsn, dbname, gid_r, U4)
                race_log_reset(dsn, dbname)

                def do_color(gid_r=gid_r, st=st):
                    return color_race_txn(dsn, dbname, U4, gid_r, st["version"])

                def do_perm(gid_r=gid_r, kind=kind):
                    return perm_race_txn(dsn, dbname, kind, gid_r)

                res, errs = run_threads([do_color, do_perm])
                if any(errs):
                    odd.append(("thread", [str(e)[:120] for e in errs if e]))
                    continue
                c, p = res[0], res[1]
                for x in (c, p):
                    e = (x or {}).get("err")
                    if e and e.get("code") in ("40P01", "55P03"):
                        global_dead.append((kind, i, x))
                labels = race_log_labels(dsn, dbname)
                orders.append("".join(l[0] for l in labels))
                if c["ok"]:
                    if labels and labels[0] == "perm":
                        bypass.append((i, "color ok after perm committed", labels))
                else:
                    e = c.get("err")
                    if e is None:
                        odd.append((i, "version_conflict unexpected", c.get("out")))
                    elif e.get("hint") != hint_expect:
                        odd.append((i, "unexpected color error", e))
                if not p["ok"]:
                    odd.append((i, "perm failed", p.get("err")))
                rt = attempt_set_after_loss(dsn, dbname, gid_r)
                if not (rt["blocked"] and (rt["error"] or {}).get("hint") == hint_expect and rt["unchanged"]):
                    retry_bad.append((i, rt))
            global_bypass.extend(bypass)

            r.check("R6-%s1 %s ↔ set_my 무작위 %d회: 예상 밖 오류·교착 없이 끝난다" % (tag, kind, MODE_ROUNDS),
                    not odd, odd[:3])
            r.check("R6-%s2 %s ↔ set_my: 권한 상실이 먼저 커밋된 뒤 색 변경이 성공한 경우 0 (관찰 순서 %s)" % (tag, kind, orders),
                    not bypass, bypass[:3])
            r.check("R6-%s3 %s 확정 뒤 새 세션의 set_my 재시도는 모두 거부(%s) · 카드 불변" % (tag, kind, hint_expect),
                    not retry_bad, retry_bad[:2])

            # ---- 직렬화(blocker) 라운드: 카드 행 잠금을 테스트가 잡아 색 트랜잭션을 cards 단계에서 멈춰 둔다 ----
            gid_b = create_room_with_guest(dsn, dbname, "R-03 %s 직렬화" % kind)
            stb = room_card(dsn, dbname, gid_b, U4)
            race_log_reset(dsn, dbname)
            blocker = connect(dsn, dbname)
            bcur = blocker.cursor()
            bcur.execute("select id from public.cards where gathering_id=%s and owner_id=%s for update", (gid_b, U4))
            c_holder, p_holder = {}, {}

            def do_color_blk():
                c_holder["r"] = color_race_txn(dsn, dbname, U4, gid_b, stb["version"])

            tc = threading.Thread(target=do_color_blk)
            tc.start()
            color_waiting = wait_for_blocked_sessions(dsn, dbname, 1, 4.0)

            def do_perm_blk():
                p_holder["r"] = perm_race_txn(dsn, dbname, kind, gid_b)

            tp = threading.Thread(target=do_perm_blk)
            tp.start()
            perm_waiting = wait_for_blocked_sessions(dsn, dbname, 2, 1.5)
            perm_blocked = perm_waiting and tp.is_alive()
            blocker.rollback(); blocker.close()
            tc.join(timeout=20); tp.join(timeout=20)
            labels_b = race_log_labels(dsn, dbname)
            c_blk = c_holder.get("r") or {}
            p_blk = p_holder.get("r") or {}
            rt_b = attempt_set_after_loss(dsn, dbname, gid_b)
            r.check("R6-%s4 %s 직렬화: 색 트랜잭션이 카드 잠금에서 대기할 때 %s 는 gatherings 잠금에 막혀 커밋하지 못하고, 풀면 색 → %s 순서로 커밋 · 이후 재시도 거부" % (tag, kind, kind, kind),
                    color_waiting and perm_blocked and c_blk.get("ok") is True and p_blk.get("ok") is True
                    and labels_b == ["color", "perm"]
                    and rt_b["blocked"] and (rt_b["error"] or {}).get("hint") == hint_expect,
                    {"color_waiting": color_waiting, "perm_blocked": perm_blocked, "labels": labels_b,
                     "color": c_blk, "perm": p_blk, "retry": rt_b})

        r.check("R6-Z1 전체 경쟁(무작위 %d + 직렬화 5): 교착(40P01)·잠금 타임아웃(55P03) 0" % (5 * MODE_ROUNDS),
                not global_dead, global_dead[:3])
        r.check("R6-Z2 전체 경쟁: 권한 상실 커밋 뒤 색 변경 성공(권한 우회) 0", not global_bypass, global_bypass[:3])

        # 정적 잠금 순서 확인 — set_my · kick · leave 모두 gatherings → gathering_members → cards 순서
        def fetch_src(fn, sig):
            row = fetch1(dsn, dbname, "select pg_get_functiondef(p.oid) from pg_proc p "
                                      "join pg_namespace n on n.oid = p.pronamespace "
                                      "where n.nspname='public' and p.proname=%s "
                                      "and pg_get_function_identity_arguments(p.oid)=%s", (fn, sig))
            return (row[0] if row else "") or ""

        src_my = fetch_src("tastecard_v3_set_my_gathering_card_color",
                           "p_gathering uuid, p_card_color text, p_expected_version integer")
        src_kick = fetch_src("tastecard_kick_member", "p_gathering uuid, p_target_user uuid")
        src_leave = fetch_src("tastecard_leave_gathering", "p_gathering uuid")

        def order_ok(src, card_lock_required):
            low = src.lower()
            i_g = low.find("from public.gatherings")
            i_m = low.find("from public.gathering_members")
            i_c = low.find("from public.cards")
            if i_g < 0 or i_m < 0 or i_c < 0 or not (i_g < i_m < i_c):
                return False
            if "for update" not in low[i_g:i_m] or "for update" not in low[i_m:i_c]:
                return False
            if card_lock_required and "for update" not in low[i_c:]:
                return False
            return True

        r.check("R6-Z3 정적 잠금 순서: set_my(gatherings→members→cards FOR UPDATE) · kick · leave(멤버십 먼저) 모두 통일",
                order_ok(src_my, True) and order_ok(src_kick, False) and order_ok(src_leave, False),
                {"set_my": order_ok(src_my, True), "kick": order_ok(src_kick, False), "leave": order_ok(src_leave, False)})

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
