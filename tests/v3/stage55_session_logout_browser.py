#!/usr/bin/env python3
"""TasteCard v3 — Stage 5.5 보안 보완(로컬·격리) 브라우저 검증 (Chromium · Playwright).

D9(실서버 검증)는 보류 상태이므로, 이 파일은 **로컬 격리 환경**(정적 서버 + 스텁 SDK/스텁 서버 어댑터)에서
Stage 5.5 보안 보완의 클라이언트 측 동작을 검증합니다. 실제 GoTrue/Realtime/Supabase DB 는 호출하지 않습니다.

  A. 세션·토큰 (storage.js · 스텁 SDK)
     · refresh() 가 refreshSession 결과(회전된 토큰·같은 사용자)를 반영
     · 기본 로그아웃 scope 'local' · signOut 뒤 캐시된 세션/uid 삭제
     · 다른 탭·전역 로그아웃 SIGNED_OUT 수신 → 캐시 세션 비움 · uid 삭제 · onChange 콜백에 userId null
     · 로그아웃 잔존 정리: 대기 중 이메일 OTP(개인정보) · sessionStorage 초대 토큰 삭제
     · SIGNED_IN/TOKEN_REFRESHED 동기화(다른 탭 로그인 반영)
  B. 로그아웃·보호 데이터 잔존 (v3/app.js 서버 모드 · 스텁 서버 어댑터)
     · SIGNED_OUT(다른 탭) → 명함 DOM 제거 · 구독 해지 · 최상위/하위 탭 제거 · 로그아웃 안내
     · 개인 메모·비공개 기록 화면의 보호 DOM 제거
     · 늦게 도착한 지연 응답(profile.get)이 로그아웃 뒤 DOM 을 되살리지 않음
     · 로그아웃 뒤 보호 화면 라우팅 차단(show('card') → 로그아웃 화면 유지)
     · BFCache(pageshow persisted) · visibilitychange · online 시 세션 재확인 → 만료면 보호 DOM 제거
     · 유효 세션이면 위 이벤트에서 현재 화면 재조회(refresh)
     · 다시 시작(resumeAfterLogout) → 재연결 후 정상 화면 복귀
  C. 계정 삭제(클라이언트)
     · adapter.profile.deleteAll(true) → tastecard_v3_delete_my_profile(p_confirm=true) 호출
     · 삭제 완료(SIGNED_OUT 동반) 시 보호 DOM 즉시 제거
     · 삭제 중 지연 응답이 보호 DOM 을 되살리지 않음
     · 동일 이메일 재가입(새 UID) 후 새 화면에는 이전 UID 의 보호 데이터가 없음

실행:
    python3 -m http.server 8811 --bind 127.0.0.1   (저장소 루트)
    TC_BASE=http://127.0.0.1:8811 python3 tests/v3/stage55_session_logout_browser.py
"""
import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("TC_BASE", "http://127.0.0.1:8811")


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
            print(f"  FAIL  {name}  :: {str(detail)[:500]}")


