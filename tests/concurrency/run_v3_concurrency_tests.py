#!/usr/bin/env python3
"""TasteCard v3.0 Stage 3 — 실제 PostgreSQL 다중 세션 경쟁 조건 검증.

PGlite(단일 연결)로는 재현할 수 없는 **행 잠금 경쟁**을 실제 PostgreSQL 서버
(psycopg2 다중 연결)로 검증합니다. v2.4 베이스라인(`supabase_schema.sql`) 위에
`v3/schema_v3.sql` 을 적용한 DB 에서 다음을 동시 실행합니다.

  1. Unfollow / Remove follower(Archive 생성) ↔ Block
  2. Archive 생성 ↔ Archive 보존 동의 철회(set_archive_consent(false)) · 명함 삭제
  3. Block 도중 / 해제 직후 Archive 재·신규 생성 시도

실행:
    TASTECARD_PG_DSN="host=... user=... dbname=postgres" python3 tests/concurrency/run_v3_concurrency_tests.py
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

U1 = "11111111-1111-4111-8111-111111111111"   # 가상테스터A
U2 = "22222222-2222-4222-8222-222222222222"   # 가상테스터B (보존 동의자)
U3 = "33333333-3333-4333-8333-333333333333"   # 상대 3
U4 = "44444444-4444-4444-8444-444444444444"   # 상대 4
U5 = "55555555-5555-4555-8555-555555555555"   # 탈퇴 경쟁 — 보관하는 사람
U6 = "66666666-6666-4666-8666-666666666666"   # 탈퇴 경쟁 — 명함 주인

EMAILS = {
    U1: "u1@example.com", U2: "u2@example.com", U3: "u3@example.com",
    U4: "u4@example.com", U5: "u5@example.com", U6: "u6@example.com",
}
HANDLES = {U1: "tester_a_c", U2: "tester_b_c", U3: "third_c", U4: "fourth_c", U5: "five_c", U6: "six_c"}

CARD = {
    "nameKo": "가상테스터A", "nameEn": "Tester A", "likes": ["프렌치"], "avoids": ["고수"],
    "notes": ["조용한 자리"], "into": ["골프"], "regions": ["강남·서초"],
    "drinkPrefs": ["와인"], "noAlcohol": False, "role": "기획", "theme": "ivory",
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
    data = os.environ.get("TASTECARD_PG_DATA") or tempfile.mkdtemp(prefix="tastecard-v3-pg-")
    srv = pgserver.get_server(data)
    return srv.get_uri(), srv


def connect(dsn, dbname=None, autocommit=False):
    kw = {"dbname": dbname} if dbname else {}
    c = psycopg2.connect(dsn, **kw)
    c.autocommit = autocommit
    return c


def make_db(dsn):
    base = "tastecard_v3_conc_%d" % os.getpid()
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
    with open(os.path.join(APP, "supabase_schema.sql"), encoding="utf-8") as f:
        cur.execute(f.read())
    with open(os.path.join(APP, "v3", "schema_v3.sql"), encoding="utf-8") as f:
        cur.execute(f.read())
    c.close()
    return base


class Session:
    """독립 연결 = 독립 세션. 트랜잭션마다 JWT claims 와 역할을 설정합니다."""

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
        except Exception as e:
            errors[i] = e

    ts = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=25)
    return results, errors


# ------------------------------------------------------------
# 준비 도우미
# ------------------------------------------------------------
def create_profiles(dsn, dbname):
    admin = connect(dsn, dbname, True)
    cur = admin.cursor()
    for uid, email in EMAILS.items():
        cur.execute("insert into auth.users (id, email, is_anonymous, created_at) values (%s,%s,false,now()) "
                    "on conflict (id) do nothing", (uid, email))
    admin.close()
    for uid, h in HANDLES.items():
        s = Session(dsn, dbname)
        s.begin(uid)
        s.rpc("tastecard_v3_save_profile_card", {
            "p_card": CARD, "p_expected_version": 0, "p_adult_confirmed": True, "p_handle": h,
        })
        s.commit()
        s.close()


def consent_version(dsn, dbname, uid):
    s = Session(dsn, dbname)
    s.begin(uid)
    st = s.rpc("tastecard_v3_archive_consent_state")
    s.commit()
    s.close()
    return (st or {}).get("policyVersion") or "2026-12-v3.0"


def set_consent(dsn, dbname, uid, allow):
    s = Session(dsn, dbname)
    s.begin(uid)
    out = s.rpc("tastecard_v3_set_archive_consent",
                {"p_allow": bool(allow), "p_policy_version": consent_version(dsn, dbname, uid) if allow else None})
    s.commit()
    s.close()
    return out


def add_follow(dsn, dbname, follower, followee):
    """동시성 반복용 관계 준비 — follows 행을 직접 넣습니다(요청 rate limit 우회)."""
    admin_exec(dsn, dbname, "insert into public.follows (follower_id, followee_id) values (%s, %s) "
                            "on conflict do nothing", (follower, followee))


def reset_pair(dsn, dbname, a, b):
    admin_exec(dsn, dbname, """
        delete from public.archive_entries where (owner_id=%s and subject_id=%s) or (owner_id=%s and subject_id=%s);
        delete from public.follows where (follower_id=%s and followee_id=%s) or (follower_id=%s and followee_id=%s);
        delete from public.blocks where (blocker_id=%s and blocked_id=%s) or (blocker_id=%s and blocked_id=%s);
    """, (a, b, b, a, a, b, b, a, a, b, b, a))


def archive_row(dsn, dbname, owner, subject):
    row = fetch1(dsn, dbname, """
        select card_status, (card is not null) as has_card, handle, name_ko
          from public.archive_entries where owner_id=%s and subject_id=%s
    """, (owner, subject))
    if not row:
        return None
    return {"card_status": row[0], "has_card": row[1], "handle": row[2], "name_ko": row[3]}


def state(dsn, dbname, a, b):
    return {
        "blocks": fetch1(dsn, dbname, "select count(*) from public.blocks where (blocker_id=%s and blocked_id=%s) "
                                       "or (blocker_id=%s and blocked_id=%s)", (a, b, b, a))[0],
        "follows": fetch1(dsn, dbname, "select count(*) from public.follows where (follower_id=%s and followee_id=%s) "
                                       "or (follower_id=%s and followee_id=%s)", (a, b, b, a))[0],
        "archives": fetch1(dsn, dbname, "select count(*) from public.archive_entries "
                                        "where (owner_id=%s and subject_id=%s) or (owner_id=%s and subject_id=%s)",
                           (a, b, b, a))[0],
        "consent": fetch1(dsn, dbname, "select allow_archive from public.archive_consents where user_id=%s", (b,)),
    }


# ------------------------------------------------------------
# Stage 4A.2 — 모임 내 차단 동시성 준비
# ------------------------------------------------------------
G42C = "b4000000-0000-4000-8000-000000000042"
G42C_USERS = (U1, U2, U3)


def reset_blocks(dsn, dbname, users=G42C_USERS):
    admin_exec(dsn, dbname,
               "delete from public.blocks where blocker_id = any(%s::uuid[]) or blocked_id = any(%s::uuid[])",
               (list(users), list(users)))


def prepare_gathering_cards(dsn, dbname, gid=G42C, slug="s42conc", users=G42C_USERS):
    """모임 1개 · 멤버 3명(모두 기본/연락처/알레르기 공유 동의) · 카드 3장 + 민감정보 3쌍."""
    admin = connect(dsn, dbname, True)
    cur = admin.cursor()
    cur.execute("""
        insert into public.gatherings (id, slug, title, owner_id, status, expires_at)
        values (%s, %s, 'Stage42 동시성 모임', %s, 'active', now() + interval '30 days')
        on conflict (id) do update set status = 'active', expires_at = excluded.expires_at
    """, (gid, slug, users[0]))
    for i, u in enumerate(users):
        cur.execute("""
            insert into public.gathering_members
              (gathering_id, user_id, role, consent_shared, consent_contact,
               allergy_collect_consent, allergy_share_consent, adult_confirmed, consented_at, joined_at)
            values (%s, %s, %s, true, true, true, true, true, now(), now())
            on conflict (gathering_id, user_id) do update
              set consent_shared = true, consent_contact = true,
                  allergy_collect_consent = true, allergy_share_consent = true
        """, (gid, u, 'host' if i == 0 else 'guest'))
        cur.execute("""
            insert into public.cards (gathering_id, owner_id, name_ko, name_en, likes, avoids, role)
            values (%s, %s, %s, %s, %s, %s, '기획')
            on conflict (gathering_id, owner_id) do update set name_ko = excluded.name_ko
        """, (gid, u, f"동시성{i + 1}", f"Conc{i + 1}", [f"비밀메뉴{i + 1}"], [f"고수{i + 1}"]))
        cur.execute("""
            insert into public.card_contact (card_id, gathering_id, owner_id, contact)
            select id, gathering_id, owner_id, %s from public.cards
             where gathering_id = %s and owner_id = %s
            on conflict (card_id) do update set contact = excluded.contact
        """, (f"010-4300-000{i + 1}", gid, u))
        cur.execute("""
            insert into public.card_allergy (card_id, gathering_id, owner_id, allergies, allergy_none)
            select id, gathering_id, owner_id, %s, false from public.cards
             where gathering_id = %s and owner_id = %s
            on conflict (card_id) do update set allergies = excluded.allergies, allergy_none = false
        """, ([f"알레르기{i + 1}"], gid, u))
    cur.execute("delete from public.blocks where blocker_id = any(%s::uuid[]) or blocked_id = any(%s::uuid[])",
                (list(users), list(users)))
    admin.commit()
    admin.close()


def visible_owners(s, gid=G42C):
    """authenticated 세션에서 RLS 를 통과해 보이는 모임 카드 주인 목록"""
    s.cur.execute("select owner_id::text from public.cards where gathering_id=%s order by owner_id::text", (gid,))
    return [r[0] for r in s.cur.fetchall()]


def list_owners(dsn, dbname, uid, gid=G42C):
    s = Session(dsn, dbname)
    s.begin(uid)
    owners = visible_owners(s, gid)
    gl = s.rpc("tastecard_v3_list_gatherings", {})
    s.commit()
    s.close()
    item = next((x for x in ((gl or {}).get("items") or []) if x.get("id") == gid), None)
    return owners, item



def main():
    r = Runner()
    dsn, srv = start_server()
    dbname = make_db(dsn)
    try:
        create_profiles(dsn, dbname)
        n = fetch1(dsn, dbname, "select count(*) from public.profile_cards")[0]
        print(f"setup: 프로필 {n}장 (v2.4 + v3 Stage 3 스키마 적용)")

        # ============================================================
        r.section("1. Unfollow / Remove follower(Archive 생성) ↔ Block")
        # (1a) Unfollow 가 먼저 잠그고 Archive 를 만든 뒤 커밋 직전 → Block 이 기다렸다가 삭제
        reset_pair(dsn, dbname, U1, U2)
        set_consent(dsn, dbname, U2, True)
        add_follow(dsn, dbname, U1, U2)
        ev = threading.Event()
        out = {}

        def unfollow_first():
            s = Session(dsn, dbname)
            s.begin(U1)
            out["unfollow"] = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
            ev.set()
            time.sleep(0.5)
            s.commit()
            s.close()
            return "ok"

        def block_after():
            ev.wait(10)
            s = Session(dsn, dbname)
            s.begin(U2)
            t0 = time.time()
            out["block"] = s.rpc("tastecard_v3_block_user", {"p_target": U1})
            out["block_wait"] = time.time() - t0
            s.commit()
            s.close()
            return "ok"

        res, errs = run_threads([unfollow_first, block_after])
        st = state(dsn, dbname, U1, U2)
        r.check("1a. 두 세션 모두 오류 없이 끝난다(unfollow→block)",
                not any(errs), [str(e) for e in errs if e])
        r.check("1a. unfollow 가 Archive 를 만들었다(archived='preserved')",
                (out.get("unfollow") or {}).get("archived") == "preserved", out.get("unfollow"))
        r.check("1a. block 이 쌍 잠금을 기다렸다(0.3초 이상)", out.get("block_wait", 0) >= 0.3,
                round(out.get("block_wait", 0), 3))
        r.check("1a. block 응답이 상대 Archive 1건을 지웠다고 보고한다(removedArchives=1)",
                (out.get("block") or {}).get("removedArchives") == 1, out.get("block"))
        r.check("1a. 최종 상태: 차단 1 · Archive 0 · 팔로우 0 (공존 불가)",
                st["blocks"] == 1 and st["archives"] == 0 and st["follows"] == 0, st)

        # (1b) Block 이 먼저 잠그고 커밋 직전 → Unfollow 가 기다렸다가 관계 없음으로 끝남
        reset_pair(dsn, dbname, U1, U2)
        add_follow(dsn, dbname, U1, U2)
        ev = threading.Event()
        out = {}

        def block_first():
            s = Session(dsn, dbname)
            s.begin(U2)
            out["block"] = s.rpc("tastecard_v3_block_user", {"p_target": U1})
            ev.set()
            time.sleep(0.5)
            s.commit()
            s.close()
            return "ok"

        def unfollow_after():
            ev.wait(10)
            s = Session(dsn, dbname)
            s.begin(U1)
            t0 = time.time()
            out["unfollow"] = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
            out["unfollow_wait"] = time.time() - t0
            s.commit()
            s.close()
            return "ok"

        res, errs = run_threads([block_first, unfollow_after])
        st = state(dsn, dbname, U1, U2)
        r.check("1b. 두 세션 모두 오류 없이 끝난다(block→unfollow)",
                not any(errs), [str(e) for e in errs if e])
        r.check("1b. block 이 양방향 팔로우 1건을 끝냈다(endedFollows=1)",
                (out.get("block") or {}).get("endedFollows") == 1, out.get("block"))
        r.check("1b. unfollow 가 쌍 잠금을 기다렸다(0.3초 이상)", out.get("unfollow_wait", 0) >= 0.3,
                round(out.get("unfollow_wait", 0), 3))
        r.check("1b. unfollow 는 관계가 이미 없어 Archive 를 만들지 않는다(removed=false, archived='skipped')",
                (out.get("unfollow") or {}).get("removed") is False
                and (out.get("unfollow") or {}).get("archived") == "skipped", out.get("unfollow"))
        r.check("1b. 최종 상태: 차단 1 · Archive 0 · 팔로우 0",
                st["blocks"] == 1 and st["archives"] == 0 and st["follows"] == 0, st)

        # (1c) 동시 출발 반복(장벽) — 20회
        rounds = 20
        violations = 0
        err_count = 0
        deadlocks = 0
        archived_true = 0
        archived_skip = 0
        waits = []
        for i in range(rounds):
            reset_pair(dsn, dbname, U1, U2)
            set_consent(dsn, dbname, U2, True)
            add_follow(dsn, dbname, U1, U2)
            box = {}

            def f_unfollow():
                s = Session(dsn, dbname)
                s.begin(U1)
                try:
                    box["u"] = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
                    s.commit()
                except Exception as e:
                    box["u_err"] = plain_err(e)
                    s.rollback()
                s.close()

            def f_block():
                s = Session(dsn, dbname)
                s.begin(U2)
                t0 = time.time()
                try:
                    box["b"] = s.rpc("tastecard_v3_block_user", {"p_target": U1})
                    box["b_wait"] = time.time() - t0
                    s.commit()
                except Exception as e:
                    box["b_err"] = plain_err(e)
                    s.rollback()
                s.close()

            run_threads([f_unfollow, f_block])
            if box.get("u_err") or box.get("b_err"):
                err_count += 1
            for e in (box.get("u_err"), box.get("b_err")):
                if e and "deadlock" in e.get("message", "").lower():
                    deadlocks += 1
            if box.get("b_wait") is not None:
                waits.append(box["b_wait"])
            if (box.get("u") or {}).get("archived") == "preserved":
                archived_true += 1
            elif (box.get("u") or {}).get("archived") == "skipped":
                archived_skip += 1
            st = state(dsn, dbname, U1, U2)
            if st["blocks"] == 1 and st["archives"] > 0:
                violations += 1
            if st["blocks"] != 1 or st["archives"] != 0 or st["follows"] != 0:
                violations += 1
        r.check(f"1c. Unfollow ↔ Block 동시 {rounds}회: 차단·Archive 공존 위반 0회 (실제 {violations}회)",
                violations == 0, {"violations": violations, "archived_true": archived_true,
                                  "archived_skip": archived_skip, "errors": err_count, "deadlocks": deadlocks})
        r.check(f"1c. 동시 {rounds}회에서 오류·교착 0건 (오류 {err_count} · 교착 {deadlocks})",
                err_count == 0 and deadlocks == 0, {"errors": err_count, "deadlocks": deadlocks})
        r.check("1c. 두 순서가 모두 실제로 나왔다(한쪽이 먼저 잠금: preserved>0 & skipped>0)",
                archived_true > 0 and archived_skip > 0,
                {"unfollow_preserved": archived_true, "unfollow_skipped": archived_skip})
        if waits:
            print(f"        block 대기 시간: 최소 {min(waits):.3f}s · 최대 {max(waits):.3f}s · 평균 {sum(waits)/len(waits):.3f}s")

        # (1d) Remove follower ↔ Block — 10회 동시
        rounds2 = 10
        viol2 = 0
        err2 = 0
        rm_true = 0
        rm_skip = 0
        for i in range(rounds2):
            reset_pair(dsn, dbname, U1, U3)
            set_consent(dsn, dbname, U3, True)
            add_follow(dsn, dbname, U3, U1)          # U3 이 U1 의 팔로워
            box = {}

            def f_remove():
                s = Session(dsn, dbname)
                s.begin(U1)
                try:
                    box["r"] = s.rpc("tastecard_v3_remove_follower", {"p_follower": U3})
                    s.commit()
                except Exception as e:
                    box["err"] = plain_err(e)
                    s.rollback()
                s.close()

            def f_block2():
                s = Session(dsn, dbname)
                s.begin(U3)
                try:
                    box["b"] = s.rpc("tastecard_v3_block_user", {"p_target": U1})
                    s.commit()
                except Exception as e:
                    box["err"] = plain_err(e)
                    s.rollback()
                s.close()

            run_threads([f_remove, f_block2])
            if box.get("err"):
                err2 += 1
            if (box.get("r") or {}).get("archived") == "preserved":
                rm_true += 1
            elif (box.get("r") or {}).get("archived") == "skipped":
                rm_skip += 1
            st = state(dsn, dbname, U1, U3)
            if not (st["blocks"] == 1 and st["archives"] == 0 and st["follows"] == 0):
                viol2 += 1
        r.check(f"1d. Remove follower ↔ Block 동시 {rounds2}회: 위반 0회 (실제 {viol2}회) · 오류 {err2}건",
                viol2 == 0 and err2 == 0,
                {"violations": viol2, "errors": err2, "removed_preserved": rm_true, "removed_skipped": rm_skip})

        # ============================================================
        r.section("2. Archive 생성 ↔ 동의 철회 · 명함 삭제")
        # (2a) Unfollow 가 먼저 Archive 를 만들고 커밋 직전 → 철회가 기다렸다가 파기
        reset_pair(dsn, dbname, U1, U2)
        set_consent(dsn, dbname, U2, True)
        add_follow(dsn, dbname, U1, U2)
        ev = threading.Event()
        out = {}

        def unfollow_hold():
            s = Session(dsn, dbname)
            s.begin(U1)
            out["unfollow"] = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
            ev.set()
            time.sleep(0.5)
            s.commit()
            s.close()
            return "ok"

        def revoke_after():
            ev.wait(10)
            s = Session(dsn, dbname)
            s.begin(U2)
            t0 = time.time()
            out["revoke"] = s.rpc("tastecard_v3_set_archive_consent", {"p_allow": False})
            out["revoke_wait"] = time.time() - t0
            s.commit()
            s.close()
            return "ok"

        res, errs = run_threads([unfollow_hold, revoke_after])
        row = archive_row(dsn, dbname, U1, U2)
        consent = fetch1(dsn, dbname, "select allow_archive from public.archive_consents where user_id=%s", (U2,))
        r.check("2a. 두 세션 모두 오류 없이 끝난다(unfollow→철회)",
                not any(errs), [str(e) for e in errs if e])
        r.check("2a. 철회가 Unfollow 커밋을 기다렸다(0.3초 이상)", out.get("revoke_wait", 0) >= 0.3,
                round(out.get("revoke_wait", 0), 3))
        r.check("2a. 철회 응답이 방금 만들어진 스냅샷을 파기했다(purgedSnapshots>=1)",
                (out.get("revoke") or {}).get("purgedSnapshots", 0) >= 1, out.get("revoke"))
        r.check("2a. 최종 상태: 동의 false · 스냅샷 revoked(card=null) — 보존된 명함 값 0",
                consent and consent[0] is False and row is not None
                and row["card_status"] == "revoked" and row["has_card"] is False,
                {"consent": consent, "archive": row})

        # (2b) 철회가 먼저 커밋 직전 → Unfollow 가 기다렸다가 동의 없음으로 저장 안 함
        reset_pair(dsn, dbname, U1, U2)
        set_consent(dsn, dbname, U2, True)
        add_follow(dsn, dbname, U1, U2)
        ev = threading.Event()
        out = {}

        def revoke_hold():
            s = Session(dsn, dbname)
            s.begin(U2)
            out["revoke"] = s.rpc("tastecard_v3_set_archive_consent", {"p_allow": False})
            ev.set()
            time.sleep(0.5)
            s.commit()
            s.close()
            return "ok"

        def unfollow_after_revoke():
            ev.wait(10)
            s = Session(dsn, dbname)
            s.begin(U1)
            t0 = time.time()
            out["unfollow"] = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
            out["unfollow_wait"] = time.time() - t0
            s.commit()
            s.close()
            return "ok"

        res, errs = run_threads([revoke_hold, unfollow_after_revoke])
        row = archive_row(dsn, dbname, U1, U2)
        r.check("2b. 두 세션 모두 오류 없이 끝난다(철회→unfollow)",
                not any(errs), [str(e) for e in errs if e])
        r.check("2b. Unfollow 가 철회 커밋을 기다렸다(0.3초 이상)", out.get("unfollow_wait", 0) >= 0.3,
                round(out.get("unfollow_wait", 0), 3))
        r.check("2b. Unfollow 가 동의 없음을 보고 명함 값을 저장하지 않는다(not_consented, card=null)",
                (out.get("unfollow") or {}).get("archived") == "not_consented"
                and row is not None and row["card_status"] == "not_consented" and row["has_card"] is False,
                {"unfollow": out.get("unfollow"), "archive": row})
        r.check("2b. 최종 상태에 보존된 명함 값이 없다",
                row is not None and row["has_card"] is False and row["card_status"] != "preserved", row)

        # (2c) 동시 출발 반복(장벽) — 20회: 철회 상태인데 스냅샷 카드가 남는지
        rounds3 = 20
        leaks = 0
        err3 = 0
        deadlocks3 = 0
        final_revoked = 0
        final_not_consented = 0
        final_other = []
        for i in range(rounds3):
            reset_pair(dsn, dbname, U1, U2)
            set_consent(dsn, dbname, U2, True)
            add_follow(dsn, dbname, U1, U2)
            box = {}

            def f_unfollow3():
                s = Session(dsn, dbname)
                s.begin(U1)
                try:
                    box["u"] = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
                    s.commit()
                except Exception as e:
                    box["u_err"] = plain_err(e)
                    s.rollback()
                s.close()

            def f_revoke3():
                s = Session(dsn, dbname)
                s.begin(U2)
                try:
                    box["r"] = s.rpc("tastecard_v3_set_archive_consent", {"p_allow": False})
                    s.commit()
                except Exception as e:
                    box["r_err"] = plain_err(e)
                    s.rollback()
                s.close()

            run_threads([f_unfollow3, f_revoke3])
            if box.get("u_err") or box.get("r_err"):
                err3 += 1
            for e in (box.get("u_err"), box.get("r_err")):
                if e and "deadlock" in e.get("message", "").lower():
                    deadlocks3 += 1
            row = archive_row(dsn, dbname, U1, U2)
            consent = fetch1(dsn, dbname, "select allow_archive from public.archive_consents where user_id=%s", (U2,))
            if consent and consent[0] is False and row is not None and (row["has_card"] or row["card_status"] == "preserved"):
                leaks += 1
            if row is None:
                final_other.append("no_row")
            elif row["card_status"] == "revoked":
                final_revoked += 1
            elif row["card_status"] == "not_consented":
                final_not_consented += 1
            else:
                final_other.append(row)
        r.check(f"2c. Unfollow ↔ 동의 철회 동시 {rounds3}회: '철회됐는데 명함 보존' 위반 0회 (실제 {leaks}회)",
                leaks == 0, {"leaks": leaks, "revoked": final_revoked, "not_consented": final_not_consented,
                             "other": final_other[:3], "errors": err3, "deadlocks": deadlocks3})
        r.check(f"2c. 동시 {rounds3}회에서 오류·교착 0건", err3 == 0 and deadlocks3 == 0,
                {"errors": err3, "deadlocks": deadlocks3})
        print(f"        최종 상태 분포: revoked {final_revoked} · not_consented {final_not_consented} · 기타 {len(final_other)}")

        # (2d) 명함 삭제 ↔ Unfollow — 삭제된 명함 스냅샷이 남지 않는지
        reset_pair(dsn, dbname, U5, U6)
        set_consent(dsn, dbname, U6, True)
        add_follow(dsn, dbname, U5, U6)
        ev = threading.Event()
        out = {}

        def unfollow_hold2():
            s = Session(dsn, dbname)
            s.begin(U5)
            out["unfollow"] = s.rpc("tastecard_v3_unfollow", {"p_target": U6})
            ev.set()
            time.sleep(0.5)
            s.commit()
            s.close()
            return "ok"

        def delete_after():
            ev.wait(10)
            s = Session(dsn, dbname)
            s.begin(U6)
            t0 = time.time()
            out["delete"] = s.rpc("tastecard_v3_delete_my_profile", {"p_confirm": True})
            out["delete_wait"] = time.time() - t0
            s.commit()
            s.close()
            return "ok"

        res, errs = run_threads([unfollow_hold2, delete_after])
        row = archive_row(dsn, dbname, U5, U6)
        prof = fetch1(dsn, dbname, "select count(*) from public.profile_cards where user_id=%s", (U6,))
        cons = fetch1(dsn, dbname, "select count(*) from public.archive_consents where user_id=%s", (U6,))
        r.check("2d. 두 세션 모두 오류 없이 끝난다(unfollow→명함 삭제)",
                not any(errs), [str(e) for e in errs if e])
        r.check("2d. 명함 삭제가 Unfollow 커밋을 기다렸다(0.3초 이상)", out.get("delete_wait", 0) >= 0.3,
                round(out.get("delete_wait", 0), 3))
        r.check("2d. 삭제된 명함의 스냅샷이 남지 않는다(card=null · 카드 데이터 0)",
                row is not None and row["has_card"] is False and row["card_status"] == "purged",
                {"delete": out.get("delete"), "archive": row})
        r.check("2d. 명함·보존 동의 행이 삭제됐다",
                prof[0] == 0 and cons[0] == 0, {"profile_cards": prof[0], "archive_consents": cons[0]})

        # ============================================================
        r.section("3. Block 도중 / 해제 직후 Archive 재·신규 생성 시도")
        # (3a) Block 진행 중(미커밋) 상대(U2)가 Unfollow 로 Archive 생성 시도
        reset_pair(dsn, dbname, U1, U2)
        set_consent(dsn, dbname, U2, True)
        add_follow(dsn, dbname, U2, U1)          # U2 → U1 (block 이 지울 팔로우)
        ev = threading.Event()
        out = {}

        def block_hold():
            s = Session(dsn, dbname)
            s.begin(U1)
            out["block"] = s.rpc("tastecard_v3_block_user", {"p_target": U2})
            ev.set()
            time.sleep(0.5)
            s.commit()
            s.close()
            return "ok"

        def unfollow_during_block():
            ev.wait(10)
            s = Session(dsn, dbname)
            s.begin(U2)
            t0 = time.time()
            out["unfollow"] = s.rpc("tastecard_v3_unfollow", {"p_target": U1})
            out["unfollow_wait"] = time.time() - t0
            s.commit()
            s.close()
            return "ok"

        res, errs = run_threads([block_hold, unfollow_during_block])
        st = state(dsn, dbname, U1, U2)
        r.check("3a. 두 세션 모두 오류 없이 끝난다(차단 중 unfollow 시도)",
                not any(errs), [str(e) for e in errs if e])
        r.check("3a. 차단 중 Unfollow 는 잠금 뒤 관계 없음으로 끝난다(removed=false, archived='skipped')",
                out.get("unfollow_wait", 0) >= 0.3
                and (out.get("unfollow") or {}).get("removed") is False
                and (out.get("unfollow") or {}).get("archived") == "skipped",
                {"wait": round(out.get("unfollow_wait", 0), 3), "result": out.get("unfollow")})
        r.check("3a. 최종 상태: 차단 1 · Archive 0 (재생성 안 됨)",
                st["blocks"] == 1 and st["archives"] == 0, st)

        # (3b) Block 진행 중(미커밋) 최후 방어선(트리거) — 직접 INSERT 는 잠금 뒤 버려져야 함
        reset_pair(dsn, dbname, U1, U2)
        set_consent(dsn, dbname, U2, True)
        add_follow(dsn, dbname, U1, U2)
        ev = threading.Event()
        out = {}

        def block_hold2():
            s = Session(dsn, dbname)
            s.begin(U1)
            out["block"] = s.rpc("tastecard_v3_block_user", {"p_target": U2})
            ev.set()
            time.sleep(0.6)
            s.commit()
            s.close()
            return "ok"

        def owner_insert_during_block():
            ev.wait(10)
            time.sleep(0.15)
            c = connect(dsn, dbname)
            cur = c.cursor()
            t0 = time.time()
            try:
                cur.execute("insert into public.archive_entries (owner_id, subject_id, card_status, status) "
                            "values (%s, %s, 'preserved', 'archived')", (U1, U2))
                out["inserted"] = cur.rowcount
                out["insert_wait"] = time.time() - t0
                c.commit()
            except Exception as e:
                out["insert_err"] = plain_err(e)
                c.rollback()
            c.close()
            return "ok"

        res, errs = run_threads([block_hold2, owner_insert_during_block])
        st = state(dsn, dbname, U1, U2)
        r.check("3b. 차단 진행 중 직접 Archive INSERT 는 쌍 잠금을 기다린 뒤 트리거가 버린다(행 0)",
                out.get("inserted", None) == 0 and st["blocks"] == 1 and st["archives"] == 0,
                {"insert": {k: v for k, v in out.items() if k != "block"}, "state": st,
                 "errs": [str(e)[:120] for e in errs if e]})
        r.check("3b. 차단 진행 중 INSERT 가 기다린 시간이 측정된다(0.15초 이상)", out.get("insert_wait", 0) >= 0.15,
                round(out.get("insert_wait", 0), 3))

        # (3c) 차단 커밋 뒤 직접 INSERT → 트리거가 조용히 버림
        c = connect(dsn, dbname)
        cur = c.cursor()
        cur.execute("insert into public.archive_entries (owner_id, subject_id, card_status, status) "
                    "values (%s, %s, 'preserved', 'archived')", (U1, U2))
        dropped = cur.rowcount
        c.commit()
        c.close()
        st = state(dsn, dbname, U1, U2)
        r.check("3c. 차단 확정 뒤 직접 INSERT 도 버려진다(행 0 · 차단 1 · Archive 0)",
                dropped == 0 and st["blocks"] == 1 and st["archives"] == 0, {"rowcount": dropped, "state": st})

        # (3d) 해제 진행 중(미커밋) Archive INSERT 시도 — 해제가 커밋될 때까지 기다린 뒤에만 허용
        #      (해제 전에는 차단이 이기고, 해제가 끝난 뒤의 생성은 차단 관계가 아니므로 허용)
        reset_pair(dsn, dbname, U3, U4)
        set_consent(dsn, dbname, U4, True)
        add_follow(dsn, dbname, U3, U4)
        s = Session(dsn, dbname)
        s.begin(U3)
        s.rpc("tastecard_v3_block_user", {"p_target": U4})
        s.commit()
        s.close()
        ev = threading.Event()
        out = {}

        def unblock_hold():
            s = Session(dsn, dbname)
            s.begin(U3)
            out["unblock"] = s.rpc("tastecard_v3_unblock_user", {"p_target": U4})
            ev.set()
            time.sleep(0.5)
            s.commit()
            s.close()
            return "ok"

        def owner_insert_during_unblock():
            ev.wait(10)
            time.sleep(0.15)
            c = connect(dsn, dbname)
            cur = c.cursor()
            t0 = time.time()
            try:
                cur.execute("insert into public.archive_entries (owner_id, subject_id, card_status, status) "
                            "values (%s, %s, 'preserved', 'archived')", (U3, U4))
                out["inserted"] = cur.rowcount
                out["insert_wait"] = time.time() - t0
                c.commit()
            except Exception as e:
                out["insert_err"] = plain_err(e)
                c.rollback()
            c.close()
            return "ok"

        res, errs = run_threads([unblock_hold, owner_insert_during_unblock])
        st = state(dsn, dbname, U3, U4)
        r.check("3d. 해제 진행 중 Archive INSERT 는 해제 커밋을 기다린다(0.3초 이상)",
                out.get("insert_wait", 0) >= 0.3, round(out.get("insert_wait", 0), 3))
        r.check("3d. 해제가 끝난 뒤에만 행이 생긴다(차단 0 · 행 1, 차단·Archive 공존 없음)",
                st["blocks"] == 0 and st["archives"] == 1 and out.get("inserted") == 1,
                {"insert": out.get("inserted"), "state": st, "errs": [str(e)[:120] for e in errs if e]})
        r.check("3d. 해제 응답은 restored=false (자동 복구 없음)",
                (out.get("unblock") or {}).get("restored") is False, out.get("unblock"))
        # 정리 — 다음 절차는 U1/U2 쌍(3b·3c 에서 차단 상태)을 그대로 씁니다.
        admin_exec(dsn, dbname, "delete from public.archive_entries where owner_id=%s and subject_id=%s", (U3, U4))

        # (3e) 해제 직후 — Archive 조회·재생성 시도는 not_found/관계 없음, 새 관계 종료는 정상 보존
        s = Session(dsn, dbname)
        s.begin(U1)
        out3 = s.rpc("tastecard_v3_unblock_user", {"p_target": U2})
        s.commit()
        s.close()
        st0 = state(dsn, dbname, U1, U2)
        r.check("3e. 해제 직후 자동 복구 없음(restored=false · Archive 0 · 차단 0)",
                (out3 or {}).get("restored") is False and st0["blocks"] == 0 and st0["archives"] == 0,
                {"unblock": out3, "state": st0})
        s = Session(dsn, dbname)
        s.begin(U1)
        try:
            s.rpc("tastecard_v3_get_archive", {"p_subject": U2})
            get_archive = "returned"
        except Exception as e:
            get_archive = plain_err(e).get("hint", "error")
            s.rollback()
        s.close()
        s = Session(dsn, dbname)
        s.begin(U1)
        lst = s.rpc("tastecard_v3_list_archive", {})
        s.commit()
        s.close()
        s = Session(dsn, dbname)
        s.begin(U1)
        unf = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
        s.commit()
        s.close()
        r.check("3e. 해제 직후 Archive 상세는 not_found · 목록 0건 · unfollow 는 관계 없음",
                get_archive == "not_found" and (lst.get("total") or 0) == 0
                and unf.get("removed") is False and unf.get("archived") == "skipped",
                {"get_archive": get_archive, "list_total": lst.get("total"), "unfollow": unf})

        add_follow(dsn, dbname, U1, U2)
        s = Session(dsn, dbname)
        s.begin(U1)
        unf2 = s.rpc("tastecard_v3_unfollow", {"p_target": U2})
        s.commit()
        s.close()
        row = archive_row(dsn, dbname, U1, U2)
        r.check("3e. 해제 뒤 새로 맺은 관계를 끝내면 새 Archive 가 정상 생성(preserved)",
                unf2.get("archived") == "preserved" and row is not None
                and row["card_status"] == "preserved" and row["has_card"] is True,
                {"unfollow": unf2, "archive": row})

        # ============================================================
        r.section("4. 모임 조회 ↔ 차단 동시 실행 — 커밋 뒤 차단 상대 카드 비노출 · 멤버십·인원 유지 (Stage 4A.2)")
        prepare_gathering_cards(dsn, dbname)
        ow0, it0 = list_owners(dsn, dbname, U2)
        r.check("4-0. 차단 전 U2 는 모임 카드 3장 · memberCount=3",
                sorted(ow0) == sorted([U1, U2, U3]) and it0 is not None and it0.get("memberCount") == 3, (ow0, it0))

        # (4a) 차단 진행 중(미커밋) 조회 → 커밋 뒤 새 트랜잭션 조회에서만 제외
        reset_blocks(dsn, dbname)
        ev = threading.Event()
        out = {}

        def block_hold_gathering():
            s = Session(dsn, dbname)
            s.begin(U1)
            out["block"] = s.rpc("tastecard_v3_block_user", {"p_target": U2})
            ev.set()
            time.sleep(0.6)
            s.commit()
            s.close()
            return "ok"

        def read_during_then_after_block():
            ev.wait(10)
            s = Session(dsn, dbname)
            s.begin(U2)
            time.sleep(0.15)
            out["during"] = visible_owners(s)          # 차단 커밋 전 스냅샷
            s.commit()
            s.close()
            t0 = time.time()
            seen = None
            while time.time() - t0 < 8:                  # 차단 커밋 뒤 새 트랜잭션으로 다시 읽기
                s2 = Session(dsn, dbname)
                s2.begin(U2)
                seen = visible_owners(s2)
                s2.commit()
                s2.close()
                if len(seen) == 2:
                    break
                time.sleep(0.05)
            out["after"] = seen
            out["after_wait"] = time.time() - t0
            return "ok"

        res, errs = run_threads([block_hold_gathering, read_during_then_after_block])
        r.check("4a. 두 세션 모두 오류 없이 끝난다(차단 ↔ 모임 카드 조회)",
                not any(errs), [str(e)[:120] for e in errs if e])
        r.check("4a. 차단 커밋 전 스냅샷에서는 3장이 그대로 보인다(커밋 전 효력 없음)",
                sorted(out.get("during") or []) == sorted([U1, U2, U3]), out.get("during"))
        r.check("4a. ★ 차단 커밋 뒤 U2 의 새 조회는 상대(U1) 카드를 0행으로 본다(양방향 비노출)",
                sorted(out.get("after") or []) == sorted([U2, U3]), out.get("after"))
        r.check("4a. 차단 응답에 gatheringPolicy='hide_cards' · notified=false",
                (out.get("block") or {}).get("gatheringPolicy") == "hide_cards"
                and (out.get("block") or {}).get("notified") is False, out.get("block"))
        mem = fetch1(dsn, dbname, "select count(*) from public.gathering_members where gathering_id=%s", (G42C,))[0]
        cds = fetch1(dsn, dbname, "select count(*) from public.cards where gathering_id=%s", (G42C,))[0]
        ow_b2, it_b2 = list_owners(dsn, dbname, U2)
        ow_a2, it_a2 = list_owners(dsn, dbname, U1)
        r.check("4a. ★ 차단 커밋 뒤에도 멤버 3행·카드 3행 유지(자동 강제퇴장 없음)",
                mem == 3 and cds == 3, (mem, cds))
        r.check("4a. ★ 양쪽 모두 모임 목록에 남고 memberCount=3 (차단한 쪽·차단당한 쪽)",
                it_b2 is not None and it_b2.get("memberCount") == 3
                and it_a2 is not None and it_a2.get("memberCount") == 3, (it_a2, it_b2))
        r.check("4a. 차단한 쪽 U1 도 상대(U2) 카드만 빠진 2장을 본다",
                sorted(ow_a2) == sorted([U1, U3]) and sorted(ow_b2) == sorted([U2, U3]), (ow_a2, ow_b2))

        # (4b) 차단 ↔ 모임 카드 조회 동시 20회 — 커밋 뒤 노출 위반 0
        bad = 0
        err_count = 0
        deadlocks = 0
        for _i in range(20):
            reset_blocks(dsn, dbname)

            def do_block():
                s = Session(dsn, dbname)
                s.begin(U1)
                s.rpc("tastecard_v3_block_user", {"p_target": U2})
                s.commit()
                s.close()
                return "ok"

            def do_read():
                s = Session(dsn, dbname)
                s.begin(U2)
                visible_owners(s)
                s.commit()
                s.close()
                return "ok"

            _, es = run_threads([do_block, do_read])
            for e in es:
                if e:
                    err_count += 1
                    if "deadlock" in str(e).lower():
                        deadlocks += 1
            seen = None
            for _try in range(20):
                s = Session(dsn, dbname)
                s.begin(U2)
                seen = visible_owners(s)
                s.commit()
                s.close()
                if len(seen) == 2:
                    break
                time.sleep(0.05)
            if sorted(seen or []) != sorted([U2, U3]):
                bad += 1
        r.check("4b. ★ 차단 ↔ 모임 카드 조회 동시 20회: 커밋 뒤 상대 카드 노출 위반 0회", bad == 0, bad)
        r.check("4b. 동시 20회에서 오류·교착 0건", err_count == 0 and deadlocks == 0, (err_count, deadlocks))
        mem2 = fetch1(dsn, dbname, "select count(*) from public.gathering_members where gathering_id=%s", (G42C,))[0]
        cds2 = fetch1(dsn, dbname, "select count(*) from public.cards where gathering_id=%s", (G42C,))[0]
        r.check("4b. 20회 뒤 멤버 3행·카드 3행 유지", mem2 == 3 and cds2 == 3, (mem2, cds2))

        # (4c) 양방향 동시 차단 — 두 차단 모두 성립 · 서로의 카드 0행 · 교착 없음
        reset_blocks(dsn, dbname)

        def block_ab():
            s = Session(dsn, dbname)
            s.begin(U1)
            s.rpc("tastecard_v3_block_user", {"p_target": U2})
            s.commit()
            s.close()
            return "ok"

        def block_ba():
            s = Session(dsn, dbname)
            s.begin(U2)
            s.rpc("tastecard_v3_block_user", {"p_target": U1})
            s.commit()
            s.close()
            return "ok"

        _, errs = run_threads([block_ab, block_ba])
        nb = fetch1(dsn, dbname, "select count(*) from public.blocks where (blocker_id=%s and blocked_id=%s) "
                                  "or (blocker_id=%s and blocked_id=%s)", (U1, U2, U2, U1))[0]
        ow_a3, it_a3 = list_owners(dsn, dbname, U1)
        ow_b3, it_b3 = list_owners(dsn, dbname, U2)
        ow_c3, _ = list_owners(dsn, dbname, U3)
        r.check("4c. 양방향 동시 차단 모두 성립(blocks 2) · 오류·교착 없음",
                not any(errs) and nb == 2, (nb, [str(e)[:100] for e in errs if e]))
        r.check("4c. ★ 양방향 차단 뒤 서로의 카드 0행(각자 자기+C 2장만)",
                sorted(ow_a3) == sorted([U1, U3]) and sorted(ow_b3) == sorted([U2, U3]), (ow_a3, ow_b3))
        r.check("4c. 중립 C 는 여전히 3장 · 양쪽 memberCount=3 유지",
                sorted(ow_c3) == sorted([U1, U2, U3])
                and it_a3 is not None and it_a3.get("memberCount") == 3
                and it_b3 is not None and it_b3.get("memberCount") == 3, (ow_c3, it_a3, it_b3))
        mem3 = fetch1(dsn, dbname, "select count(*) from public.gathering_members where gathering_id=%s", (G42C,))[0]
        r.check("4c. 양방향 차단 뒤 멤버 3행 유지", mem3 == 3, mem3)
        reset_blocks(dsn, dbname)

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
        print(" -", name, str(detail)[:300])
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
