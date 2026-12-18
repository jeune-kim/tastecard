#!/usr/bin/env python3
"""TasteCard v3 — v2.4↔v3 호스트 브리지(Stage 4A.1) 브라우저 검증 (데모 모드 · Chromium).

`app.js` 가 노출하는 `TasteCardHost` / `TasteCardCore.host` 가 짚희 Stage 4A.1 UI 의 host 계약을
어떻게 채우는지 실제 앱(데모 모드)에서 확인합니다.

  · flags (V3.enabled=false 그대로 · gatheringBlockPolicy='hide_cards' — Stage 4A.2 모임 내 차단 정책)
  · toast / confirm(Promise) / navigate(모드 · '#' 경로 · setNavigator)
  · openGathering(slug) → 기존 v2.4 모임방(#g/{slug})
  · openGatheringCreate() → #/host (기존 방장 폼, 제목 프리필)
  · createGathering() → 모임 생성 후 모임방 이동 · 'gathering-created' 이벤트
  · joinGathering() / openJoinGathering() → 초대 링크·코드로 참여 폼 열기 · 'gathering-joined' 이벤트
  · on/off 이벤트

실행:
    python3 tests/v3/host_bridge_browser.py      # 8811 포트에 정적 서버가 필요합니다
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = os.environ.get("TC_BASE", "http://localhost:8811")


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
            print(f"  FAIL  {name}  {str(detail)[:400]}")


def wait_ready(pg):
    pg.wait_for_function("window.TasteCardHost && window.TasteCardCore && window.TasteCardCore.host", timeout=15000)
    pg.wait_for_timeout(200)


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context()
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)[:200]))
        page.goto(BASE + "/index.html", wait_until="networkidle")
        page.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")
        page.reload(wait_until="networkidle")
        wait_ready(page)

        # ---- 계약 모습 ----
        info = page.evaluate("""() => {
          const h = window.TasteCardHost, c = window.TasteCardCore.host;
          const methods = ['toast','confirm','openGathering','openGatheringCreate','createGathering',
                           'joinGathering','openJoinGathering','navigate','on','off','flags','session','currentRoute'];
          return { same: h === c, methods: methods.filter(m => typeof h[m] !== 'function' && m !== 'flags'),
                   flags: h.flags, session: h.session(), route: h.currentRoute() };
        }""")
        r.check("TasteCardHost === TasteCardCore.host (단일 브리지)", info.get("same") is True, info)
        r.check("host 계약 메서드가 모두 있다", info.get("methods") == [], info.get("methods"))
        flags = info.get("flags") or {}
        r.check("flags: V3.enabled=false 유지 · schemaExpect · gatheringBlockPolicy='hide_cards'",
                flags.get("v3Enabled") is False and flags.get("schemaExpect") == "3.0-stage3"
                and flags.get("gatheringBlockPolicy") == "hide_cards", flags)
        r.check("session() 은 userId·isPermanent·handle 형태", set((info.get("session") or {}).keys()) == {"userId", "isPermanent", "handle"},
                info.get("session"))

        # ---- toast ----
        page.evaluate("() => window.TasteCardHost.toast('브리지 토스트')")
        page.wait_for_timeout(120)
        r.check("toast(message) 가 앱 토스트를 띄운다",
                "브리지 토스트" in page.inner_text("#toast"), page.inner_text("#toast")[:80])

        # ---- confirm → Promise<boolean> ----
        page.evaluate("""() => { window.__cf = null;
            window.TasteCardHost.confirm({ title: '기록 삭제', text: '개인 기록을 삭제합니다.' })
              .then(v => { window.__cf = v; }); }""")
        page.wait_for_selector("#hostConfirmYes", timeout=5000)
        shown = page.inner_text("#modal")
        r.check("confirm({title,text}) 이 앱 모달을 연다", "개인 기록을 삭제합니다." in shown, shown[:120])
        page.click("#hostConfirmYes")
        page.wait_for_timeout(120)
        r.check("confirm 확인 → Promise true", page.evaluate("() => window.__cf") is True)
        page.evaluate("""() => { window.__cf2 = null;
            window.TasteCardHost.confirm({ title: '취소', text: '취소 확인' }).then(v => { window.__cf2 = v; }); }""")
        page.wait_for_selector("#hostConfirmNo", timeout=5000)
        page.click("#hostConfirmNo")
        page.wait_for_timeout(120)
        r.check("confirm 취소 → Promise false", page.evaluate("() => window.__cf2") is False)
        r.check("confirm 뒤 모달이 닫힌다", page.evaluate("() => document.getElementById('modal').hidden") is True)

        # ---- 이벤트 on/off · navigate ----
        page.evaluate("""() => {
          window.__ev = [];
          window.__off = window.TasteCardHost.on('gathering-opened', p => window.__ev.push(p));
          window.__nav = [];
          window.__un = window.TasteCardHost.setNavigator(d => window.__nav.push(d));
        }""")
        res = page.evaluate("() => window.TasteCardHost.navigate('send', { target: { userId: 'u2' } })")
        r.check("navigate(mode) 는 등록된 v3 navigator 로 mode·params 를 넘긴다",
                page.evaluate("() => window.__nav") == [{"mode": "send", "params": {"target": {"userId": "u2"}}}]
                and res.get("ok") is True and res.get("mode") == "send", page.evaluate("() => window.__nav"))

        # ---- openGathering ----
        bad = page.evaluate("() => window.TasteCardHost.openGathering('!!').then(() => null).catch(e => e.code)")
        r.check("openGathering(잘못된 slug) 은 invalid_input 으로 거절", bad == "invalid_input", bad)
        res = page.evaluate("() => window.TasteCardHost.openGathering('ab3k9xm2')")
        page.wait_for_timeout(250)
        r.check("openGathering(slug) → #g/{slug} 모임방 경로로 이동",
                res.get("ok") is True and page.evaluate("() => location.hash") == "#g/ab3k9xm2",
                page.evaluate("() => location.hash"))
        r.check("openGathering 이 'gathering-opened' 이벤트를 보낸다",
                any(e.get("slug") == "ab3k9xm2" for e in page.evaluate("() => window.__ev")),
                page.evaluate("() => window.__ev"))

        # ---- openGatheringCreate → 기존 방장 폼 ----
        res = page.evaluate("() => window.TasteCardHost.openGatheringCreate({ title: '브리지 모임', defaultRegion: '서초' })")
        page.wait_for_timeout(250)
        r.check("openGatheringCreate → #/host · 기존 방장 폼에 제목 프리필",
                res.get("route") == "#/host" and page.evaluate("() => location.hash") == "#/host"
                and page.input_value("#hostTitle") == "브리지 모임", page.input_value("#hostTitle"))

        # ---- createGathering 유효성 + 생성 콜백 ----
        e1 = page.evaluate("() => window.TasteCardHost.createGathering({ title: 'x', adultConfirmed: false }).then(() => null).catch(e => e.code)")
        e2 = page.evaluate("() => window.TasteCardHost.createGathering({ title: '', adultConfirmed: true }).then(() => null).catch(e => e.code)")
        r.check("createGathering: 성인 확인/제목 없으면 거절(adult_required · invalid_input)",
                e1 == "adult_required" and e2 == "invalid_input", (e1, e2))
        page.evaluate("() => { window.__created = []; window.TasteCardHost.on('gathering-created', p => window.__created.push(p)); }")
        created = page.evaluate("() => window.TasteCardHost.createGathering({ title: '브리지 모임', defaultRegion: '서초', adultConfirmed: true })")
        page.wait_for_timeout(600)
        slug = (created or {}).get("slug")
        r.check("createGathering → 모임 생성·모임방 이동·inviteToken 반환",
                created and created.get("ok") is True and slug and page.evaluate("() => location.hash") == "#g/" + slug
                and created.get("inviteToken"), created)
        ev_created = page.evaluate("() => window.__created")
        r.check("createGathering 이 'gathering-created' 이벤트를 보낸다",
                len(ev_created) == 1 and ev_created[0].get("slug") == slug, ev_created)
        token = page.evaluate("(s) => { const db = JSON.parse(localStorage.getItem('tastecard.demo.v4')||'{}'); const g = (db.gatherings||{})[s]; return g ? ((g.invite||{}).token||'') : ''; }", slug)
        r.check("모임이 v2.4 데모 저장소에 만들어지고 초대 토큰이 있다", bool(token), token)
        ev_before = page.evaluate("() => { window.__off && window.__off(); return window.__ev.length; }")
        page.evaluate("() => window.TasteCardHost.openGathering('ab3k9xm2')")
        page.wait_for_timeout(200)
        r.check("host.off 로 해제한 이벤트는 더 이상 오지 않는다",
                page.evaluate("() => window.__ev.length") == ev_before,
                (ev_before, page.evaluate("() => window.__ev")))

        # ---- joinGathering 콜백: 초대 링크/코드 → 참여 폼 → 'gathering-joined' ----
        page.evaluate("() => window.TasteCardHost.navigate('#/')")
        page.wait_for_timeout(150)
        page.evaluate("() => window.TasteCardHost.openJoinGathering()")
        page.wait_for_selector("#joinCodeForm", timeout=5000)
        r.check("openJoinGathering() 이 기존 초대 코드 모달을 연다",
                page.evaluate("() => !document.getElementById('modal').hidden"), "")
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)
        r.check("Esc 로 모달이 닫힌다", page.evaluate("() => document.getElementById('modal').hidden") is True, "")

        badj = page.evaluate("() => window.TasteCardHost.joinGathering('초대코드아님').then(() => null).catch(e => e.code)")
        r.check("joinGathering(잘못된 입력) 은 invalid_input", badj == "invalid_input", badj)
        link = BASE + "/#g/" + slug + "?t=" + token
        jr = page.evaluate("(l) => window.TasteCardHost.joinGathering(l)", link)
        page.wait_for_timeout(250)
        r.check("joinGathering(초대 링크) → {slug, token} 반환·모임방 경로",
                jr.get("slug") == slug and jr.get("token") == token
                and page.evaluate("() => location.hash").startswith("#g/" + slug),
                (jr, page.evaluate("() => location.hash")))

        # 새 탭(데모에서는 다른 신원) — 같은 저장소를 쓰므로 모임을 볼 수 있다.
        guest = ctx.new_page()
        gerrs = []
        guest.on("pageerror", lambda e: gerrs.append(str(e)[:200]))
        guest.goto(BASE + "/index.html", wait_until="networkidle")
        wait_ready(guest)
        guest.evaluate("() => { window.__joined = []; window.TasteCardHost.on('gathering-joined', p => window.__joined.push(p)); }")
        guest.evaluate("(o) => window.TasteCardHost.joinGathering(o)", {"slug": slug, "token": token})
        guest.wait_for_selector("#joinFormHost", timeout=8000)
        r.check("★ 호스트 joinGathering → 기존 v2.4 참여 폼이 열린다", guest.locator("#joinFormHost").count() == 1)
        guest.fill('[data-field="nameKo"]', "브리지게스트")
        guest.click("#joinFormHost .consent-check")
        guest.check("#consentAdult", force=True)
        guest.wait_for_timeout(100)
        guest.click('#joinFormHost button[type="submit"]')
        guest.wait_for_timeout(1200)
        joined_ev = guest.evaluate("() => window.__joined")
        r.check("★ 참여 완료 → 'gathering-joined' 이벤트가 slug 와 함께 온다",
                len(joined_ev) == 1 and joined_ev[0].get("slug") == slug, joined_ev)
        guest.close()
        # 남은 회원은 방장 1명뿐이다 — 참여 전(초대 링크를 연 것만으로는 멤버가 되지 않음)과 구분
        ctx.close()
        browser.close()

    if errs:
        print("  page errors:", errs[:3])
    if gerrs:
        print("  guest page errors:", gerrs[:3])
    print("\n" + "=" * 64)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    print("=" * 64)
    return 0 if not r.failed and not errs and not gerrs else 1


if __name__ == "__main__":
    sys.exit(main())