# ============================================================
# A. storage.js — 스텁 SDK(실제 네트워크 0)
# ============================================================
PAGE_A = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>storage session/logout</title>
<body><pre id="out">boot</pre>
<script src="/tests/v3/adapter_cases.js"></script>
</body></html>"""

STUB_SDK_A = r"""
(function () {
  window.__calls = window.__calls || [];
  window.__cfg = window.__cfg || {};
  window.__authCbs = window.__authCbs || [];
  function rec(name, arg) {
    window.__calls.push(arg === undefined ? [name] : [name, arg]);
  }
  function reply(box, fallback) {
    if (box && box.error) return Promise.resolve({ data: null, error: box.error });
    var data = (box && box.data !== undefined) ? box.data : fallback;
    return Promise.resolve({ data: data, error: null });
  }
  window.supabase = {
    version: 'stub',
    createClient: function (url, key, opts) {
      window.__opts = opts;
      var auth = {
        getSession: function () {
          rec('auth.getSession');
          return Promise.resolve({ data: { session: window.__cfg.session || null }, error: null });
        },
        onAuthStateChange: function (cb) {
          window.__authCbs.push(cb);
          rec('auth.onAuthStateChange');
          return { data: { subscription: { unsubscribe: function () {} } } };
        },
        signInAnonymously: function (a) {
          rec('auth.signInAnonymously', a || null);
          var s = window.__cfg.session || { user: { id: 'anon-1', is_anonymous: true, email: null, identities: [] } };
          return reply(window.__cfg.signInAnonymously || {}, { user: s.user, session: s });
        },
        signInWithOtp: function (a) {
          rec('auth.signInWithOtp', a);
          return reply(window.__cfg.signInWithOtp || {}, { user: null, session: null });
        },
        updateUser: function (a) {
          rec('auth.updateUser', a);
          var s = window.__cfg.session || null;
          return reply(window.__cfg.updateUser || {}, { user: s ? s.user : null });
        },
        verifyOtp: function (a) {
          rec('auth.verifyOtp', a);
          var s = window.__cfg.verifySession || window.__cfg.session || null;
          return reply(window.__cfg.verifyOtp || {}, { user: s ? s.user : null, session: s });
        },
        refreshSession: function () {
          rec('auth.refreshSession');
          var s = window.__cfg.refreshSessionData || window.__cfg.verifySession || window.__cfg.session || null;
          return reply(window.__cfg.refreshSession || {}, { user: s ? s.user : null, session: s });
        },
        signOut: function (a) {
          rec('auth.signOut', a === undefined ? null : a);
          return reply(window.__cfg.signOut || {}, null);
        }
      };
      return { auth: auth };
    }
  };
  window.__emitAuth = function (evt, session) {
    (window.__authCbs || []).forEach(function (cb) { cb(evt, session || null); });
  };
})();
"""


def boot_page_a(ctx, errs):
    p = ctx.new_page()
    p.on("pageerror", lambda e: errs.append(str(e)[:200]))
    p.route(BASE + "/__storage_logout.html",
            lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=PAGE_A))
    p.route("**/vendor/supabase-js/**",
            lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB_SDK_A))
    p.goto(BASE + "/__storage_logout.html")
    p.evaluate("""() => {
        window.TASTECARD_CONFIG = {
            SUPABASE_URL: 'https://stub.supabase.co',
            SUPABASE_ANON_KEY: 'anon-key',
            SUPABASE_SDK_INTEGRITY: ''
        };
        window.__reset = function (cfg) {
            window.__calls = window.__calls || [];
            window.__calls.length = 0;
            window.__cfg = Object.assign({}, cfg || {});
            try {
                localStorage.removeItem('tastecard.auth.email_otp');
                localStorage.removeItem('tastecard.auth.uid');
                localStorage.removeItem('tastecard.auth');
                sessionStorage.clear();
            } catch (e) {}
        };
    }""")
    p.add_script_tag(url=BASE + "/storage.js")
    p.wait_for_function("window.TasteCardStore && typeof window.TasteCardStore.auth.signOut === 'function'")
    return p


# ============================================================
# B/C. v3 앱 — 서버 모드(스텁 __TASTECARD_V3_SERVER__)
# ============================================================
GLUE_JS = r"""
(function () {
  window.__tc55 = {
    session: { userId: 'u-me', isPermanent: true, handle: 'me_h' },
    name: '가상나',
    callbacks: [], connectCalls: 0, subscribeCalls: 0, unsubscribed: 0, profileCalls: 0,
    delayMs: 0, rpcLog: [], deleted: false
  };
  function cardBody() {
    var n = window.__tc55.name;
    var memo = (n === '가상나') ? ['나만의 비밀 메모 777'] : ['새 계정의 메모'];
    return { nameKo: n, nameEn: 'Me', likes: ['프렌치', '와인'], avoids: ['고수'], drinkPrefs: ['와인'],
             notes: memo, into: ['골프'], regions: ['서울'] };
  }
  function profileBody() {
    window.__tc55.profileCalls++;
    var n = window.__tc55.name;
    var body = {
      exists: true, userId: window.__tc55.session ? window.__tc55.session.userId : 'u-me', handle: 'me_h', version: 1,
      updatedAt: '2026-12-27', searchable: true, searchableExplicit: true, searchPolicy: null,
      adultConfirmed: true, card: cardBody(), cardColor: 'Deep Teal',
      sensitive: { contact: 'me@example.invalid', allergyCollectConsent: true, allergyStatus: 'listed',
                   allergies: ['가상 알레르기'], contactVisible: true, allergyVisible: true },
      recovery: null, policy: { version: 'p1' }
    };
    if (window.__tc55.deleted) body.exists = false;
    return body;
  }
  function profileGet() {
    var ms = window.__tc55.delayMs;
    var body = profileBody();
    return new Promise(function (resolve) { setTimeout(function () { resolve(body); }, ms); });
  }
  function makeAdapter() {
    return {
      subscribe: function (handler) {
        window.__tc55.subscribeCalls++;
        return function () { window.__tc55.unsubscribed++; };
      },
      profile: {
        get: profileGet,
        save: function () { return Promise.resolve({ ok: true }); },
        setCardColor: function () { return Promise.resolve({}); },
        setSensitive: function () { return Promise.resolve({}); },
        setSearchable: function () { return Promise.resolve({}); },
        deleteAll: function (confirm) {
          if (confirm !== true) return Promise.reject(Object.assign(new Error('confirm_required'), { code: 'confirm_required' }));
          window.__tc55.rpcLog.push(['tastecard_v3_delete_my_profile', { p_confirm: true }]);
          window.__tc55.deleted = true;
          return Promise.resolve({ ok: true, deleted: true, authAccountDeleted: true, gatheringsClosed: 1 });
        }
      },
      archive: { consent: function () { return Promise.resolve({ allowArchive: true, policyVersion: 'arch-v1' }); },
                 setConsent: function () { return Promise.resolve({}); } },
      gatherings: { list: function () { return Promise.resolve({ items: [], nextCursor: null }); } },
      requests: { list: function () { return Promise.resolve({ items: [], counts: { pending: 0 } }); } },
      people: { get: function (uid) {
        return Promise.resolve({ userId: uid, handle: 'friend_h', view: 'following',
          displayName: { ko: '친구명', en: 'Friend' },
          card: { nameKo: '친구명', nameEn: 'Friend', likes: ['일식'], avoids: [], notes: ['친구 메모'] } });
      } },
      notes: { get: function () { return Promise.resolve({ note: '비밀 개인 메모 123', updatedAt: '2026-12-27' }); },
               save: function () { return Promise.resolve({}); }, remove: function () { return Promise.resolve({}); } },
      groups: { list: function () { return Promise.resolve([]); } },
      saveNoteWithGroups: function () { return Promise.resolve({}); },
      privateRecords: {
        list: function () { return Promise.resolve([{ userId: 'u-f', note: '비공개 기록 memo 456', groups: [] }]); },
        remove: function () { return Promise.resolve({}); },
        removeFromGroup: function () { return Promise.resolve({}); }
      },
      following: { remove: function () { return Promise.resolve({}); } },
      blocks: { add: function () { return Promise.resolve({}); }, list: function () { return Promise.resolve({ items: [] }); } },
      account: function () { return Promise.resolve({ isPermanent: true }); },
      demoRoom: { cards: function () { return Promise.resolve([]); }, roster: function () { return Promise.resolve([]); } },
      permissions: { get: function () { return Promise.resolve({ contact: false, allergy: false }); },
                     set: function () { return Promise.resolve({}); } },
      followers: { remove: function () { return Promise.resolve({}); } },
      search: { profiles: function () { return Promise.resolve({ items: [] }); } }
    };
  }
  window.__tc55SignOut = function (scope) {
    window.__tc55.lastScope = scope || null;
    window.__tc55.session = { userId: null, isPermanent: false, handle: null };
    (window.__tc55.callbacks || []).slice().forEach(function (cb) {
      try { cb('SIGNED_OUT', { userId: null, anonymous: null }); } catch (e) {}
    });
  };
  window.__tc55Restore = function (uid, name) {
    window.__tc55.session = { userId: uid || 'u-me', isPermanent: true, handle: 'me_h' };
    if (name) window.__tc55.name = name;
    (window.__tc55.callbacks || []).slice().forEach(function (cb) {
      try { cb('SIGNED_IN', { userId: window.__tc55.session.userId, anonymous: false }); } catch (e) {}
    });
  };
  window.__TASTECARD_V3_SERVER__ = {
    connect: async function () {
      window.__tc55.connectCalls++;
      if (!window.__tc55.session || !window.__tc55.session.userId) throw new Error('no_session');
      var uid = window.__tc55.session.userId;
      var viewer = { userId: uid, handle: 'me_h', isPermanent: true,
                     displayName: { ko: window.__tc55.name, en: 'Me' }, card: cardBody() };
      return {
        adapter: makeAdapter(), viewer: viewer,
        session: function () { return window.__tc55.session; },
        auth: {
          signOut: function (scope) { window.__tc55SignOut(scope || 'local'); return Promise.resolve({ ok: true, scope: scope || 'local' }); },
          signOutAll: function () { return this.signOut('global'); },
          onChange: function (cb) {
            window.__tc55.callbacks.push(cb);
            return function () {
              window.__tc55.callbacks = window.__tc55.callbacks.filter(function (x) { return x !== cb; });
            };
          }
        }
      };
    }
  };
})();
"""


def boot_page_app(ctx, errs):
    p = ctx.new_page()
    p.on("pageerror", lambda e: errs.append(str(e)[:200]))
    p.route("**/__tc55_glue.js",
            lambda route: route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=GLUE_JS))

    def mod_index(route):
        resp = route.fetch()
        html = resp.text()
        html = html.replace('<script src="boot.js"></script>', '<script src="/__tc55_glue.js"></script>\n<script src="boot.js"></script>')
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
    p.route(BASE + "/v3/index.html", mod_index)
    p.goto(BASE + "/v3/index.html")
    p.wait_for_function("window.__tc3Ready === true", timeout=15000)
    p.wait_for_timeout(200)
    return p


def root_text(p):
    return p.locator("#root").inner_text()


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        # ============================================================
        # A. storage.js 세션·토큰·로그아웃 잔존
        # ============================================================
        print("\n== A. 세션·토큰 · 로그아웃 잔존 정리 (storage.js · 스텁 SDK)")
        ctx_a = browser.new_context()
        errs_a = []
        pa = boot_page_a(ctx_a, errs_a)

        SESSION_A = {"user": {"id": "u-a1", "email": "a1@example.com", "is_anonymous": False,
                              "identities": [{"id": "i1"}]}, "access_token": "t1", "refresh_token": "r1"}
        SESSION_ROT = {"user": {"id": "u-a1", "email": "a1@example.com", "is_anonymous": False,
                                "identities": [{"id": "i1"}]}, "access_token": "t1-rotated", "refresh_token": "r1-rotated"}
        SESSION_TAB2 = {"user": {"id": "u-tab2", "email": "tab2@example.com", "is_anonymous": False,
                                 "identities": [{"id": "i2"}]}, "access_token": "t2", "refresh_token": "r2"}

        # A1 refresh — refreshSession 결과(회전 토큰) 반영
        res = pa.evaluate("""async (arg) => {
            window.__reset({ session: arg.s, refreshSessionData: arg.rot });
            await TasteCardStore.auth.refresh();
            return { calls: window.__calls.slice(), uid: localStorage.getItem('tastecard.auth.uid'), sess: TasteCardStore.session() };
        }""", {"s": SESSION_A, "rot": SESSION_ROT})
        r.check("A1 refresh() → refreshSession 호출 · 회전된 세션을 반영(같은 사용자 uid 유지)",
                any(c[0] == "auth.refreshSession" for c in res["calls"]) and res["uid"] == "u-a1"
                and (res["sess"] or {}).get("userId") == "u-a1", res)

        # A2 기본 signOut local → 세션/uid 비움
        res = pa.evaluate("""async (arg) => {
            window.__reset({ session: arg.s });
            await TasteCardStore.auth.refresh();
            const before = localStorage.getItem('tastecard.auth.uid');
            const out = await TasteCardStore.auth.signOut();
            return { out, before, after: localStorage.getItem('tastecard.auth.uid'), sess: TasteCardStore.session(),
                     calls: window.__calls.slice() };
        }""", {"s": SESSION_A})
        sc = [c for c in res["calls"] if c[0] == "auth.signOut"]
        r.check("A2 기본 signOut → scope 'local' · 캐시 세션/uid 삭제",
                sc == [["auth.signOut", {"scope": "local"}]] and res["before"] == "u-a1"
                and res["after"] == "" and (res["sess"] or {}).get("userId") is None, res)

        # A3 onChange 등록 → 다른 탭 SIGNED_OUT 수신 시 콜백에 userId null · 캐시 비움
        res = pa.evaluate("""async (arg) => {
            window.__reset({ session: arg.s });
            const events = [];
            TasteCardStore.auth.onChange(function (evt, info) { events.push([evt, info && info.userId]); });
            await new Promise(r => setTimeout(r, 30));
            await TasteCardStore.auth.refresh();
            const before = localStorage.getItem('tastecard.auth.uid');
            window.__emitAuth('SIGNED_OUT', null);
            return { events, before, after: localStorage.getItem('tastecard.auth.uid'), sess: TasteCardStore.session() };
        }""", {"s": SESSION_A})
        r.check("A3 다른 탭 전역 로그아웃(SIGNED_OUT) → onChange(userId null) · 캐시 세션/uid 비움",
                res["before"] == "u-a1" and res["after"] == ""
                and any(e[0] == "SIGNED_OUT" and e[1] is None for e in res["events"])
                and (res["sess"] or {}).get("userId") is None, res)

        # A4 로그아웃 잔존 정리 — 이메일 OTP 대기 상태(개인정보) 삭제 (SIGNED_OUT 브랜치)
        res = pa.evaluate("""async (arg) => {
            window.__reset({ session: arg.s });
            await TasteCardStore.auth.sendEmailCode('pending@example.com');
            const before = localStorage.getItem('tastecard.auth.email_otp') !== null;
            TasteCardStore.auth.onChange(function () {});
            await new Promise(r => setTimeout(r, 30));
            window.__emitAuth('SIGNED_OUT', null);
            return { before, after: localStorage.getItem('tastecard.auth.email_otp') };
        }""", {"s": SESSION_A})
        r.check("A4 SIGNED_OUT → 대기 중 이메일 OTP 상태(이메일 개인정보) 삭제",
                res["before"] is True and res["after"] is None, res)

        # A5 로그아웃 잔존 정리 — signOut() 경로에서도 OTP 대기·초대 토큰(sessionStorage) 삭제, 무관 키는 유지
        res = pa.evaluate("""async (arg) => {
            window.__reset({ session: arg.s });
            await TasteCardStore.auth.sendEmailCode('pending2@example.com');
            sessionStorage.setItem('tastecard.invite.demo-room-a', 'tok-a');
            sessionStorage.setItem('unrelated.key', 'keep');
            const before = { otp: localStorage.getItem('tastecard.auth.email_otp') !== null,
                             invite: sessionStorage.getItem('tastecard.invite.demo-room-a') };
            await TasteCardStore.auth.signOut();
            return { before, otp: localStorage.getItem('tastecard.auth.email_otp'),
                     invite: sessionStorage.getItem('tastecard.invite.demo-room-a'),
                     keep: sessionStorage.getItem('unrelated.key') };
        }""", {"s": SESSION_A})
        r.check("A5 signOut() → 이메일 OTP 대기·초대 토큰(tastecard.invite.*) 삭제 · 무관 sessionStorage 키 유지",
                res["before"]["otp"] is True and res["before"]["invite"] == "tok-a"
                and res["otp"] is None and res["invite"] is None and res["keep"] == "keep", res)

        # A6 다른 탭 로그인(SIGNED_IN) 동기화 — 캐시 세션 갱신
        res = pa.evaluate("""async (arg) => {
            window.__reset({ session: arg.s });
            const events = [];
            TasteCardStore.auth.onChange(function (evt, info) { events.push([evt, info && info.userId]); });
            await new Promise(r => setTimeout(r, 30));
            window.__emitAuth('SIGNED_IN', arg.tab2);
            return { events, uid: localStorage.getItem('tastecard.auth.uid'), sess: TasteCardStore.session() };
        }""", {"s": SESSION_A, "tab2": SESSION_TAB2})
        r.check("A6 SIGNED_IN(다른 탭 로그인) → 세션·uid 동기화(u-tab2)",
                res["uid"] == "u-tab2" and (res["sess"] or {}).get("userId") == "u-tab2"
                and any(e[0] == "SIGNED_IN" and e[1] == "u-tab2" for e in res["events"]), res)

        # A7 TOKEN_REFRESHED — 세션 유지(로그아웃 아님)
        res = pa.evaluate("""async (arg) => {
            window.__reset({ session: arg.s });
            TasteCardStore.auth.onChange(function () {});
            await new Promise(r => setTimeout(r, 30));
            await TasteCardStore.auth.refresh();
            window.__emitAuth('TOKEN_REFRESHED', arg.rot);
            return { uid: localStorage.getItem('tastecard.auth.uid'), sess: TasteCardStore.session() };
        }""", {"s": SESSION_A, "rot": SESSION_ROT})
        r.check("A7 TOKEN_REFRESHED → 세션 유지(로그아웃 처리 아님)",
                res["uid"] == "u-a1" and (res["sess"] or {}).get("userId") == "u-a1", res)

        pa.close()
        ctx_a.close()

        # ============================================================
        # B. 로그아웃·보호 데이터 잔존 (v3 앱 서버 모드)
        # ============================================================
        print("\n== B. 로그아웃·보호 데이터 잔존 (v3/app.js 서버 모드 · 스텁 서버 어댑터)")

        ctx_b = browser.new_context()
        errs_b = []
        pb = boot_page_app(ctx_b, errs_b)
        t0 = root_text(pb)
        r.check("B1 서버 모드 부트 — 내 명함 화면에 보호 데이터(이름·DINING NOTE) 표시",
                "가상나" in t0 and "나만의 비밀 메모 777" in t0 and pb.evaluate("window.__tc55.connectCalls") == 1, t0[:160])

        # 개인 메모 화면(상대 명함 상세) → 보호 메모 DOM 확인
        pb.evaluate("window.__tc3App.show('view', { target: { userId: 'u-friend' } })")
        pb.wait_for_timeout(200)
        tv = root_text(pb)
        has_memo = pb.locator('#root [data-section="personal-record"] textarea').count() == 1 and "비밀 개인 메모 123" in pb.evaluate(
            "document.querySelector('#root [data-section=\"personal-record\"] textarea').value")
        r.check("B2 상대 명함 상세 — 개인 메모(비밀 개인 메모 123) 입력란 표시",
                has_memo and "친구명" in tv, tv[:160])

        # 다른 탭 전역 로그아웃 → SIGNED_OUT → 보호 DOM 제거
        pb.evaluate("window.__tc55SignOut('global')")
        pb.wait_for_timeout(200)
        after = root_text(pb)
        st = pb.evaluate("window.__tc3App.state.mode")
        r.check("B3 다른 탭 로그아웃(SIGNED_OUT) → 개인 메모·상대 명함 DOM 제거 · 로그아웃 안내 표시",
                "비밀 개인 메모 123" not in after and "친구명" not in after
                and pb.locator('#root [data-logged-out="true"]').count() == 1
                and pb.locator('#root textarea').count() == 0 and st == "loggedOut", after[:160])
        r.check("B4 로그아웃 시 최상위/하위 탭 비움 · 어댑터 구독 해지(unsubscribe ≥ 1)",
                pb.locator("#top button").count() == 0 and pb.locator("#sub button").count() == 0
                and pb.evaluate("window.__tc55.unsubscribed") >= 1
                and pb.evaluate("window.__tc55.subscribeCalls") >= 1,
                pb.evaluate("({u: window.__tc55.unsubscribed, s: window.__tc55.subscribeCalls})"))

        # 로그아웃 뒤 보호 라우트 차단
        pb.evaluate("window.__tc3App.show('card', {})")
        pb.wait_for_timeout(150)
        r.check("B5 로그아웃 뒤 보호 화면 라우팅 차단 — show('card') → 로그아웃 화면 유지(보호 데이터 0)",
                pb.evaluate("window.__tc3App.state.mode") == "loggedOut"
                and "가상나" not in root_text(pb) and "나만의 비밀 메모 777" not in root_text(pb), root_text(pb)[:120])

        # 다시 시작(재연결) → 정상 화면 복귀
        pb.evaluate("window.__tc55Restore('u-me', '가상나')")
        pb.wait_for_timeout(250)
        pb.evaluate("window.__tc3App.resumeAfterLogout()")
        pb.wait_for_timeout(350)
        tr = root_text(pb)
        r.check("B6 다시 시작(resumeAfterLogout) → 재연결 후 내 명함 화면 복귀",
                pb.evaluate("window.__tc55.connectCalls") >= 2 and "가상나" in tr
                and pb.locator('#root [data-logged-out="true"]').count() == 0
                and pb.evaluate("window.__tc3App.state.mode") == "card", tr[:160])

        # 비공개 기록 화면 → 로그아웃 → 잔존 0
        pb.evaluate("window.__tc3App.show('records', {})")
        pb.wait_for_timeout(200)
        rec_before = root_text(pb)
        pb.evaluate("window.__tc55SignOut('local')")
        pb.wait_for_timeout(200)
        r.check("B7 비공개 개인 기록 화면 → 로그아웃 시 '비공개 기록 memo 456' DOM 제거",
                "비공개 기록 memo 456" in rec_before and "비공개 기록 memo 456" not in root_text(pb)
                and pb.locator('#root [data-logged-out="true"]').count() == 1, rec_before[:120])

        # 로그아웃 상태에서 글을 다시 열어도 보호 화면이 열리지 않음
        pb.evaluate("window.__tc3App.resumeAfterLogout()")
        pb.wait_for_timeout(250)

        # 늦게 도착한 지연 응답(late async response) — 로그아웃 뒤 보호 DOM 되살아남 0
        pb.evaluate("window.__tc55.delayMs = 450")
        pb.evaluate("window.__tc3App.show('card', {})")
        pb.wait_for_timeout(60)
        pb.evaluate("window.__tc55SignOut('local')")
        pb.wait_for_timeout(650)
        tl = root_text(pb)
        r.check("B8 지연 응답(profile.get 450ms) 중 로그아웃 → 늦게 온 응답이 보호 DOM 을 되살리지 않음",
                "가상나" not in tl and "나만의 비밀 메모 777" not in tl
                and pb.locator('#root [data-logged-out="true"]').count() == 1
                and pb.locator("#root article.card").count() == 0, tl[:160])
        pb.evaluate("window.__tc55.delayMs = 0")

        # ----- BFCache(pageshow persisted) · visibilitychange · online -----
        pb.evaluate("window.__tc55Restore('u-me', '가상나')")
        pb.wait_for_timeout(150)
        pb.evaluate("window.__tc3App.resumeAfterLogout()")
        pb.wait_for_timeout(300)
        base_calls = pb.evaluate("window.__tc55.profileCalls")
        pb.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))")
        pb.wait_for_timeout(250)
        r.check("B9 BFCache 복원(pageshow persisted) · 유효 세션 → 현재 화면 재조회",
                pb.evaluate("window.__tc55.profileCalls") > base_calls and "가상나" in root_text(pb),
                (base_calls, pb.evaluate("window.__tc55.profileCalls")))

        # 세션만 사라진 상태(이벤트 미수신 시나리오)에서 pageshow persisted → 재확인 후 보호 DOM 제거
        pb.evaluate("window.__tc55.session = { userId: null, isPermanent: false, handle: null }")
        pb.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))")
        pb.wait_for_timeout(200)
        r.check("B10 BFCache 복원 시 세션 없음 → 보호 DOM 제거 · 로그아웃 화면",
                "가상나" not in root_text(pb) and pb.locator('#root [data-logged-out="true"]').count() == 1,
                root_text(pb)[:120])

        # visibilitychange — 세션 사라진 상태로 탭 복귀 → 재확인 후 보호 DOM 제거
        pb.evaluate("window.__tc55Restore('u-me', '가상나')")
        pb.wait_for_timeout(100)
        pb.evaluate("window.__tc3App.resumeAfterLogout()")
        pb.wait_for_timeout(300)
        before_vis = "가상나" in root_text(pb)
        pb.evaluate("window.__tc55.session = { userId: null, isPermanent: false, handle: null }")
        pb.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        pb.wait_for_timeout(200)
        r.check("B11 백그라운드 복귀(visibilitychange) 시 세션 없음 → 보호 DOM 제거 · 로그아웃 화면",
                before_vis and pb.locator('#root [data-logged-out="true"]').count() == 1
                and "가상나" not in root_text(pb), root_text(pb)[:120])

        # online — 세션 사라진 상태로 재연결 → 재확인 후 보호 DOM 제거
        pb.evaluate("window.__tc55Restore('u-me', '가상나')")
        pb.wait_for_timeout(100)
        pb.evaluate("window.__tc3App.resumeAfterLogout()")
        pb.wait_for_timeout(300)
        before_on = "가상나" in root_text(pb)
        pb.evaluate("window.__tc55.session = { userId: null, isPermanent: false, handle: null }")
        pb.evaluate("window.dispatchEvent(new Event('online'))")
        pb.wait_for_timeout(200)
        r.check("B12 네트워크 재연결(online) 시 세션 없음 → 보호 DOM 제거 · 로그아웃 화면",
                before_on and pb.locator('#root [data-logged-out="true"]').count() == 1
                and "가상나" not in root_text(pb), root_text(pb)[:120])

        # ============================================================
        # C. 계정 삭제(클라이언트)
        # ============================================================
        print("\n== C. 계정 삭제(클라이언트 · 로컬 격리)")
        pb.evaluate("window.__tc55Restore('u-me', '가상나')")
        pb.wait_for_timeout(100)
        pb.evaluate("window.__tc3App.resumeAfterLogout()")
        pb.wait_for_timeout(300)

        # C1 deleteAll(true) → tastecard_v3_delete_my_profile(p_confirm=true)
        res = pb.evaluate("""async () => {
            const a = window.__tc3App.getAdapter('u-me');
            const out = await a.profile.deleteAll(true);
            let blocked = null;
            try { await a.profile.deleteAll(false); } catch (e) { blocked = e.code; }
            return { out, blocked, rpcLog: window.__tc55.rpcLog };
        }""")
        r.check("C1 deleteAll(true) → delete_my_profile(p_confirm=true) 호출 · 확인 없으면 서버 호출 0",
                res["out"].get("deleted") is True
                and res["rpcLog"] == [["tastecard_v3_delete_my_profile", {"p_confirm": True}]]
                and res["blocked"] == "confirm_required", res)

        # C2 삭제 완료(SIGNED_OUT 동반) → 보호 DOM 즉시 제거
        before_del = root_text(pb)
        pb.evaluate("window.__tc55SignOut('delete')")
        pb.wait_for_timeout(200)
        r.check("C2 계정 삭제 완료(SIGNED_OUT 동반) → 내 명함 보호 DOM 즉시 제거 · 로그아웃 화면",
                "가상나" in before_del and "가상나" not in root_text(pb)
                and "나만의 비밀 메모 777" not in root_text(pb)
                and pb.locator('#root [data-logged-out="true"]').count() == 1, root_text(pb)[:120])

        # C3 삭제 중 지연 응답 — 삭제 전에 시작한 지연 profile.get 이 DOM 을 되살리지 않음
        pb.evaluate("window.__tc55Restore('u-me', '가상나')")
        pb.wait_for_timeout(100)
        pb.evaluate("window.__tc55.deleted = false; window.__tc55.delayMs = 450")
        pb.evaluate("window.__tc3App.resumeAfterLogout()")
        pb.wait_for_timeout(60)
        pb.evaluate("window.__tc55SignOut('delete')")
        pb.wait_for_timeout(650)
        tc = root_text(pb)
        r.check("C3 계정 삭제 중 지연 응답(삭제 전 시작) → 늦게 도착해도 보호 DOM 0 · 로그아웃 화면 유지",
                "가상나" not in tc and "나만의 비밀 메모 777" not in tc
                and pb.locator('#root [data-logged-out="true"]').count() == 1, tc[:160])
        pb.evaluate("window.__tc55.delayMs = 0")

        # C4 동일 이메일 재가입(새 UID) — 새 화면에는 이전 UID 보호 데이터가 없다
        pb.evaluate("window.__tc55.deleted = false; window.__tc55Restore('u-new', '새계정')")
        pb.wait_for_timeout(150)
        pb.evaluate("window.__tc3App.resumeAfterLogout()")
        pb.wait_for_timeout(350)
        tn = root_text(pb)
        r.check("C4 동일 이메일 재가입(새 UID) → 새 화면에는 새 계정만 표시(이전 UID 이름·메모 0)",
                "새계정" in tn and "가상나" not in tn and "나만의 비밀 메모 777" not in tn
                and pb.evaluate("window.__tc3App.state.mode") == "card"
                and pb.evaluate("window.__tc3App.host.session().userId") == "u-new", tn[:160])

        if errs_a or errs_b:
            print("  page errors A:", errs_a[:3], " B:", errs_b[:3])
        ctx_b.close()
        browser.close()

    print("\n" + "=" * 64)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    print("=" * 64)
    for name, detail in r.failed:
        print("  ✗", name, "::", detail)
    return 0 if not r.failed and not errs_a and not errs_b else 1


if __name__ == "__main__":
    sys.exit(main())
