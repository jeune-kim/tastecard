#!/usr/bin/env python3
"""README 에 쓰는 미리보기 스크린샷을새로 만듭니다 (preview/*.png)."""
import base64
import os
import sys

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8811/index.html"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "preview")
os.makedirs(OUT, exist_ok=True)


def shot(page, name, full=False):
    page.screenshot(path=os.path.join(OUT, name), full_page=full)
    print("saved", name)


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--no-sandbox"])

        # ── 홈 (라이트 / 매트 블랙)
        c = b.new_context(viewport={"width": 1440, "height": 980}, device_scale_factor=1)
        p = c.new_page()
        p.goto(BASE, wait_until="networkidle")
        p.wait_for_timeout(900)
        shot(p, "home-desktop.png")
        p.click("#themeToggle")
        p.wait_for_timeout(500)
        shot(p, "home-dark.png")
        p.click("#themeToggle")
        p.wait_for_timeout(300)

        # ── 카드 만들기
        p.goto(BASE + "#/new", wait_until="networkidle")
        p.wait_for_timeout(300)
        p.fill('[data-field="nameKo"]', "가상테스터A")
        p.fill('[data-field="nameEn"]', "Tester A")
        for sel, val in [("likes", "이탈리안"), ("likes", "사시미·일식"), ("likes", "브런치"),
                         ("avoids", "고수"), ("avoids", "과하게 매운 음식"),
                         ("drinks", "와인"), ("drinks", "사케"),
                         ("notes", "조용한 자리 선호"), ("into", "여행"), ("regions", "강남·서초")]:
            p.click('[data-chips="%s"] .chip[data-value="%s"]' % (sel, val))
        box = p.locator('[data-tags="allergies"] [data-tag-input]')
        box.click()
        box.type("갑각류, 땅콩")
        box.press("Enter")
        p.wait_for_timeout(400)
        shot(p, "build-desktop.png")

        # ── 내 카드
        p.click(".back-details > summary")
        p.wait_for_timeout(200)
        p.fill('[data-field="role"]', "Principal Professional")
        p.fill('[data-field="contact"]', "tester.a@example.com")
        p.click('button[type="submit"]')
        p.wait_for_timeout(600)
        shot(p, "my-card-desktop.png")

        # ── PNG 내보내기 결과
        p.evaluate("""() => {
            const c = window.TasteCardCore.normCard(JSON.parse(localStorage.getItem('tastecard.mycard.v1')));
            window.__png = window.TasteCardCore._makeCardImage(c, false, {includeContact:true, includeAllergies:true}).canvas.toDataURL('image/png');
        }""")
        data = p.evaluate("window.__png").split(",")[1]
        with open(os.path.join(OUT, "card-png-ivory-export.png"), "wb") as f:
            f.write(base64.b64decode(data))
        print("saved card-png-ivory-export.png")

        # ── 모임방 (데모 시드)
        p.goto(BASE + "#/host", wait_until="networkidle")
        p.fill("#hostTitle", "연말 저녁 모임")
        p.fill("#hostRegion", "서초 · 강남")
        p.click("#hostForm .consent-check")
        p.click('#hostForm button[type="submit"]')
        p.wait_for_selector(".g-title", timeout=8000)
        p.wait_for_timeout(700)
        p.click('[data-act="seed"]')
        p.wait_for_timeout(900)
        shot(p, "gathering-desktop.png")
        p.locator("#gDash").screenshot(path=os.path.join(OUT, "dashboard-desktop.png"))
        print("saved dashboard-desktop.png")

        # ── 차단된 참석자 목록 (v2.2) — 실제로 내보낸 뒤 방장 패널만 캡처합니다.
        invite = p.inner_text("#gInviteUrl").strip()
        p2 = c.new_page()
        p2.goto(invite, wait_until="networkidle")
        p2.wait_for_selector("#joinFormHost", timeout=8000)
        p2.click("#joinFormHost .consent-check")
        p2.fill('[data-field="nameKo"]', "내보낼 참석자")
        p2.click('#joinFormHost button[type="submit"]')
        p2.wait_for_timeout(800)
        kicked_id = p2.evaluate("() => sessionStorage.getItem('tastecard.client')")
        p.reload(wait_until="networkidle")
        p.wait_for_timeout(800)
        p.click('[data-kick="%s"]' % kicked_id)
        p.wait_for_timeout(300)
        p.click("#confirmYes")
        p.wait_for_timeout(900)
        p.evaluate("() => { const h = document.querySelector('.site-header'); if (h) h.style.visibility = 'hidden'; }")
        p.locator("#gMembers").screenshot(path=os.path.join(OUT, "gathering-bans.png"))
        p.evaluate("() => { const h = document.querySelector('.site-header'); if (h) h.style.visibility = ''; }")
        print("saved gathering-bans.png")
        p2.close()
        p.click("#gQr")
        p.wait_for_timeout(700)
        p.locator(".invite-panel").screenshot(path=os.path.join(OUT, "gathering-qr.png"))
        print("saved gathering-qr.png")

        # ── 공유 카드
        p.goto(BASE + "#/me", wait_until="networkidle")
        p.wait_for_timeout(300)
        url = p.inner_text("#meShareUrl")
        p.goto(url, wait_until="networkidle")
        p.wait_for_timeout(600)
        shot(p, "shared-card.png")
        c.close()

        # ── 모바일
        m = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        pm = m.new_page()
        pm.goto(BASE, wait_until="networkidle")
        pm.wait_for_timeout(800)
        shot(pm, "mobile-home.png")
        pm.evaluate("() => localStorage.clear(); sessionStorage.clear()")
        pm.reload(wait_until="networkidle")
        pm.goto(BASE + "#/host", wait_until="networkidle")
        pm.fill("#hostTitle", "금요일 저녁 모임")
        pm.fill("#hostRegion", "서초 · 강남")
        pm.click("#hostForm .consent-check")
        pm.click('#hostForm button[type="submit"]')
        pm.wait_for_selector(".g-title", timeout=8000)
        pm.wait_for_timeout(700)
        shot(pm, "mobile-join.png")
        pm.locator("#gDash").scroll_into_view_if_needed()
        pm.wait_for_timeout(300)
        shot(pm, "mobile-gathering.png")
        m.close()
        b.close()


if __name__ == "__main__":
    sys.exit(main())
