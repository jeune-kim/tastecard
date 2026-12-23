#!/usr/bin/env python3
"""TasteCard v3 — storage.js 이메일 OTP 흐름 단위 테스트 (Chromium).

`tastecard-seoul-v3` 실환경 GoTrue 확인(2026-12-18)에서 발견한 결함의 회귀 검증입니다.

  · verifyOtp 는 `email` 이 필수 — 없으면 GoTrue 가 400 validation_failed
    ("Only an email address or phone number should be provided on verify")
  · 익명 → 정식 계정 연결(updateUser({email})) 의 검증 type 은 'email_change'
  · 일반 이메일 로그인(signInWithOtp) 의 검증 type 은 'email'

Supabase SDK 는 로컬 vendor 경로를 스텁으로 가로채고(실제 네트워크 없음),
storage.js 가 GoTrue 로 보내는 인자를 그대로 기록해 확인합니다.

실행:
    python3 tests/v3/storage_otp_browser.py     # 8811 포트에 정적 서버가 필요
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("TC_BASE", "http://localhost:8811")

PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>storage otp</title>
<body><pre id="out">boot</pre>
<script src="/v3/store-v3.js"></script>
<script src="/tests/v3/adapter_cases.js"></script>
</body></html>
"""

STUB_SDK = r"""
(function () {
  window.__calls = window.__calls || [];
  window.__cfg = window.__cfg || {};
  function rec(name, arg) {
    window.__calls.push(arg === undefined ? [name] : [name, arg]);
  }
  function reply(box, fallback, withUser) {
    if (box && box.error) return Promise.resolve({ data: withUser ? { user: null, session: null } : null, error: box.error });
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
        getUser: function () {
          rec('auth.getUser');
          var s = window.__cfg.session || null;
          return Promise.resolve({ data: { user: s ? s.user : null }, error: null });
        },
        onAuthStateChange: function () {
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
          return reply(window.__cfg.updateUser || {}, { user: s ? s.user : { id: 'anon-1', is_anonymous: true, email: null } });
        },
        verifyOtp: function (a) {
          rec('auth.verifyOtp', a);
          var s = window.__cfg.verifySession || window.__cfg.session || null;
          return reply(window.__cfg.verifyOtp || {}, { user: s ? s.user : null, session: s });
        },
        refreshSession: function () {
          rec('auth.refreshSession');
          var s = window.__cfg.verifySession || window.__cfg.session || null;
          return reply(window.__cfg.refreshSession || {}, { user: s ? s.user : null, session: s });
        },
        signOut: function (a) {
          rec('auth.signOut', a === undefined ? null : a);
          return Promise.resolve({ error: null });
        }
      };
      return { auth: auth };
    }
  };
})();
"""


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


def boot_page(ctx, errs):
    p = ctx.new_page()
    p.on("pageerror", lambda e: errs.append(str(e)[:200]))
    p.route(BASE + "/__storage_otp.html",
            lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=PAGE))
    p.route("**/vendor/supabase-js/**",
            lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB_SDK))
    p.goto(BASE + "/__storage_otp.html")
    p.evaluate("""() => {
        window.TASTECARD_CONFIG = {
            SUPABASE_URL: 'https://stub.supabase.co',
            SUPABASE_ANON_KEY: 'anon-key',
            SUPABASE_SDK_INTEGRITY: ''
        };
        window.__reset = function (cfg) {
            window.__calls = window.__calls || [];
            window.__calls.length = 0;
            window.__cfg = Object.assign({ verifyOtp: {}, signInWithOtp: {}, updateUser: {}, refreshSession: {} }, cfg || {});
            try {
                localStorage.removeItem('tastecard.auth.email_otp');
                localStorage.removeItem('tastecard.auth.uid');
                localStorage.removeItem('tastecard.auth');
            } catch (e) {}
        };
    }""")
    p.add_script_tag(url=BASE + "/storage.js")
    p.wait_for_function("window.TasteCardStore && typeof window.TasteCardStore.auth.verifyEmailCode === 'function'")
    return p


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context()
        errs = []
        p = boot_page(ctx, errs)

        SESSION = {"user": {"id": "u1", "email": "new@example.com", "is_anonymous": False,
                            "identities": [{"id": "i1"}]}, "access_token": "t", "refresh_token": "r"}

        # 1. 익명 → 정식 계정 연결: updateUser → verifyOtp(type email_change, email 포함)
        res = p.evaluate("""async (session) => {
            window.__reset({ verifySession: session });
            const out = await TasteCardStore.auth.startEmailLink('new@example.com');
            const pending = JSON.parse(localStorage.getItem('tastecard.auth.email_otp') || 'null');
            const verified = await TasteCardStore.auth.verifyEmailCode('123456');
            const after = localStorage.getItem('tastecard.auth.email_otp');
            return { out, pending, verified, after, calls: window.__calls };
        }""", SESSION)
        calls = res["calls"]
        upd = [c for c in calls if c[0] == "auth.updateUser"]
        ver = [c for c in calls if c[0] == "auth.verifyOtp"]
        r.check("startEmailLink 는 updateUser({email}) 로 보낸다",
                len(upd) == 1 and upd[0][1] == {"email": "new@example.com"}, upd)
        r.check("startEmailLink 결과에 type=email_change 가 실린다",
                res["out"].get("type") == "email_change" and res["out"].get("email") == "new@example.com", res["out"])
        r.check("대기 상태를 localStorage 에 저장한다(새로고침 대비)",
                (res["pending"] or {}).get("email") == "new@example.com" and (res["pending"] or {}).get("type") == "email_change",
                res["pending"])
        r.check("verifyEmailCode 는 verifyOtp 에 email·token·type(email_change) 를 모두 보낸다",
                len(ver) == 1 and ver[0][1] == {"email": "new@example.com", "token": "123456", "type": "email_change"}, ver)
        r.check("검증 성공 뒤 refreshSession 을 부르고 대기 상태를 지운다",
                any(c[0] == "auth.refreshSession" for c in calls) and res["after"] is None, (calls, res["after"]))
        r.check("검증 성공 결과가 정식 계정(isPermanent=true)으로 갱신된다",
                res["verified"].get("isPermanent") is True and res["verified"].get("userId") == "u1", res["verified"])

        # 2. 일반 이메일 로그인: signInWithOtp → verifyOtp(type email, email 포함)
        res = p.evaluate("""async (session) => {
            window.__reset({ verifySession: session });
            const out = await TasteCardStore.auth.sendEmailCode('login@example.com');
            const pending = JSON.parse(localStorage.getItem('tastecard.auth.email_otp') || 'null');
            const verified = await TasteCardStore.auth.verifyEmailCode('654 321');
            return { out, pending, verified, calls: window.__calls };
        }""", SESSION)
        calls = res["calls"]
        otp = [c for c in calls if c[0] == "auth.signInWithOtp"]
        ver = [c for c in calls if c[0] == "auth.verifyOtp"]
        r.check("sendEmailCode 는 signInWithOtp({email}) 로 보낸다",
                len(otp) == 1 and otp[0][1] == {"email": "login@example.com"}, otp)
        r.check("sendEmailCode 결과·대기 상태의 type 은 email 이다",
                res["out"].get("type") == "email" and (res["pending"] or {}).get("type") == "email", res)
        r.check("일반 로그인 코드는 verifyOtp(type email) 로 검증하고 공백을 제거한다",
                len(ver) == 1 and ver[0][1] == {"email": "login@example.com", "token": "654321", "type": "email"}, ver)

        # 3. 새로고침(새 페이지) 뒤에도 대기 상태(이메일·type)로 검증된다
        p.evaluate("""async () => {
            window.__reset({});
            await TasteCardStore.auth.startEmailLink('reload@example.com');
        }""")
        p2 = boot_page(ctx, errs)
        res2 = p2.evaluate("""async () => {
            const saved = localStorage.getItem('tastecard.auth.email_otp');
            window.__calls = window.__calls || [];
            window.__calls.length = 0;
            window.__cfg = { verifyOtp: {}, verifySession: { user: { id: 'u2', email: 'reload@example.com', is_anonymous: false }, access_token: 't2', refresh_token: 'r2' } };
            const out = await TasteCardStore.auth.verifyEmailCode('111111');
            return { saved, out, calls: window.__calls };
        }""")
        ver2 = [c for c in res2["calls"] if c[0] == "auth.verifyOtp"]
        r.check("새로고침 뒤에도 저장된 이메일·type(email_change)로 verifyOtp 를 보낸다",
                len(ver2) == 1 and ver2[0][1] == {"email": "reload@example.com", "token": "111111", "type": "email_change"}, ver2)
        p2.close()
        p.evaluate("() => { localStorage.removeItem('tastecard.auth.email_otp'); }")

        # 4. 입력 검증 — 코드 형식·대기 상태 없음·이메일 형식
        res = p.evaluate("""async () => {
            window.__reset({});
            const out = {};
            try { await TasteCardStore.auth.verifyEmailCode('12'); } catch (e) { out.shortCode = e.code; }
            try { await TasteCardStore.auth.verifyEmailCode('123456'); } catch (e) { out.noPending = e.code; out.noPendingMsg = e.message; }
            try { await TasteCardStore.auth.startEmailLink('not-an-email'); } catch (e) { out.badLink = e.code; }
            try { await TasteCardStore.auth.sendEmailCode('not-an-email'); } catch (e) { out.badLogin = e.code; }
            return { out, calls: window.__calls };
        }""")
        r.check("6자리가 아닌 코드는 invalid_input 이고 verifyOtp 를 부르지 않는다",
                res["out"].get("shortCode") == "invalid_input"
                and not any(c[0] == "auth.verifyOtp" for c in res["calls"]), res)
        r.check("대기 상태(이메일)가 없으면 이메일 없이 verifyOtp 를 부르지 않고 다시 요청하도록 안내한다",
                res["out"].get("noPending") == "invalid_input"
                and "다시 요청" in str(res["out"].get("noPendingMsg")), res["out"])
        r.check("잘못된 이메일 형식은 두 흐름 모두 invalid_input",
                res["out"].get("badLink") == "invalid_input" and res["out"].get("badLogin") == "invalid_input", res["out"])

        # 5. options 로 email·type 을 직접 지정하면 대기 상태보다 우선한다
        res = p.evaluate("""async () => {
            window.__reset({});
            await TasteCardStore.auth.verifyEmailCode('123456', { email: 'explicit@example.com', type: 'email' });
            const ver = window.__calls.filter(c => c[0] === 'auth.verifyOtp');
            return { ver };
        }""")
        r.check("verifyEmailCode(code, {email,type}) 는 그 값을 우선 사용한다",
                len(res["ver"]) == 1 and res["ver"][0][1] == {"email": "explicit@example.com", "token": "123456", "type": "email"}, res)

        # 6. GoTrue 오류 코드 매핑 — otp_expired (실패 시 대기 상태는 유지)
        res = p.evaluate("""async () => {
            window.__reset({ verifyOtp: { error: { code: 'otp_expired', message: 'Email link is invalid or has expired' } } });
            await TasteCardStore.auth.sendEmailCode('expired@example.com');
            const out = {};
            try { await TasteCardStore.auth.verifyEmailCode('123456'); }
            catch (e) { out.code = e.code; out.hint = e.hint; out.message = e.message; }
            out.pending = localStorage.getItem('tastecard.auth.email_otp') !== null;
            return out;
        }""")
        r.check("otp_expired 오류는 한국어 안내와 코드 otp_expired 로 매핑된다",
                res.get("code") == "otp_expired" and "만료" in str(res.get("message")), res)
        r.check("검증 실패 뒤에는 대기 상태를 지우지 않는다(다시 입력 가능)",
                res.get("pending") is True, res)

        # 7. adapter(store-v3) → storage.auth 연결이 올바른 type 으로 끝까지 동작한다
        res = p.evaluate("""async (session) => {
            window.__reset({ verifySession: session });
            const adapter = TasteCardV3.StoreV3.create({
                rpc: function () { return Promise.resolve({}); },
                session: function () { return { userId: 'u1', isPermanent: true, handle: 'me' }; },
                auth: TasteCardStore.auth
            });
            const linked = await adapter.auth.startLink({ method: 'email_otp', email: 'via@example.com' });
            const verified = await adapter.auth.verify({ code: '222222' });
            return { linked, verified, calls: window.__calls };
        }""", SESSION)
        ver3 = [c for c in res["calls"] if c[0] == "auth.verifyOtp"]
        r.check("adapter.auth.startLink → storage.startEmailLink(updateUser)",
                any(c[0] == "auth.updateUser" for c in res["calls"]) and res["linked"].get("type") == "email_change", res["linked"])
        r.check("adapter.auth.verify → storage.verifyEmailCode → verifyOtp(email·token·email_change)",
                len(ver3) == 1 and ver3[0][1] == {"email": "via@example.com", "token": "222222", "type": "email_change"}, ver3)
        r.check("adapter.auth.verify 는 refresh 뒤 isPermanent 를 돌려준다",
                res["verified"].get("isPermanent") is True, res["verified"])

        # 8. adapter 는 storage.js 의 OTP 오류 코드를 Tc3Error 로 보존한다
        res = p.evaluate("""async () => {
            window.__reset({ verifyOtp: { error: { code: 'otp_expired', message: 'Email link is invalid or has expired' } } });
            await TasteCardStore.auth.startEmailLink('expired2@example.com');
            const adapter = TasteCardV3.StoreV3.create({
                rpc: function () { return Promise.resolve({}); },
                session: function () { return { userId: 'u1', isPermanent: false }; },
                auth: TasteCardStore.auth
            });
            try { await adapter.auth.verify({ code: '123456' }); return { code: null }; }
            catch (e) { return { name: e.name, code: e.code, retryable: e.retryable, message: e.message }; }
        }""")
        r.check("adapter.auth.verify 는 otp_expired 를 Tc3Error(code=otp_expired) 로 보존한다",
                res.get("name") == "Tc3Error" and res.get("code") == "otp_expired" and res.get("retryable") is False, res)

        # 9. Stage 5.3 로그아웃 정책 — 기본 signOut 은 scope 'local', 모든 기기 로그아웃은 signOutAll/global 별도
        res = p.evaluate("""async (session) => {
            window.__reset({ verifySession: session });
            await TasteCardStore.auth.verifyEmailCode('123456', { email: 'scope@example.com', type: 'email' });
            window.__calls.length = 0;
            const r1 = await TasteCardStore.auth.signOut();
            const c1 = window.__calls.filter(c => c[0] === 'auth.signOut');
            window.__calls.length = 0;
            await TasteCardStore.auth.signOutAll();
            const c2 = window.__calls.filter(c => c[0] === 'auth.signOut');
            window.__calls.length = 0;
            await TasteCardStore.auth.signOut({ scope: 'global' });
            const c3 = window.__calls.filter(c => c[0] === 'auth.signOut');
            window.__calls.length = 0;
            await TasteCardStore.auth.signOut({ scope: 'local' });
            const c4 = window.__calls.filter(c => c[0] === 'auth.signOut');
            return { r1, c1, c2, c3, c4 };
        }""", SESSION)
        r.check("기본 signOut 은 scope 'local' 로 호출한다(다른 기기 세션 유지)",
                res["c1"] == [["auth.signOut", {"scope": "local"}]] and (res["r1"] or {}).get("scope") == "local", res["c1"])
        r.check("signOutAll 은 scope 'global' 로 호출한다(모든 기기에서 로그아웃 별도 경로)",
                res["c2"] == [["auth.signOut", {"scope": "global"}]], res["c2"])
        r.check("signOut({scope:'global'}) 은 global · signOut({scope:'local'}) 은 local 로 전달된다",
                res["c3"] == [["auth.signOut", {"scope": "global"}]] and res["c4"] == [["auth.signOut", {"scope": "local"}]], (res["c3"], res["c4"]))

        if errs:
            print("  page errors:", errs[:3])
        browser.close()

    print("\n" + "=" * 64)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    print("=" * 64)
    for name, detail in r.failed:
        print("  ✗", name, "::", detail)
    return 0 if not r.failed and not errs else 1


if __name__ == "__main__":
    sys.exit(main())
