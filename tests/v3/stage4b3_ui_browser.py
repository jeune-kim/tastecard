#!/usr/bin/env python3
"""TasteCard v3 — Stage 4B.3 통합 회귀 테스트 (Chromium · Playwright).

대상: v3/index.html (feat/v3.0 통합 앱 · 가상 데이터 전용 MemoryAdapter)
확인:
  A. 부트 · 18(+2) 라우트 · 19(+) 화면 · 쇼룸 잔재 제거 · 기본 테마/명함 스타일
  B. 앱 테마 8종(설정 화면 내부) · 개인 명함 컬러 9종 + 자유 HEX + 검증/대문자/Custom 라벨 · 독립성
  C. WCAG 대비(상대휘도 0.179 임계값) · 의미 색상 고정 · 명함 장식 제거
  D. 팔로우/네트워크(6상태 문구 · 맞팔로우 요청 통일 · 승인/거절 · 30일 재요청 · 90일 이력 · Archive 이동 토스트 유지)
  E. 명함첩/검색(그룹·검색·정렬·개인 메모·이름 검색 opt-out·승인 전 프로필 최소 정보)
  F. Archive(색 스냅샷 · 보존 동의 철회 · 미동의 톰스톤) · 개인 기록
  G. 차단(목록/숨김/모임 내 hide_cards · 차단 사실 은닉)
  H. 개인정보(동의 기본 off · 미공개 표시 · 공유 미리보기 민감정보 제외 · 외부 요청 0)
  I. 공유 PNG(실제 명함 색 · 민감정보 제외 · 다운로드)
  J. 모임(생성/참여/초대 코드/모임 명함 상속·독립·컬러 변경/모임 취향/의미 색상)
  K. 5개 뷰포트 가로 넘침·겹침·터치 높이 · 다이얼로그 폭
  L. 정적 스캔(가상 데이터만 · 쇼룸 문구 없음 · 인라인 스크립트 없음)

실행:
    python3 -m http.server 8811 --bind 127.0.0.1   (tastecard-web 루트)
    python3 tests/v3/stage4b3_ui_browser.py
"""
import hashlib
import json
import os
import re
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("TC3_BASE", "http://127.0.0.1:8811/v3/index.html")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SHOTS = os.environ.get("TC3_SHOTS", os.path.join(HERE, "shots_stage4b3"))
os.makedirs(SHOTS, exist_ok=True)

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append({"name": name, "ok": bool(ok), "detail": detail})
    print(("  PASS  " if ok else "  FAIL  ") + name + ((" :: " + str(detail)) if (detail != "" and not ok) else ""))
    return bool(ok)


def section(title):
    print("\n== " + title)


def rgb(hexv):
    h = hexv.lstrip("#")
    return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255]


class Ctx:
    def __init__(self, browser, vw=390, vh=844, base=BASE, fresh=True):
        self.ctx = browser.new_context(viewport={"width": vw, "height": vh}, accept_downloads=True)
        try:
            self.ctx.grant_permissions(["clipboard-read", "clipboard-write"])
        except Exception:
            pass
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(8000)
        self.errors = []
        self.requests = []
        self.page.on("console", lambda m: self.errors.append("console." + m.type + ": " + m.text) if m.type in ("error", "warning") else None)
        self.page.on("pageerror", lambda e: self.errors.append("pageerror: " + str(e)))
        self.page.on("requestfailed", lambda r: self.errors.append("requestfailed: " + r.url))
        self.page.on("request", lambda r: self.requests.append(r.url))
        self.goto()

    def goto(self):
        self.page.goto(BASE)
        self.page.wait_for_function("window.__tc3Ready === true", timeout=12000)
        self.page.wait_for_timeout(60)

    def reload(self):
        self.page.reload()
        self.page.wait_for_function("window.__tc3Ready === true", timeout=12000)
        self.page.wait_for_timeout(60)

    def el(self, selector):
        return self.page.locator(selector)

    def show(self, mode, params=None):
        self.page.evaluate("([m, p]) => window.__tc3App.show(m, p)", [mode, params or {}])
        self.page.wait_for_timeout(140)

    def text(self):
        return self.el("#root").inner_text()

    def status(self):
        return self.el("#status").inner_text()

    def click(self, name, scope="#root", exact=True, wait=120):
        self.page.locator(scope).get_by_role("button", name=name, exact=exact).first.click()
        self.page.wait_for_timeout(wait)

    def click_confirm(self):
        self.page.locator("dialog").get_by_role("button", name="확인", exact=True).click()
        self.page.wait_for_timeout(150)

    def set_actor(self, uid, expect_name):
        self.page.select_option("#actor", uid)
        self.page.wait_for_function("(n) => document.querySelector('#root').innerText.includes(n)", arg=expect_name, timeout=6000)
        self.page.wait_for_timeout(120)

    def css(self, selector, prop):
        return self.page.evaluate("([s, p]) => { const e = document.querySelector(s); return e ? getComputedStyle(e)[p] : null; }", [selector, prop])

    def attr(self, selector, name):
        return self.page.evaluate("([s, n]) => { const e = document.querySelector(s); return e ? e.getAttribute(n) : null; }", [selector, name])

    def target(self, uid):
        return self.page.evaluate("(id) => { const u = window.__tc3App.seed.find(s => s.userId === id); return { userId: u.userId, handle: u.handle, displayName: { ko: u.card.nameKo, en: u.card.nameEn } }; }", uid)

    def close(self):
        try:
            self.ctx.close()
        except Exception:
            pass


TARGET_B = {"userId": "b", "handle": "demo_b", "displayName": {"ko": "홍길동", "en": "Demo B"}}
TARGET_C = {"userId": "c", "handle": "demo_c", "displayName": {"ko": "박서연", "en": "Demo C"}}
TARGET_D = {"userId": "d", "handle": "demo_d", "displayName": {"ko": "이도윤", "en": "Demo D"}}


# ============================================================
# A. 부트 · 라우트/화면 · 기본 스타일
# ============================================================
def sec_a(browser):
    section("A. 부트 · 라우트/화면 보존 · 쇼룸 잔재 · 기본 테마")
    c = Ctx(browser)
    pg = c.page
    check("A1 부트 성공(__tc3Ready) · 콘솔 오류 0", pg.evaluate("window.__tc3Ready === true") and len(c.errors) == 0, c.errors[:2])
    check("A2 기본 화면은 내 카드 · 상위 3탭(내 카드/내 모임/명함첩 — QA round 2 PO 확정)", c.text().startswith("MY CARD") and [pg.locator("#top button").nth(i).inner_text() for i in range(3)] == ["내 카드", "내 모임", "명함첩"])

    meta = pg.evaluate("""() => {
      const M = TasteCardV3.MenuConfig;
      return { routes: Object.keys(M.routes), a7: M.STAGE4A7_ROUTES, top: M.top.map(x => x[0]), topLabels: M.top.map(x => x[1]), branches: Object.fromEntries(Object.entries(M.branches).map(([k, v]) => [k, v.map(x => x[0])])), followingLabels: M.branches.following.map(x => x[1]) };
    }""")
    check("A3 4A.7 18 라우트 모두 보존", all(r in meta["routes"] for r in meta["a7"]) and len(meta["a7"]) == 18, meta["a7"])
    check("A4 Stage 4B.3 라우트 theme·share + Stage 5.3 account 추가(총 21)", "theme" in meta["routes"] and "share" in meta["routes"] and "account" in meta["routes"] and len(meta["routes"]) == 21, len(meta["routes"]))
    check("A5 최상위는 내 카드/내 모임/명함첩 3개 유지(라우트 키 card/gatherings/following 유지)", meta["top"] == ["card", "gatherings", "following"])
    check("A6 하위 메뉴 라벨: 내 카드=명함·컬러·공유·설정·계정 설정·차단 / 명함첩=저장한 명함·검색·팔로워·요청",
          meta["branches"]["card"] == ["card", "theme", "share", "settings", "account", "blocks"] and meta["branches"]["following"] == ["following", "search", "followers", "inbox"]
          and meta["topLabels"] == ["내 카드", "내 모임", "명함첩"] and meta["followingLabels"][:4] == ["저장한 명함", "검색", "팔로워", "요청"], (meta["topLabels"], meta["followingLabels"]))

    # 쇼룸 잔재 제거
    html = pg.content()
    body = pg.locator("body").inner_text()
    check("A7 쇼룸 문구 잔재 없음", "모든 시안" not in body and "DESIGN PROTOTYPE" not in body and "화면과 테마는" not in body and "쇼룸" not in body)
    check("A8 헤더에 쇼룸 컨트롤(앱 테마 select·Ivory/Obsidian 토글·concepts) 없음",
          pg.locator("header select").count() == 1 and pg.locator("#appTheme").count() == 0 and pg.locator("#theme").count() == 0 and pg.locator("#concepts").count() == 0)
    check("A9 기본 앱 테마 Deep Teal (#F7F3EB / #23696B)",
          pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--bg').trim().toUpperCase()") == "#F7F3EB"
          and pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim().toUpperCase()") == "#23696B"
          and pg.evaluate("document.documentElement.dataset.appTheme") == "Deep Teal")
    check("A10 기본 개인 명함 Ivory (#FFFDF8 · #211D16 · #D6C8B2)",
          c.attr("#root .card", "data-card-color") == "Ivory"
          and c.css("#root .card", "backgroundColor") == "rgb(255, 253, 248)"
          and c.css("#root .card", "color") == "rgb(33, 29, 22)")
    styles = pg.evaluate("""() => { const e = document.querySelector('#root .card'); const s = getComputedStyle(e); const f = getComputedStyle(e.querySelector('.fields')); const ft = getComputedStyle(e.querySelector('.foot'));
      return { border: s.borderTopWidth, outline: s.outlineStyle, shadow: s.boxShadow, radius: s.borderTopLeftRadius, seal: document.querySelectorAll('.seal').length, fieldsTop: f.borderTopWidth, footTop: ft.borderTopWidth, cl: e.style.getPropertyValue('--cl').trim() }; }""")
    check("A11 명함 장식 테두리·아웃라인·그림자·씰 제거 (radius 4px)", styles["border"] == "0px" and styles["outline"] == "none" and styles["shadow"] == "none" and styles["radius"] == "4px" and styles["seal"] == 0, styles)
    check("A12 내부 구분선(fields/foot top)은 --cl 로 유지", styles["fieldsTop"] == "1px" and styles["footTop"] == "1px" and styles["cl"] == "#D6C8B2", styles)

    # 19개 화면 렌더 (4A.7 18 라우트 → roomForm create/join 분리 = 19 화면 + theme/share = 21 화면)
    screens = [
        ("card", {}), ("theme", {}), ("share", {}), ("settings", {}), ("blocks", {}),
        ("gatherings", {}), ("roomForm", {"kind": "create"}), ("roomForm", {"kind": "join"}), ("room", {"slug": "demo-room-1"}),
        ("roomPerson", {"slug": "demo-room-1", "userId": "b"}),
        ("following", {}), ("archive", {}), ("records", {}), ("view", {"target": TARGET_B}),
        ("search", {}), ("person", {"target": TARGET_D}), ("send", {"target": TARGET_D}),
        ("followers", {}), ("permissions", {"target": TARGET_C}), ("inbox", {}), ("sent", {}),
    ]
    ok_all, bad = True, []
    for mode, params in screens:
        c.show(mode, params)
        txt = c.text()
        top_pressed = pg.locator('#top button[aria-pressed="true"]').count()
        cfg = pg.evaluate("(m) => TasteCardV3.MenuConfig.config(m)", mode)
        sub_pressed = pg.locator('#sub button[aria-pressed="true"]').count()
        expect_sub = 1 if cfg["selected"] else 0
        root_empty = pg.evaluate("document.querySelector('#root').children.length === 0")
        if not txt.strip() or root_empty or top_pressed != 1 or sub_pressed != expect_sub:
            ok_all = False
            bad.append((mode, params, bool(txt.strip()), top_pressed, sub_pressed, expect_sub))
    check("A13 4A.7 19개 화면 + theme/share = 21개 화면 렌더 · 상위 1탭/하위 1탭 강조 정확", ok_all, bad[:4])
    check("A14 화면 순회 중 콘솔·페이지 오류 0", len(c.errors) == 0, c.errors[:3])

    # 모임 상태·역할 한글화(영문 토큰 0)
    c.show("gatherings")
    gt = c.text()
    check("A15 내 모임 상태·역할 한글화 ('진행 중 · 주최자 · 3명')", "진행 중 · 주최자 · 3명" in gt and not re.search(r"\b(active|host|guest|closed|expired)\b", gt), gt[:200])

    # 다음 페이지 넘김 없음 확인: 내 모임 열기 → room
    c.click("모임 열기")
    pg.wait_for_timeout(120)
    check("A16 '모임 열기' → 모임방(room) 이동 · 초대 코드 읽기 전용", pg.evaluate("window.__tc3App.state.mode") == "room" and pg.locator('#root input[aria-label="초대 코드"]').get_attribute("readonly") is not None)
    c.close()


# ============================================================
# B. 앱 테마 8종 (설정 화면) · 명함 컬러 · 독립성 · 지속성
# ============================================================
APPS = [("Deep Teal", "#F7F3EB", "#23696B", "#FFFDF8", "#29251F"), ("Meadow Ivory", "#F3F3E8", "#59683F", "#FFFDF8", "#29251F"),
        ("Sand Ivory", "#F4ECDF", "#806344", "#FFFDF8", "#29251F"), ("Classic Ivory", "#F7F3EB", "#29251F", "#FFFDF8", "#29251F"),
        ("Aqua Ivory", "#EFF8F6", "#286C70", "#FFFDF8", "#29251F"), ("Luminous Ivory", "#F5F3ED", "#343EAA", "#FFFDF8", "#29251F"),
        ("Clay Ivory", "#F8EFE8", "#92563D", "#FFFDF8", "#29251F"), ("Obsidian", "#222321", "#C4B69C", "#343531", "#F5EFE4")]
CARDS = [("Ivory", "#FFFDF8", "#211D16"), ("Obsidian", "#171512", "#F2ECDF"), ("Burgundy", "#4A1622", "#F7E9E4"),
         ("Sage", "#E6EADD", "#26312A"), ("Navy", "#16233D", "#EEF1F8"), ("Rose", "#F7E7E4", "#452A30"),
         ("Sand", "#EADFC8", "#3D3322"), ("Lavender", "#E9E5F4", "#342D4D"), ("Forest Green", "#264B3E", "#FFFFFF")]


def sec_b(browser):
    section("B. 앱 테마 8종 · 명함 컬러 9종+자유 · 검증 · 독립성 · 지속성")
    c = Ctx(browser)
    pg = c.page

    # 앱 테마는 설정 화면 안에
    c.show("settings")
    names = pg.evaluate("Array.from(document.querySelectorAll('#root [data-action=\"app-theme\"]')).map(b => b.getAttribute('data-value'))")
    check("B1 앱 테마 8종이 앱 안 설정(settings) 화면에 있음 · 순서 일치", names == [a[0] for a in APPS], names)
    check("B2 기본 활성 = Deep Teal (aria-pressed 1개 · ✓)", pg.locator('#root [data-action="app-theme"][aria-pressed="true"]').count() == 1
          and c.attr('#root [data-action="app-theme"][aria-pressed="true"]', "data-value") == "Deep Teal"
          and "✓" in pg.locator('#root [data-action="app-theme"][data-value="Deep Teal"]').inner_text()
          and c.attr('#root [data-current-app-theme]', "data-current-app-theme") == "Deep Teal")

    ok_t, bad_t = True, []
    for (name, bg, accent, paper, ink) in APPS:
        pg.locator('#root [data-action="app-theme"][data-value="%s"]' % name).click()
        pg.wait_for_timeout(40)
        got = pg.evaluate("""() => { const s = getComputedStyle(document.documentElement); return [s.getPropertyValue('--bg').trim(), s.getPropertyValue('--accent').trim(), s.getPropertyValue('--paper').trim(), s.getPropertyValue('--ink').trim(), document.documentElement.dataset.appTheme, document.querySelector('[data-current-app-theme]').getAttribute('data-current-app-theme')]; }""")
        want = [bg, accent, paper, ink, name, name]
        if [g.upper() if i < 4 else g for i, g in enumerate(got)] != [w.upper() if i < 4 else w for i, w in enumerate(want)]:
            ok_t = False
            bad_t.append((name, got))
    check("B3 앱 테마 8종 각각 전환 시 --bg/--accent/--paper/--ink 일치", ok_t, bad_t[:2])

    # Obsidian 다크에서 가독
    pg.locator('#root [data-action="app-theme"][data-value="Obsidian"]').click()
    pg.wait_for_timeout(60)
    obs = pg.evaluate("""() => { const s = getComputedStyle(document.documentElement); return { bg: s.getPropertyValue('--bg').trim(), ink: s.getPropertyValue('--ink').trim(), bodyBg: getComputedStyle(document.body).backgroundColor, bodyInk: getComputedStyle(document.body).color, on: s.getPropertyValue('--on').trim() }; }""")
    check("B4 Obsidian 다크: 배경 #222321 · 글자 #F5EFE4 · on-accent #000000", obs["bg"] == "#222321" and obs["bodyBg"] == "rgb(34, 35, 33)" and obs["bodyInk"] == "rgb(245, 239, 228)" and obs["on"] == "#000000", obs)

    # 앱 테마는 내 화면에만 — 사용자 b 는 Deep Teal
    c.set_actor("b", "홍길동")
    b_theme = pg.evaluate("document.documentElement.dataset.appTheme")
    check("B5 앱 테마는 사용자 자기 화면 전용 (b 로 전환하면 b 의 Deep Teal)", b_theme == "Deep Teal", b_theme)
    c.set_actor("a", "가상테스터A")
    check("B6 a 로 돌아오면 a 의 Obsidian 유지", pg.evaluate("document.documentElement.dataset.appTheme") == "Obsidian")
    # 어댑터 DTO 에 appTheme 미포함 (누출 금지)
    leak = pg.evaluate("""async () => { const a = window.__tc3App.getAdapter('a'); const p = await a.profile.get(); const q = await a.people.get('b'); const s = JSON.stringify(p) + JSON.stringify(q); return { hasKey: /appTheme/i.test(s), hasValue: s.includes('Obsidian') }; }""")
    check("B7 앱 테마는 어댑터 DTO 로 다른 사람에게 전달되지 않음", leak["hasKey"] is False and leak["hasValue"] is False, leak)

    # 새로고침 후에도 유지
    c.reload()
    check("B8 새로고침 뒤 Obsidian · 사용자 a 유지 (localStorage)", pg.evaluate("document.documentElement.dataset.appTheme") == "Obsidian" and pg.locator("#actor").input_value() == "a")

    # 명함 컬러 화면
    c.show("theme")
    sw = pg.evaluate("Array.from(document.querySelectorAll('#root [data-action=\"card-color\"]')).map(b => [b.getAttribute('data-value'), b.getAttribute('aria-label'), b.getAttribute('aria-pressed'), b.textContent.trim()])")
    check("B9 명함 컬러 9종 스와치(순서·aria-label)", [s[0] for s in sw] == [x[0] for x in CARDS] and [s[1] for s in sw] == [x[0] for x in CARDS], sw)
    check("B10 기본 Ivory 활성(✓ · aria-pressed) · 라벨 Ivory", sw[0][2] == "true" and sw[0][3] == "✓" and sum(1 for s in sw if s[2] == "true") == 1
          and pg.locator("#root .color-current").inner_text().strip() == "Ivory")

    ok_c, bad_c = True, []
    for (name, bg, ink) in CARDS:
        pg.locator('#root [data-action="card-color"][data-value="%s"]' % name).click()
        pg.wait_for_timeout(70)
        got = pg.evaluate("""() => { const e = document.querySelector('#root .card'); const s = getComputedStyle(e); return { bg: s.backgroundColor, ink: s.color, val: e.getAttribute('data-card-color'), cur: document.querySelector('#root .color-current').innerText.trim(), pressed: document.querySelectorAll('#root [data-action=\"card-color\"][aria-pressed=\"true\"]').length, tick: document.querySelector('#root [data-action=\"card-color\"][aria-pressed=\"true\"]').textContent.trim() }; }""")
        want = [rgb(bg)[:3], rgb(ink)[:3]]
        if got["bg"] != "rgb(%d, %d, %d)" % tuple(want[0]) or got["ink"] != "rgb(%d, %d, %d)" % tuple(want[1]) or got["val"] != name or got["cur"] != name or got["pressed"] != 1 or got["tick"] != "✓":
            ok_c = False
            bad_c.append((name, got))
    check("B11 명함 컬러 9종 각각 카드 배경·글자·라벨·✓·aria-pressed 일치", ok_c, bad_c[:2])

    # 자유 HEX (텍스트 입력)
    pg.fill("#customHex", "#1b2430")
    pg.click("#customHexApply")
    pg.wait_for_timeout(120)
    cur = pg.evaluate("""() => { const e = document.querySelector('#root .card'); const s = getComputedStyle(e); return { bg: s.backgroundColor, ink: s.color, label: document.querySelector('#root .color-current').innerText.trim(), val: document.querySelector('#root .color-current').getAttribute('data-current-card-color'), pressed: document.querySelectorAll('#root [data-action=\"card-color\"][aria-pressed=\"true\"]').length, ticks: Array.from(document.querySelectorAll('#root [data-action=\"card-color\"]')).filter(b => b.textContent.trim() === '✓').length, cl: e.style.getPropertyValue('--cl').trim(), fieldsBorder: getComputedStyle(e.querySelector('.fields')).borderTopColor }; }""")
    check("B12 자유 HEX: 라벨 'Custom (#1B2430)' 대문자 · 배경 #1B2430 · 글자 흰색", cur["label"] == "Custom (#1B2430)" and cur["val"] == "#1B2430" and cur["bg"] == "rgb(27, 36, 48)" and cur["ink"] == "rgb(255, 255, 255)", cur)
    check("B13 자유 HEX 선택 시 프리셋 ✓·aria-pressed 모두 해제", cur["pressed"] == 0 and cur["ticks"] == 0, cur)
    check("B14 자유 색 구분선 = 글자색+55 (#FFFFFF55) · fields border-top 에 반영", cur["cl"] == "#FFFFFF55" and cur["fieldsBorder"].replace(" ", "") == "rgba(255,255,255,0.333)", cur)

    # 밝은 자유 색 → 검정 글자
    pg.evaluate("""() => { const e = document.querySelector('#customColor'); e.value = '#f7efc9'; e.dispatchEvent(new Event('change', { bubbles: true })); }""")
    pg.wait_for_timeout(120)
    light = pg.evaluate("""() => { const e = document.querySelector('#root .card'); const s = getComputedStyle(e); return { bg: s.backgroundColor, ink: s.color, label: document.querySelector('#root .color-current').innerText.trim() }; }""")
    check("B15 밝은 자유 색 #f7efc9 → 대문자 라벨 · 자동 검정 글자", light["label"] == "Custom (#F7EFC9)" and light["bg"] == "rgb(247, 239, 201)" and light["ink"] == "rgb(0, 0, 0)", light)

    # HEX 검증 (클라이언트)
    bad_inputs = ["#12345", "#1234567", "123456", "zzzzzz", "#GGGGGG", "red"]
    ok_v, seen = True, []
    for bad in bad_inputs:
        pg.fill("#customHex", bad)
        pg.click("#customHexApply")
        pg.wait_for_timeout(50)
        err = c.el("#customHexError").inner_text().strip()
        val = c.attr("#root .card", "data-card-color")
        if "6자리 HEX" not in err or val != "#F7EFC9":
            ok_v = False
            seen.append((bad, err, val))
    check("B16 잘못된 HEX 6종 거부: 오류 표시 · 색 변경 없음", ok_v, seen[:3])
    valid = pg.evaluate("() => ['#000000','#ffffff','#aBc123','#ABCDEF'].every(v => TasteCardV3.Theme.isValidHex(v)) && ['#12345','123456','#1234567','#abcdeg',''].every(v => !TasteCardV3.Theme.isValidHex(v)) && TasteCardV3.Theme.normalizeHex('#aBc123') === '#ABC123'")
    check("B17 HEX 정규식 ^#[0-9A-Fa-f]{6}$ 검증 · 대문자 정규화", valid)

    # 지속성 + 저장 키 분리
    pg.locator('#root [data-action="card-color"][data-value="Burgundy"]').click()
    pg.wait_for_timeout(120)
    keys = pg.evaluate("""() => ({ keys: TasteCardV3.Theme.KEYS, app: JSON.parse(localStorage.getItem(TasteCardV3.Theme.KEYS.appTheme) || '{}'), card: JSON.parse(localStorage.getItem(TasteCardV3.Theme.KEYS.cardColor) || '{}'), room: JSON.parse(localStorage.getItem(TasteCardV3.Theme.KEYS.roomCardColor) || '{}') })""")
    check("B18 저장 키 분리(appTheme / cardColor / roomCardColor) · cardColor a=Burgundy",
          len(set(keys["keys"].values())) == 3 and keys["card"].get("a") == "Burgundy" and keys["app"].get("a") == "Obsidian", keys)
    c.show("card")
    check("B19 화면 이동 뒤에도 Burgundy 유지", c.attr("#root .card", "data-card-color") == "Burgundy" and c.css("#root .card", "backgroundColor") == "rgb(74, 22, 34)")
    c.reload()
    check("B20 새로고침 뒤에도 Burgundy 유지(localStorage → 어댑터 복원)", c.attr("#root .card", "data-card-color") == "Burgundy" and c.css("#root .card", "backgroundColor") == "rgb(74, 22, 34)", c.attr("#root .card", "data-card-color"))
    check("B21 앱 테마(Obsidian) 와 명함 컬러(Burgundy) 독립", pg.evaluate("document.documentElement.dataset.appTheme") == "Obsidian" and c.css("#root .card", "backgroundColor") == "rgb(74, 22, 34)")

    # 앱 테마를 바꿔도 명함 컬러 불변 / 명함 컬러를 바꿔도 앱 테마 불변
    c.show("settings")
    pg.locator('#root [data-action="app-theme"][data-value="Obsidian"]').click()
    pg.wait_for_timeout(50)
    pg.locator('#root [data-action="app-theme"][data-value="Deep Teal"]').click()
    pg.wait_for_timeout(60)
    c.show("card")
    check("B22 앱 테마 변경에도 내 명함 컬러 불변", c.css("#root .card", "backgroundColor") == "rgb(74, 22, 34)" and pg.evaluate("document.documentElement.dataset.appTheme") == "Deep Teal")
    c.show("theme")
    pg.locator('#root [data-action="card-color"][data-value="Forest Green"]').click()
    pg.wait_for_timeout(100)
    acc = pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()")
    check("B23 명함 컬러 변경에도 앱 테마(Deep Teal accent) 불변", acc == "#23696B" and c.css("#root .card", "backgroundColor") == "rgb(38, 75, 62)", acc)

    # 옛 카드 테마 호환(하위 호환)
    legacy = pg.evaluate("""() => { const T = TasteCardV3.Theme; const f = (v, th) => { const r = T.resolveCardColor(v, th); return [r.name, r.value, r.bg, r.ink, r.line]; };
      return { navy: f('navy'), legacyIvory: f(undefined, 'ivory'), legacyObs: f(undefined, 'obsidian'), bogus: f('not-a-color', undefined), badHex: f('#12345'), empty: f(null, null), appBogus: T.resolveAppTheme('no-such-theme').name, appEmpty: T.resolveAppTheme(undefined).name, domLegacy: TasteCardV3.CardView.colorOf({ card: { nameKo: '가상', theme: 'obsidian' } }).value, domLegacyIvory: TasteCardV3.CardView.colorOf({ card: { nameKo: '가상', theme: 'ivory' } }).value }; }""")
    check("B24 하위 호환: 레거시 theme('ivory'→Ivory, 'obsidian'→Obsidian) · 잘못된 값은 Ivory 로 안전 폴백",
          legacy["legacyIvory"][0] == "Ivory" and legacy["legacyIvory"][2] == "#FFFDF8" and legacy["legacyObs"][0] == "Obsidian"
          and legacy["bogus"][0] == "Ivory" and legacy["badHex"][0] == "Ivory" and legacy["empty"][0] == "Ivory"
          and legacy["domLegacy"] == "Obsidian" and legacy["domLegacyIvory"] == "Ivory", legacy)
    check("B25 앱 테마 알 수 없는 값 → Deep Teal 폴백", legacy["appBogus"] == "Deep Teal" and legacy["appEmpty"] == "Deep Teal", legacy)
    c.close()


# ============================================================
# C. WCAG 대비 · 의미 색상 고정
# ============================================================
def sec_c(browser):
    section("C. WCAG 대비(4.5:1) · 상대휘도 0.179 · 의미 색상 고정")
    c = Ctx(browser)
    pg = c.page
    res = pg.evaluate("""() => {
      const T = TasteCardV3.Theme;
      const cardPresets = T.CARD_COLORS.map(t => ({ name: t.name, ratio: +T.contrastRatio(t.bg, t.ink).toFixed(2), line: t.line }));
      const appThemes = T.APP_THEMES.map(t => ({ name: t.name, bgInk: +T.contrastRatio(t.bg, t.ink).toFixed(2), paperInk: +T.contrastRatio(t.paper, t.ink).toFixed(2), accentOn: +T.contrastRatio(t.accent, t.on).toFixed(2) }));
      const samples = ['#000000','#FFFFFF','#777777','#808080','#7F7F7F','#808080','#B4B4B4','#C0C0C0','#1B2430','#F7EFC9','#23696B','#264B3E','#4A1622','#E6EADD','#123456','#FEDCBA'];
      const custom = samples.map(x => ({ x, ink: T.inkFor(x), ratio: +T.contrastRatio(x, T.inkFor(x)).toFixed(2) }));
      const boundary = [0.175, 0.179, 0.18, 0.185].map(L => { T.relativeLuminance = T.relativeLuminance; return L > 0.179 ? '#000000' : '#FFFFFF'; });
      return { cardPresets, appThemes, custom, minCustom: Math.min(...custom.map(o => o.ratio)), allergyBadge: +T.contrastRatio('#8C2B1D', '#FFFFFF').toFixed(2), warnOnPaper: +T.contrastRatio('#B64A35', '#FFFDF8').toFixed(2) };
    }""")
    check("C1 명함 프리셋 9종 배경↔글자 대비 모두 ≥4.5:1", all(x["ratio"] >= 4.5 for x in res["cardPresets"]), res["cardPresets"])
    check("C2 앱 테마 8종 bg↔ink · paper↔ink · accent↔on 모두 ≥4.5:1", all(x["bgInk"] >= 4.5 and x["paperInk"] >= 4.5 and x["accentOn"] >= 4.5 for x in res["appThemes"]), res["appThemes"])
    check("C3 자유 색 16종: 상대휘도 >0.179 → 검정, 그 외 흰색 · 모든 대비 ≥4.5 (최소 %.2f)" % res["minCustom"], res["minCustom"] >= 4.5 and all(x["ratio"] >= 4.5 for x in res["custom"]), res["custom"])
    check("C4 알레르기 배지 #8C2B1D↔흰 글자 대비 ≥4.5 · 경고 #B64A35≥4.5", res["allergyBadge"] >= 4.5 and res["warnOnPaper"] >= 4.5, res)

    # DOM 에서 의미 색상 고정 확인 (Obsidian 테마 + Forest Green 명함)
    c.show("theme")
    pg.locator('#root [data-action="card-color"][data-value="Forest Green"]').click()
    pg.wait_for_timeout(100)
    c.show("settings")
    pg.locator('#root [data-action="app-theme"][data-value="Obsidian"]').click()
    pg.wait_for_timeout(60)
    c.show("room", {"slug": "demo-room-1"})
    pg.locator('#root [data-room-tab="taste"]').click()
    pg.wait_for_timeout(120)
    sem = pg.evaluate("""() => { const b = document.querySelector('.badge-allergy'); const w = document.querySelector('.panel.warn'); const bs = b ? getComputedStyle(b) : null; const ws = w ? getComputedStyle(w) : null; return { badgeBg: bs && bs.backgroundColor, badgeInk: bs && bs.color, warnBorder: ws && ws.borderLeftColor, warnWidth: ws && ws.borderLeftWidth }; }""")
    check("C5 Obsidian + 명함 컬러에서도 알레르기 배지 #8C2B1D/흰 글자 고정", sem["badgeBg"] == "rgb(140, 43, 29)" and sem["badgeInk"] == "rgb(255, 255, 255)", sem)
    check("C6 경고 패널 왼쪽 테두리 #B64A35 (4px) 고정", sem["warnBorder"] == "rgb(182, 74, 53)" and sem["warnWidth"] == "4px", sem)
    c.close()


# ============================================================
# D. 팔로우 / 네트워크
# ============================================================
def sec_d(browser):
    section("D. 팔로우/네트워크 (6상태 · 맞팔로우 요청 · 승인/거절 · 토스트 유지)")
    c = Ctx(browser)
    pg = c.page

    st = pg.evaluate("""() => ['none','follower','pending_out','pending_in','following','mutual'].map(r => { const d = TasteCardV3.Relationship.describe(r); return [r, d.status, d.label, d.route]; })""")
    want = [["none", "아직 팔로우하지 않은 사람", "팔로우 요청", "send"], ["follower", "나를 팔로우하는 사람", "맞팔로우 요청", "send"],
            ["pending_out", "승인 대기 중", "요청 보냄", "sent"], ["pending_in", "받은 팔로우 요청", "받은 요청 보기", "inbox"],
            ["following", "내가 팔로우하는 사람", "팔로잉 ✓", "view"], ["mutual", "서로 팔로우하는 사람", "서로 팔로잉 ✓", "view"]]
    check("D1 6가지 관계 상태 문구·버튼·라우트 정확", st == want, st)

    # 검색: follower(c) 결과에서도 '맞팔로우 요청' 문구 (UX 2)
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "박서연")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(200)
    stext = c.text()
    btn_labels = pg.evaluate("Array.from(document.querySelectorAll('#root article button')).map(b => b.textContent.trim())")
    check("D2 검색 목록: follower → '나를 팔로우하는 사람' + '맞팔로우 요청' 버튼", "나를 팔로우하는 사람" in stext and "맞팔로우 요청" in btn_labels, btn_labels)
    # 프로필 보기 → person 최소 정보 + 맞팔로우 요청
    pg.locator('#root article').get_by_role("button", name="프로필 보기", exact=True).click()
    pg.wait_for_timeout(150)
    pt = c.text()
    pbtns = pg.evaluate("Array.from(document.querySelectorAll('#root button')).map(b => b.textContent.trim())")
    check("D3 승인 전 프로필: 이름·@handle·안내문만 (PRIVATE PALATE/취향 필드 없음) · '맞팔로우 요청'",
          "박서연" in pt and "@demo_c" in pt and "기본 취향 명함은 승인 후 열람할 수 있습니다." in pt and "맞팔로우 요청" in pbtns
          and pg.locator("#root .card").count() == 0 and "PRIVATE PALATE" not in pt and "LIKES" not in pt, pt[:200])
    check("D4 상세(person)에서도 '나를 팔로우하는 사람' + '맞팔로우 요청' (검색 목록과 문구 통일)",
          "나를 팔로우하는 사람" in pt and pbtns.count("맞팔로우 요청") == 1 and pbtns.count("팔로우 요청") == 0, pbtns)

    # 검색 → 이도윤(이름 검색 꺼짐) → ID 검색으로 신원·관계만
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "이도윤")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(200)
    check("D5 이름 검색 비허용(d) → 이름으로 0건", "검색 결과 없음" in c.text())
    pg.fill('#root input[aria-label="이름 또는 ID"]', "@demo_d")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(200)
    dt = c.text()
    check("D6 ID 검색 → 1건(가상테스터A→이도윤 · 신원·관계만, 취향 없음)", "이도윤" in dt and "@demo_d" in dt and "아직 팔로우하지 않은 사람" in dt and "스페인" not in dt and "타파스" not in dt, dt)

    # 팔로우 요청 작성 → 보낸 요청
    pg.locator('#root article').get_by_role("button", name="팔로우 요청", exact=True).click()
    pg.wait_for_timeout(150)
    send_t = c.text()
    checks = pg.evaluate("Array.from(document.querySelectorAll('#root fieldset input[type=checkbox]')).map(i => i.checked)")
    check("D7 요청 작성 화면: 제목 · 선택 공개(연락처/알레르기) 기본 꺼짐 · sourceGathering 없음",
          "이도윤님에게 팔로우 요청" in send_t and checks == [False, False] and "PRIVATE PALATE" in send_t, (send_t[:120], checks))
    pg.fill('#root input[aria-label="인사말"]', "가상 인사말")
    c.click("팔로우 요청 보내기", wait=250)
    check("D8 요청 보내기 → 보낸 요청 화면 + 토스트", pg.evaluate("window.__tc3App.state.mode") == "sent" and "보낸 요청" in c.text() and "이도윤" in c.text() and "대기 중" in c.text() and "요청을 보냈습니다." in c.status(), (c.status(), c.text()[:100]))
    opts = pg.evaluate("Array.from(document.querySelectorAll('#root select option')).map(o => o.textContent.trim())")
    check("D9 보낸 요청 상태 필터 6종 · counts 표시", len(opts) == 6 and opts[0] == "전체" and any("대기 중 (1)" in o for o in opts), opts)

    # 받은 요청 승인 (d 로 전환)
    c.set_actor("d", "이도윤")
    pg.locator('#top button[data-mode="following"]').click()
    pg.wait_for_timeout(200)
    badge = pg.locator('#top button[data-mode="following"]').inner_text()
    check("D10 받은 요청 배지: d 의 명함첩 (1) · 요청 (1)", "명함첩 (1)" in badge and "(1)" in pg.locator('#sub button[data-sub="inbox"]').inner_text(), badge)
    pg.locator('#sub button[data-sub="inbox"]').click()
    pg.wait_for_timeout(200)
    inb = c.text()
    inb_btns = pg.evaluate("Array.from(document.querySelectorAll('#root .tc3-panel button')).map(b => b.textContent.trim())")
    check("D11 받은 요청: 요청자 카드(연락처·알레르기 미공개) · 소개글 표시", "가상테스터A" in inb and "가상 인사말" in inb and "미공개" in inb and "승인" in inb_btns and "거절" in inb_btns and "차단" in inb_btns, (inb[:200], inb_btns))
    pg.locator('#root .tc3-panel').get_by_role("button", name="승인", exact=True).click()
    pg.wait_for_timeout(120)
    dlg = pg.locator("dialog").inner_text()
    check("D12 승인 확인 다이얼로그 문구", "팔로우 승인" in dlg and "선택한 공개 범위로 승인할까요?" in dlg, dlg)
    c.click_confirm()
    pg.wait_for_timeout(200)
    check("D13 승인 후 상대별 공개 관리로 이동 · 토스트 유지", pg.evaluate("window.__tc3App.state.mode") == "permissions" and "상대별 공개 관리" in c.text() and "승인 완료" in c.status(), (pg.evaluate("window.__tc3App.state.mode"), c.status()))

    # a 로 전환 → view d (following)
    c.set_actor("a", "가상테스터A")
    c.show("view", {"target": TARGET_D})
    vt = c.text()
    check("D14 승인 뒤 a→d view: d 의 저장 색(Sand) 카드 + '내가 팔로우하는 사람' + '팔로잉 ✓'",
          pg.locator("#root .card").count() == 1 and "이도윤" in vt and "내가 팔로우하는 사람" in vt and "팔로잉 ✓" in vt
          and c.attr("#root .card", "data-card-color") == "Sand" and c.css("#root .card", "backgroundColor") == "rgb(234, 223, 200)", vt[:160])

    # 팔로우 종료 → Archive + 토스트 유지 (UX 1) — mutual 인 b 로
    c.show("view", {"target": TARGET_B})
    check("D15 view(b): '서로 팔로우하는 사람' + strong '서로 팔로잉 ✓'", "서로 팔로우하는 사람" in c.text() and pg.locator("#root .relationship-bar strong").inner_text().strip() == "서로 팔로잉 ✓")
    rel = pg.evaluate("""() => { const b = document.querySelector('#root .card .relationship-bar'); if (!b) return null; const card = b.closest('.card'); const h = card && card.querySelector('h2'); return { inCard: !!card, afterName: !!h && h.nextElementSibling === b, btnH: b.querySelector('button') ? Math.round(b.querySelector('button').getBoundingClientRect().height) : null }; }""")
    check("D15b 관계 바는 이름(h2) 바로 아래 카드 안에 배치 · 버튼이 있으면 높이 ≥44px", rel and rel["inCard"] and rel["afterName"] and (rel["btnH"] is None or rel["btnH"] >= 44), rel)
    pg.locator("#root details summary").click()
    pg.wait_for_timeout(50)
    pg.locator("#root details").get_by_role("button", name="팔로우 종료", exact=True).click()
    pg.wait_for_timeout(100)
    dlg2 = pg.locator("dialog").inner_text()
    check("D16 팔로우 종료 확인 문구: '동의된 기본 명함은 Archive에 남습니다.'", "팔로우 종료" in dlg2 and "동의된 기본 명함은 Archive에 남습니다." in dlg2, dlg2)
    c.click_confirm()
    pg.wait_for_timeout(250)
    check("D17 팔로우 종료 → Archive 이동 + 토스트가 화면 이동 뒤에도 유지 (UX 1)",
          pg.evaluate("window.__tc3App.state.mode") == "archive" and pg.locator("#root h1").inner_text().strip() == "Archive"
          and "팔로우 종료 완료" in c.status() and "홍길동" in c.text(), (pg.evaluate("window.__tc3App.state.mode"), c.status()))
    arch = c.text()
    check("D18 Archive 에 b 의 보존 명함(Navy 색 · 개인 메모 · 그룹 · 연락처/알레르기 없음)",
          pg.locator("#root .card").count() == 1 and c.attr("#root .card", "data-card-color") == "Navy"
          and "다음 모임에는 내가 와인을 준비하기." in arch and "와인" in arch
          and "ALLERGY" not in arch and "CONTACT" not in arch and pg.locator("#root .badge-allergy").count() == 0, arch[:200])
    # 명함첩에서 제거 · 직접 view 열람 불가 · 검색 최소화
    c.show("following")
    pg.wait_for_timeout(500)
    check("D19 팔로우 종료 뒤 명함첩에서 b 제거(팔로잉: 이도윤 1명 · 홍길동 없음)", "1명" in c.text() and "홍길동" not in c.text() and "이도윤" in c.text(), c.text()[:400])
    c.show("view", {"target": TARGET_B})
    check("D20 팔로우 종료 뒤 직접 view → '열람할 수 없습니다.'", "열람할 수 없습니다." in c.text())
    c.show("person", {"target": TARGET_B})
    check("D21 팔로우 종료 뒤 person(b) 최소 정보(follower 상태 · 카드 없음)", "홍길동" in c.text() and "나를 팔로우하는 사람" in c.text() and pg.locator("#root .card").count() == 0 and "PRIVATE PALATE" not in c.text())

    # 맞팔로우 요청 → 승인 → mutual. Archive 삭제 확인
    pg.locator("#root").get_by_role("button", name="맞팔로우 요청", exact=True).first.click()
    pg.wait_for_timeout(150)
    check("D22 follower 상태에서 '맞팔로우 요청' → 요청 작성 화면", pg.evaluate("window.__tc3App.state.mode") == "send" and "홍길동님에게 팔로우 요청" in c.text())
    c.click("팔로우 요청 보내기", wait=250)
    c.set_actor("b", "홍길동")
    pg.locator('#top button[data-mode="following"]').click()
    pg.wait_for_timeout(200)
    pg.locator('#sub button[data-sub="inbox"]').click()
    pg.wait_for_timeout(200)
    og = pg.locator('#root .tc3-panel').get_by_role("button", name="승인", exact=True)
    check("D23 b 받은 요청에 a 의 맞팔 요청 도착", og.count() == 1 and "가상테스터A" in c.text())
    og.click()
    pg.wait_for_timeout(100)
    c.click_confirm()
    pg.wait_for_timeout(200)
    c.set_actor("a", "가상테스터A")
    c.show("view", {"target": TARGET_B})
    check("D24 맞팔 승인 뒤 다시 mutual ('서로 팔로잉 ✓')", "서로 팔로우하는 사람" in c.text() and "서로 팔로잉 ✓" in c.text())
    c.show("archive")
    check("D25 다시 승인되면 Archive 의 b 스냅샷 정리(목록 비어 있음)", "목록이 비어 있습니다." in c.text() and pg.locator("#root .card").count() == 0, c.text()[:100])

    # 30일 재요청 제한 · 90일 이력 보관 (어댑터 단위 · 가상 시계)
    lim = pg.evaluate("""async () => {
      const S = window.TasteCardV3.MemoryAdapter;
      let t = Date.parse('2026-12-20T00:00:00Z');
      const seed = JSON.parse(JSON.stringify(window.TasteCardV3.App.SEED));
      const db = S.create(seed, { now: () => t });
      const r = await db.adapter('a').requests.send({ targetUserId: 'd', intro: {}, requestDisclosure: {} });
      await db.adapter('d').requests.respond(r.id, 'reject');
      let blocked = null;
      try { await db.adapter('a').requests.send({ targetUserId: 'd', intro: {}, requestDisclosure: {} }); } catch (e) { blocked = e.code; }
      t += 29 * 86400000;
      let stillBlocked = null;
      try { await db.adapter('a').requests.send({ targetUserId: 'd', intro: {}, requestDisclosure: {} }); } catch (e) { stillBlocked = e.code; }
      t += 2 * 86400000;
      const r2 = await db.adapter('a').requests.send({ targetUserId: 'd', intro: {}, requestDisclosure: {} });
      const sentAccepted = await (async () => { const x = await db.adapter('d').requests.respond(r2.id, 'accept'); return x.status; })();
      // b -> a 승인 요청 하나 더 만든 뒤 90일 경과 정리 확인
      const r3 = await db.adapter('b').requests.send({ targetUserId: 'c', intro: {}, requestDisclosure: {} });
      await db.adapter('c').requests.respond(r3.id, 'reject');
      t += 91 * 86400000;
      const list = await db.adapter('c').requests.list({ direction: 'in', limit: 20 });
      return { blocked, stillBlocked, allowedAfter30: r2.status, sentAccepted, remainingAfter90: list.items.length, counts: list.counts };
    }""")
    check("D26 30일 재요청 제한(retry_later) · 30일 경과 뒤 재요청 가능", lim["blocked"] == "retry_later" and lim["stillBlocked"] == "retry_later" and lim["allowedAfter30"] == "pending" and lim["sentAccepted"] == "accepted", lim)
    check("D27 종결 요청 이력 90일 보관 뒤 정리(91일 → 0건)", lim["remainingAfter90"] == 0, lim)

    # 거절 흐름 UI: a → d 재요청 후 d 가 거절
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "이도윤")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(120)
    check("D28 승인된 d 는 이름 검색 비허용이어도? (이름 0건 유지)", "검색 결과 없음" in c.text())
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "@demo_d")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(300)
    dt2 = c.text()
    btns2 = pg.evaluate("Array.from(document.querySelectorAll('#root .tc3-panel button')).map(b => b.textContent.trim())")
    check("D29 ID 검색 결과 d 의 관계는 '내가 팔로우하는 사람' · 버튼 '팔로잉 ✓'", "내가 팔로우하는 사람" in dt2 and "팔로잉 ✓" in btns2, (dt2[:200], btns2))
    c.show("view", {"target": TARGET_D})
    pg.locator("#root details summary").click()
    pg.wait_for_timeout(50)
    pg.locator("#root details").get_by_role("button", name="차단", exact=True).click()
    pg.wait_for_timeout(100)
    c.click_confirm()
    pg.wait_for_timeout(200)
    check("D30 상세 '더보기'에서 차단 → 명함첩 이동 + 토스트", pg.evaluate("window.__tc3App.state.mode") == "following" and "차단 완료" in c.status())
    c.close()


# ============================================================
# E. 명함첩 / 검색 / 이름 검색 opt-out
# ============================================================
def sec_e(browser):
    section("E. 명함첩 · 검색 · 그룹/메모 · 이름 검색 opt-out")
    c = Ctx(browser)
    pg = c.page

    pg.locator('#top button[data-mode="following"]').click()
    pg.wait_for_timeout(200)
    pg.locator('#sub button[data-sub="following"]').click()
    pg.wait_for_timeout(200)
    t0 = c.text()
    minis = pg.evaluate("Array.from(document.querySelectorAll('#root .mini-card')).map(m => [m.getAttribute('data-card-color'), getComputedStyle(m).backgroundColor])")
    check("E1 저장한 명함 목록(팔로잉 1명) · b 의 저장 색(Navy) 견본", "저장한 명함" in t0 and "1명" in t0 and "홍길동" in t0 and minis == [["Navy", "rgb(22, 35, 61)"]], (t0[:120], minis))
    # 팔로워 탭
    pg.locator('#root .tabs').get_by_role("button", name="팔로워", exact=True).click()
    pg.wait_for_timeout(200)
    ft = c.text()
    fbtns = pg.evaluate("Array.from(document.querySelectorAll('#root article button')).map(b => b.textContent.trim())")
    check("E2 팔로워 목록(2명 · 박서연) · 프로필 보기/공개 관리/팔로워 제거", "팔로워" in ft and "박서연" in ft and "2명" in ft and fbtns[:3] == ["프로필 보기", "공개 관리", "팔로워 제거"], fbtns)
    # 공개 관리 진입 (박서연 대상)
    pg.locator('#root article', has_text="박서연").get_by_role("button", name="공개 관리", exact=True).click()
    pg.wait_for_timeout(180)
    check("E3 공개 관리 대상자 이름·ID 표시 (가상테스터A (가상) · @demo_a 등)", "상대별 공개 관리" in c.text() and "박서연 · @demo_c" in c.text(), c.text()[:100])
    c.click("선택 공개 모두 철회", wait=200)
    check("E4 '선택 공개 모두 철회' → 저장 완료 토스트 · 체크 해제", "선택 공개 모두 철회 완료" in c.status() and c.status() != "")
    c.click("팔로워 목록으로 돌아가기", wait=200)

    # 팔로잉 탭: 그룹 만들기·필터·검색(포커스 유지·공백 정리)·정렬
    pg.locator('#root .tabs').get_by_role("button", name="팔로잉", exact=True).click()
    pg.wait_for_timeout(200)
    pg.fill('#root input[aria-label="새 그룹 이름"]', "여행")
    c.click("그룹 만들기", wait=250)
    check("E5 그룹 '여행' 생성 (그룹 목록 반영)", "여행" in c.text())
    # 와인 그룹 필터(1명 b) → 여행 그룹 필터(0명)
    pg.locator('#root input[aria-label="와인 그룹 필터"]').check()
    pg.wait_for_timeout(80)
    check("E6 그룹 필터(와인 → 1명)", "1명" in c.text() and "홍길동" in c.text())
    pg.locator('#root input[aria-label="와인 그룹 필터"]').uncheck()
    pg.locator('#root input[aria-label="여행 그룹 필터"]').check()
    pg.wait_for_timeout(80)
    check("E7 그룹 필터(여행 → 0명)", "0명" in c.text() and "홍길동" not in c.text())
    pg.locator('#root input[aria-label="여행 그룹 필터"]').uncheck()
    pg.wait_for_timeout(80)

    inp = pg.locator('#root input[aria-label="명함 검색"]')
    inp.click()
    inp.type("  홍길동 ")
    pg.wait_for_timeout(120)
    focused = pg.evaluate("document.activeElement === document.querySelector('#root input[aria-label=\"명함 검색\"]')")
    check("E8 검색 입력 중 공백 정리 매칭(1명) · 입력 포커스 유지", "1명" in c.text() and "홍길동" in c.text() and focused)
    inp.fill("없는이름")
    pg.wait_for_timeout(80)
    check("E9 없는 이름 → 0명", "0명" in c.text() and "홍길동" not in c.text())
    inp.fill("")
    pg.wait_for_timeout(80)

    # 개인 메모·그룹 저장 (following 목록)
    ta = pg.locator('#root textarea[aria-label="개인 메모"]')
    ta.fill("가상 메모 — 와인 준비 담당")
    pg.locator('#root input[aria-label="와인 그룹"]').check()
    c.click("메모·그룹 저장", wait=180)
    st_text = pg.locator('#root [role="status"]').inner_text()
    check("E10 개인 메모·그룹 저장 완료 피드백", "개인 메모·그룹 저장 완료" in st_text, st_text)
    # 상세(view)에서 개인 메모 저장·재진입 유지
    c.show("view", {"target": TARGET_B})
    pg.wait_for_timeout(120)
    ta2 = pg.locator('#root textarea[aria-label="개인 메모"]')
    check("E11 상대 명함 상세에 나만의 기록(개인 메모·그룹) 이전 값 유지", ta2.input_value() == "가상 메모 — 와인 준비 담당" and pg.locator('#root input[aria-label="와인 그룹"]').is_checked(), ta2.input_value())
    ta2.fill("상세 화면에서 저장한 가상 메모")
    c.click("메모 저장", wait=200)
    check("E12 상세에서 개인 메모 저장 → 완료 피드백·토스트", "저장 완료" in pg.locator('#root [data-section="personal-record"] [role="status"]').inner_text() or "저장 완료" in c.status(), c.status())
    c.show("following")
    pg.wait_for_timeout(150)
    check("E13 재진입 뒤에도 상세에서 저장한 메모 유지", pg.locator('#root textarea[aria-label="개인 메모"]').input_value() == "상세 화면에서 저장한 가상 메모")
    # 정렬 옵션
    opts = pg.evaluate("Array.from(document.querySelectorAll('#root select[aria-label=\"정렬\"] option')).map(o => o.textContent.trim())")
    check("E14 정렬 옵션 3종(이름순/최근 추가/최근 업데이트)", opts == ["이름순", "최근 추가", "최근 업데이트"], opts)

    # 이름 검색 opt-out (내 설정을 끄면 다른 사람이 내 이름으로 못 찾음)
    c.show("settings")
    pg.wait_for_timeout(120)
    cb = pg.locator('#root input[aria-label="이름 검색 허용 (ID 검색은 유지)"]')
    check("E15 설정: 이름 검색 허용 기본 체크 · Archive 보존 허용 기본 체크(a)", cb.is_checked() and pg.locator('#root input[aria-label="Archive 보존 허용"]').is_checked())
    cb.uncheck()
    c.click("개인정보 설정 저장", wait=200)
    check("E16 개인정보 설정 저장 완료 피드백", "개인정보 설정 저장 완료" in pg.locator('#root [data-section="privacy"] [role="status"]').inner_text())
    c.show("card")
    c.show("settings")
    pg.wait_for_timeout(150)
    check("E16b 개인정보 설정 재진입 유지(이름 검색 허용 꺼짐 · Archive 보존 허용 켜짐)", pg.locator('#root input[aria-label="이름 검색 허용 (ID 검색은 유지)"]').is_checked() is False and pg.locator('#root input[aria-label="Archive 보존 허용"]').is_checked() is True)
    c.set_actor("b", "홍길동")
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "가상테스터A")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(200)
    check("E17 a 이름 검색 끔 → b 로 '가상테스터A' 이름 검색 0건", "검색 결과 없음" in c.text())
    pg.fill('#root input[aria-label="이름 또는 ID"]', "@demo_a")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(200)
    check("E18 @demo_a ID 검색 → 1건(신원·관계만)", "가상테스터A" in c.text() and "@demo_a" in c.text() and "프렌치" not in c.text())
    c.set_actor("a", "가상테스터A")
    c.show("settings")
    pg.wait_for_timeout(120)
    pg.locator('#root input[aria-label="이름 검색 허용 (ID 검색은 유지)"]').check()
    c.click("개인정보 설정 저장", wait=200)
    c.set_actor("b", "홍길동")
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "가상테스터A")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(200)
    check("E19 이름 검색 다시 켜면 ON 복원('가상테스터A' 1건)", "가상테스터A" in c.text() and "검색 결과 없음" not in c.text())
    c.close()


# ============================================================
# F. Archive · 개인 기록
# ============================================================
def sec_f(browser):
    section("F. Archive 색 스냅샷 · 보존 동의/철회 · 개인 기록")
    c = Ctx(browser)
    pg = c.page

    # a 가 b 를 언팔로우 (b archiveConsent true) → Archive 에 Navy 스냅샷
    c.show("view", {"target": TARGET_B})
    pg.locator("#root details summary").click()
    pg.locator("#root details").get_by_role("button", name="팔로우 종료", exact=True).click()
    pg.wait_for_timeout(80)
    c.click_confirm()
    pg.wait_for_timeout(220)
    check("F1 Archive 보존 카드 = 언팔로우 시점 색(Navy)", c.attr("#root .card", "data-card-color") == "Navy" and c.css("#root .card", "backgroundColor") == "rgb(22, 35, 61)")

    # b 가 개인 명함 컬러를 Rose 로 바꿔도 Archive 스냅샷은 Navy 유지
    c.set_actor("b", "홍길동")
    c.show("theme")
    pg.locator('#root [data-action="card-color"][data-value="Rose"]').click()
    pg.wait_for_timeout(120)
    c.set_actor("a", "가상테스터A")
    c.show("archive")
    pg.wait_for_timeout(120)
    check("F2 b 가 개인 명함 컬러(Rose)를 바꿔도 Archive 카드는 Navy 스냅샷 유지", c.attr("#root .card", "data-card-color") == "Navy" and c.css("#root .card", "backgroundColor") == "rgb(22, 35, 61)", c.attr("#root .card", "data-card-color"))

    # a 가 b 에게 다시 맞팔 요청 → b 승인 → 승인된 팔로워(a) 화면에 b 의 새 색(Rose) 반영
    c.set_actor("a", "가상테스터A")
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "@demo_b")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(200)
    pg.locator('#root article').get_by_role("button", name="맞팔로우 요청", exact=True).first.click()
    pg.wait_for_timeout(120)
    c.click("팔로우 요청 보내기", wait=220)
    c.set_actor("b", "홍길동")
    pg.locator('#top button[data-mode="following"]').click()
    pg.wait_for_timeout(200)
    pg.locator('#sub button[data-sub="inbox"]').click()
    pg.wait_for_timeout(200)
    pg.locator('#root .tc3-panel').get_by_role("button", name="승인", exact=True).click()
    pg.wait_for_timeout(80)
    c.click_confirm()
    pg.wait_for_timeout(200)
    c.set_actor("a", "가상테스터A")
    c.show("view", {"target": TARGET_B})
    check("F3 개인 명함 컬러 변경(Rose)이 승인된 팔로워(a)의 상대 명함 상세에 반영", c.attr("#root .card", "data-card-color") == "Rose" and c.css("#root .card", "backgroundColor") == "rgb(247, 231, 228)", c.attr("#root .card", "data-card-color"))

    # 다시 언팔로우 후 보존 동의 철회 → Archive 노출 중단(이름·카드 값 없음)
    pg.locator("#root details summary").click()
    pg.locator("#root details").get_by_role("button", name="팔로우 종료", exact=True).click()
    pg.wait_for_timeout(80)
    c.click_confirm()
    pg.wait_for_timeout(220)
    check("F4 두 번째 Archive 스냅샷은 Rose", c.attr("#root .card", "data-card-color") == "Rose")
    c.set_actor("b", "홍길동")
    c.show("settings")
    pg.wait_for_timeout(120)
    pg.locator('#root input[aria-label="Archive 보존 허용"]').uncheck()
    c.click("개인정보 설정 저장", wait=200)
    c.set_actor("a", "가상테스터A")
    c.show("archive")
    pg.wait_for_timeout(150)
    at = c.text()
    check("F5 보존 동의 철회 → Archive 카드 즉시 파기(동의 철회로 삭제된 명함 · 이름/카드 값 없음)",
          "동의 철회로 삭제된 명함" in at and "동의 철회 · 보존 명함이 삭제되었습니다." in at and pg.locator("#root .card").count() == 0 and "홍길동" not in at, at[:160])

    # 보존 동의 없는 경우(d archiveConsent false) → not_consented 톰스톤
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "@demo_d")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(200)
    pg.locator('#root article').get_by_role("button", name="팔로우 요청", exact=True).first.click()
    pg.wait_for_timeout(120)
    c.click("팔로우 요청 보내기", wait=220)
    c.set_actor("d", "이도윤")
    pg.locator('#top button[data-mode="following"]').click()
    pg.wait_for_timeout(200)
    pg.locator('#sub button[data-sub="inbox"]').click()
    pg.wait_for_timeout(200)
    pg.locator('#root .tc3-panel').get_by_role("button", name="승인", exact=True).click()
    pg.wait_for_timeout(80)
    c.click_confirm()
    pg.wait_for_timeout(200)
    c.set_actor("a", "가상테스터A")
    c.show("view", {"target": TARGET_D})
    pg.locator("#root details summary").click()
    pg.locator("#root details").get_by_role("button", name="팔로우 종료", exact=True).click()
    pg.wait_for_timeout(80)
    c.click_confirm()
    pg.wait_for_timeout(220)
    lt = c.text()
    check("F6 보존 동의 없는 d 언팔로우 → '보존되지 않은 명함' · '보존 동의 없음' (값 미저장)",
          "보존되지 않은 명함" in lt and "보존 동의 없음 · 명함 값은 저장되지 않았습니다." in lt and pg.locator("#root .card").count() == 0 and "이도윤" not in lt, lt[:200])

    # 개인 기록: 새 컨텍스트에서 b 를 차단하면(Archive 삭제) 내 메모·그룹이 비공개 개인 기록으로 보임
    c.show("records")
    check("F7 개인 기록 화면(비공개 개인 기록 제목) 렌더", "비공개 개인 기록" in c.text())
    defaults = pg.evaluate("""async () => { const S = TasteCardV3.MemoryAdapter; const plain = JSON.parse(JSON.stringify(TasteCardV3.App.SEED)).map(u => { const x = JSON.parse(JSON.stringify(u)); delete x.archiveConsent; delete x.searchable; return x; }); const db = S.create(plain, { gatherings: [] }); const c = await db.adapter('a').archive.consent(); const p = await db.adapter('a').profile.get(); const r = await db.adapter('a').search.profiles({ query: '홍길동' }); return { allow: c.allowArchive, searchableDefaulted: p.searchable == null ? true : p.searchable, nameSearchHits: r.items.length }; }""")
    check("F7b 정책 기본값: Archive 보존 동의 기본 비허용(false) · 이름 검색 기본 허용(true)", defaults["allow"] is False and defaults["searchableDefaulted"] is True and defaults["nameSearchHits"] == 1, defaults)
    c.close()

    c3 = Ctx(browser)
    p3 = c3.page
    c3.show("view", {"target": TARGET_B})
    p3.locator("#root details summary").click()
    p3.locator("#root details").get_by_role("button", name="차단", exact=True).click()
    p3.wait_for_timeout(100)
    c3.click_confirm()
    p3.wait_for_timeout(220)
    p3.locator('#top button[data-mode="following"]').click()
    p3.wait_for_timeout(200)
    p3.locator('#sub button[data-sub="records"]').click()
    p3.wait_for_timeout(250)
    rt = c3.text()
    check("F8 차단 뒤 비공개 개인 기록에 내 메모·그룹 표시(메모 · 와인 · 그룹 해제 · 기록 삭제)",
          "다음 모임에는 내가 와인을 준비하기." in rt and "와인" in rt and "그룹 해제: 와인" in rt and "기록 삭제" in rt, rt[:240])
    p3.locator("#root").get_by_role("button", name="그룹 해제: 와인", exact=True).click()
    p3.wait_for_timeout(220)
    check("F9 그룹 해제 → 토스트 · 그룹만 제거(메모 유지)", "그룹 해제 완료" in c3.status() and "그룹 해제: 와인" not in c3.text() and "다음 모임에는 내가 와인을 준비하기." in c3.text(), c3.status())
    p3.locator("#root").get_by_role("button", name="기록 삭제", exact=True).click()
    p3.wait_for_timeout(100)
    c3.click_confirm()
    p3.wait_for_timeout(220)
    check("F10 기록 삭제 → 토스트 · 개인 기록 없음", "기록 삭제 완료" in c3.status() and "개인 기록이 없습니다." in c3.text(), (c3.status(), c3.text()[:120]))
    c3.close()


# ============================================================
# G. 차단 (모임 내 hide_cards 포함)
# ============================================================
def sec_g(browser):
    section("G. 차단 · 모임 내 차단 숨김 · 차단 사실 은닉")
    c = Ctx(browser)
    pg = c.page

    # a follows b (seed). a view b → 더보기 → 차단
    c.show("view", {"target": TARGET_B})
    pg.locator("#root details summary").click()
    pg.locator("#root details").get_by_role("button", name="차단", exact=True).click()
    pg.wait_for_timeout(100)
    dlg = pg.locator("dialog").inner_text()
    c.click_confirm()
    pg.wait_for_timeout(220)
    check("G1 상세에서 차단 → 확인 다이얼로그 · 완료 토스트 · 명함첩 이동", "차단" in dlg and "양쪽 명함과 Archive를 삭제합니다." in dlg and pg.evaluate("window.__tc3App.state.mode") == "following" and "차단 완료" in c.status())
    c.show("following")
    pg.wait_for_timeout(120)
    check("G2 차단 뒤 명함첩에서 숨김(0명)", "0명" in c.text() and "홍길동" not in c.text())
    c.show("search")
    pg.fill('#root input[aria-label="이름 또는 ID"]', "홍길동")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(150)
    r1 = "검색 결과 없음" in c.text()
    pg.fill('#root input[aria-label="이름 또는 ID"]', "@demo_b")
    pg.press('#root input[aria-label="이름 또는 ID"]', "Enter")
    pg.wait_for_timeout(150)
    check("G3 차단 상대 이름·ID 검색 모두 0건", r1 and "검색 결과 없음" in c.text())
    c.show("blocks")
    pg.wait_for_timeout(120)
    check("G4 차단 목록 화면에 홍길동 · '차단 해제' 버튼", "차단한 사용자" in c.text() and "홍길동" in c.text() and pg.locator('#root').get_by_role("button", name="차단 해제", exact=True).count() == 1)
    c.show("followers")
    pg.wait_for_timeout(150)
    check("G4b 차단 상대는 팔로워 목록에서도 숨김(박서연은 유지 · 홍길동 없음)", "박서연" in c.text() and "홍길동" not in c.text(), c.text()[:200])
    c.show("view", {"target": TARGET_B})
    check("G5 차단 상대 직접 view → '열람할 수 없습니다.'", "열람할 수 없습니다." in c.text())

    # 모임 내 차단: 새 컨텍스트에서 a 가 c(팔로워·모임원)를 차단
    c2 = Ctx(browser)
    p2 = c2.page
    p2.locator('#top button[data-mode="following"]').click()
    p2.wait_for_timeout(200)
    p2.locator('#sub button[data-sub="followers"]').click()
    p2.wait_for_timeout(200)
    p2.locator('#root article', has_text="박서연").get_by_role("button", name="공개 관리", exact=True).click()
    p2.wait_for_timeout(180)
    c2.click("차단", wait=120)
    c2.click_confirm()
    p2.wait_for_timeout(220)
    check("G6 팔로워 공개 관리에서 차단 → 팔로워 목록 이동 + 차단 완료 토스트", p2.evaluate("window.__tc3App.state.mode") == "followers" and "차단 완료" in c2.status(), c2.status())

    c2.show("gatherings")
    p2.wait_for_timeout(120)
    check("G7 차단해도 모임 목록 인원수 유지(3명 참여 · 진행 중 · 주최자)", "와인 모임 (가상)" in c2.text() and "3명" in c2.text() and "진행 중 · 주최자 · 3명" in c2.text(), c2.text()[:160])
    c2.show("room", {"slug": "demo-room-1"})
    p2.wait_for_timeout(150)
    rt = c2.text()
    access = p2.evaluate("Array.from(document.querySelectorAll('#root .room-attendee')).map(e => [e.textContent.trim(), e.getAttribute('data-access')])")
    card_ids = p2.evaluate("Array.from(document.querySelectorAll('#root .card[data-user-id]')).map(e => e.getAttribute('data-user-id'))")
    check("G8 모임방 인원·참석자 유지(3명) · 내가 차단한 사용자 표시", "3명 참여" in rt and access == [["가상테스터A", "visible"], ["홍길동", "visible"], ["박서연 · 내가 차단한 사용자", "blocked_by_me"]], access)
    check("G9 차단 상대(c) 명함은 모임 공개 명함에서 숨김(hide_cards) — a·b 2장만", card_ids == ["a", "b"], card_ids)
    p2.locator('#root [data-room-tab="taste"]').click()
    p2.wait_for_timeout(150)
    tt = c2.text()
    check("G10 모임 취향 집계에 차단 상대 정보 제외(c 의 '갑각류' 미포함)", "갑각류" not in tt and "가상 알레르기 A" in tt and "없음 (본인 확인)" in tt, tt[:220])

    # 피차단자(c) 시점
    c2.set_actor("c", "박서연")
    c2.show("room", {"slug": "demo-room-1"})
    p2.wait_for_timeout(150)
    access2 = p2.evaluate("Array.from(document.querySelectorAll('#root .room-attendee')).map(e => [e.textContent.trim(), e.getAttribute('data-access')])")
    card_ids2 = p2.evaluate("Array.from(document.querySelectorAll('#root .card[data-user-id]')).map(e => e.getAttribute('data-user-id'))")
    check("G11 피차단자 시점: a 는 '명함 열람 불가' 표시 · a 카드 숨김(b·c 2장)", "3명 참여" in c2.text() and access2[0][1] == "unavailable" and "명함 열람 불가" in access2[0][0] and card_ids2 == ["b", "c"], (access2, card_ids2))
    c2.show("roomPerson", {"slug": "demo-room-1", "userId": "a"})
    p2.wait_for_timeout(150)
    check("G12 피차단자 직접 모임원 접근 → '열람할 수 없습니다.'", "열람할 수 없습니다." in c2.text())
    c2.show("blocks")
    p2.wait_for_timeout(120)
    check("G13 피차단자 차단 목록은 빈 목록 (차단 사실 은닉)", "목록이 비어 있습니다." in c2.text() and "가상테스터A" not in c2.text())
    # 차단 해제
    c2.set_actor("a", "가상테스터A")
    c2.show("blocks")
    p2.wait_for_timeout(120)
    c2.click("차단 해제", wait=120)
    p2.wait_for_timeout(80)
    c2.click_confirm()
    p2.wait_for_timeout(200)
    check("G14 차단 해제 → 차단 목록 비고 자동 관계 복구 없음", "목록이 비어 있습니다." in c2.text() and "차단 해제 완료" in c2.status(), c2.text()[:100])
    c2.show("following")
    p2.wait_for_timeout(120)
    check("G15 차단 해제 뒤 자동 복구 없음 (박서연은 명함첩에 없음 · 명함첩 1명)", "1명" in c2.text() and "박서연" not in c2.text(), c2.text()[:120])
    c2.close()
    c.close()


# ============================================================
# H. 개인정보 · 공유 미리보기 · 외부 요청 0
# ============================================================
def sec_h(browser):
    section("H. 개인정보 보호 · 공유 미리보기 · 외부 요청 0")
    c = Ctx(browser)
    pg = c.page

    # 공유 미리보기: 알레르기·연락처 제외
    c.show("share")
    pg.wait_for_timeout(120)
    st = c.text()
    check("H1 공유 미리보기: 민감 정보 제외 표기 · ALLERGY/CONTACT 필드·값 없음",
          "민감 정보 제외 · 실제 외부 전송 없음" in st and "ALLERGY" not in st and "CONTACT" not in st and "가상 알레르기 A" not in st and "demo-a@example.invalid" not in st,
          st[:200])
    check("H2 공유 미리보기 영역에 data-sensitive-excluded=true", pg.locator("#root [data-share-preview]").get_attribute("data-sensitive-excluded") == "true")
    notice = pg.locator("#root [data-share-free-text-notice]")
    ntext = notice.inner_text() if notice.count() else ""
    check("H2b 공유 미리보기 자유 입력란 민감정보 주의 문구 (Dining Note·Likes·Avoid 등)",
          notice.count() == 1 and "자유 입력" in ntext and "민감" in ntext and "Dining Note" in ntext, ntext)

    # 모임 공개 명함: 연락처·알레르기 상태 표시 (a 는 g1 에서 allergy 공개 true → 항목, b 는 none → '없음 (본인 확인)', contact 미공개)
    c.show("room", {"slug": "demo-room-1"})
    pg.wait_for_timeout(180)
    rm = c.text()
    check("H3 모임 공개 명함: 연락처 미공개 · 알레르기 상태 구분(공개 항목/없음 (본인 확인)/미공개)",
          "CONTACT" in rm and "미공개" in rm and "가상 알레르기 A" in rm and "없음 (본인 확인)" in rm and "demo-b@example.invalid" not in rm and "demo-a@example.invalid" not in rm, rm[:260])
    check("H4 모임 공개 명함의 알레르기 값은 배지(#8C2B1D) 로 표시", pg.locator("#root .card .badge-allergy").count() >= 1)

    # 모임 취향 '공개 예시 정보 기준' 표기
    pg.locator('#root [data-room-tab="taste"]').click()
    pg.wait_for_timeout(150)
    tt = c.text()
    check("H5 모임 취향: '공개 카드 3명 기준 · 가상 예시 정보' 표기 · 경고 패널", "공개 카드 3명 기준 · 가상 예시 정보" in tt and pg.locator("#root .panel.warn").count() == 1 and "미공개 0명 · 안전 여부는 별도 확인" in tt, tt[-200:])

    # 요청 작성 화면: 기본 공개 범위 꺼짐 (이미 D7) · 미리보기 카드에 민감 값 없음
    c.show("send", {"target": TARGET_D})
    pg.wait_for_timeout(150)
    st2 = c.text()
    check("H6 요청 작성 화면의 내 카드 미리보기에도 내 연락처·알레르기 원문 없음", "demo-a@example.invalid" not in st2 and "가상 알레르기 A" not in st2)
    check("H7 요청 작성 선택 공개 기본값: 연락처·알레르기 모두 꺼짐", pg.evaluate("Array.from(document.querySelectorAll('#root fieldset input[type=checkbox]')).map(i => i.checked)") == [False, False])

    # 외부 요청 0 (전부 same-origin)
    others = [u for u in c.requests if not u.startswith("http://127.0.0.1:8811/")]
    check("H8 외부 URL 요청 0 (모든 요청 동일 출처)", len(others) == 0, others[:3])
    check("H9 콘솔·페이지 오류 0", len(c.errors) == 0, c.errors[:3])
    c.close()


# ============================================================
# I. 공유 PNG
# ============================================================
def sec_i(browser):
    section("I. 공유 PNG (실제 명함 색 · 민감 정보 제외 · 다운로드)")
    c = Ctx(browser)
    pg = c.page
    c.show("theme")
    pg.locator('#root [data-action="card-color"][data-value="Forest Green"]').click()
    pg.wait_for_timeout(120)
    c.show("share")
    pg.wait_for_timeout(150)

    with pg.expect_download(timeout=8000) as dl:
        pg.locator("#root").get_by_role("button", name="PNG 저장", exact=True).click()
    download = dl.value
    path = download.path()
    data = open(path, "rb").read() if path else b""
    check("I1 'PNG 저장' → tastecard.png 다운로드 · PNG 매직바이트", download.suggested_filename == "tastecard.png" and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 3000, (download.suggested_filename, len(data)))

    res = pg.evaluate("""() => {
      const V = TasteCardV3;
      const prof = { handle: 'demo_a', card: { nameKo: '가상테스터A', nameEn: 'Demo A', likes: ['프렌치', '일식'], avoids: ['고수'], drinkPrefs: ['와인'], notes: ['조용한 자리'], into: ['골프'], regions: ['서울'] }, allergy: { state: 'disclosed', items: ['가상 갑각류'] }, contact: { state: 'shared', value: 'demo-a@example.invalid' } };
      const c1 = document.createElement('canvas');
      const L1 = V.SharePng.draw(c1, prof, V.Theme.resolveCardColor('Forest Green'));
      const px1 = Array.from(c1.getContext('2d').getImageData(2, 2, 1, 1).data);
      const lp1 = Array.from(c1.getContext('2d').getImageData(L1.dividers[0].x + 5, L1.dividers[0].y, 1, 1).data);
      const c2 = document.createElement('canvas');
      const L2 = V.SharePng.draw(c2, prof, V.Theme.resolveCardColor('#1B2430'));
      const px2 = Array.from(c2.getContext('2d').getImageData(2, 2, 1, 1).data);
      const c3 = document.createElement('canvas');
      const L3 = V.SharePng.draw(c3, prof, V.Theme.resolveCardColor('Ivory'));
      const px3 = Array.from(c3.getContext('2d').getImageData(2, 2, 1, 1).data);
      const text = L1.text.join(' | ');
      return { L1, px1, lp1, L2, px2, L3, px3, text };
    }""")
    check("I2 캔버스 PNG 배경 = 명함 실제 색(Forest Green #264B3E) · 구분선 = --cl(#9EAFA5)",
          res["px1"] == rgb("#264B3E") and res["lp1"] == rgb("#9EAFA5"), (res["px1"], res["lp1"]))
    check("I3 자유 색(#1B2430)은 흰 글자 · 배경 픽셀 #1B2430 / Ivory 배경 픽셀 #FFFDF8",
          res["L2"]["ink"] == "#FFFFFF" and res["px2"] == rgb("#1B2430") and res["px3"] == rgb("#FFFDF8") and res["L3"]["ink"] == "#211D16", (res["L2"]["ink"], res["px2"]))
    check("I4 공유 PNG 텍스트에 민감 정보(알레르기·연락처) 없음 · ALLERGY/CONTACT 필드 없음",
          "가상 갑각류" not in res["text"] and "demo-a@example.invalid" not in res["text"] and "ALLERGY" not in res["text"] and "CONTACT" not in res["text"],
          res["text"][:200])
    check("I5 공유 PNG 공개 필드 6종만 (LIKES·DRINK PREFERENCE·AVOID·DINING NOTE·INTO·REGIONS)", res["L1"]["fields"] == ["LIKES", "DRINK PREFERENCE", "AVOID", "DINING NOTE", "INTO", "REGIONS"], res["L1"]["fields"])
    check("I6 공유 PNG 에 이름·아이브로우·풋터 텍스트 포함", "가상테스터A" in res["text"] and "TASTECARD · PRIVATE PALATE" in res["text"] and "A little taste of you." in res["text"])
    # 다운로드 뒤 토스트
    check("I7 PNG 저장 뒤 토스트", "PNG 이미지를 저장했습니다." in c.status(), c.status())
    c.close()


# ============================================================
# J. 모임 (생성/참여/상속·독립/취향)
# ============================================================
def sec_j(browser):
    section("J. 모임 생성·참여 · 참석자별 모임 명함 색(호스트·참석자 독립) · 초대 코드 · 취향")
    c = Ctx(browser)
    pg = c.page

    # a 의 개인 명함 색을 Burgundy 로 (시드 모임 g1 의 a 모임 카드는 시드 시점 Ivory 로 고정)
    c.show("theme")
    pg.locator('#root [data-action="card-color"][data-value="Burgundy"]').click()
    pg.wait_for_timeout(120)

    c.show("gatherings")
    pg.wait_for_timeout(150)
    gt = c.text()
    chip1 = pg.evaluate("""() => { const e = document.querySelector('[data-gathering="demo-room-1"] .mini-card'); return e ? [e.textContent.trim(), e.getAttribute('data-room-color')] : null; }""")
    check("J1 내 모임 목록: 시드 모임(와인 모임 · 진행 중 · 주최자 · 3명) · 새 모임/초대 코드 버튼 · '내 모임 명함 색' 칩",
          "와인 모임 (가상)" in gt and "새 모임 생성" in gt and "초대 코드로 참여" in gt
          and chip1 is not None and "내 모임 명함 색" in chip1[0] and chip1[1] == "Ivory", chip1)

    c.click("새 모임 생성", wait=150)
    check("J2 '새 모임 생성' → roomForm(create)", pg.evaluate("window.__tc3App.state.mode") == "roomForm")
    pg.locator("#root").get_by_role("button", name="모임 생성", exact=True).click()
    pg.wait_for_timeout(80)
    check("J3 모임 이름 공백 거부", "내용을 입력해 주세요." in pg.locator('#root [role="alert"]').inner_text())
    pg.fill('#root input[aria-label="모임 이름"]', "가상 저녁 모임")
    pg.locator('#root input[aria-label="날짜 미정"]').check()
    check("J4 '날짜 미정' 체크 시 날짜 비활성", pg.locator('#root input[aria-label="모임 날짜"]').is_disabled())
    pg.fill('#root textarea[aria-label="간단한 설명 (선택)"]', "가상 설명")
    pg.locator("#root").get_by_role("button", name="모임 생성", exact=True).click()
    pg.wait_for_timeout(280)
    rt = c.text()
    check("J5 생성 → 자동 모임방 이동 · 1명 참여 · 날짜 미정 · 설명 · 토스트",
          pg.evaluate("window.__tc3App.state.mode") == "room" and "가상 저녁 모임" in rt and "1명 참여" in rt
          and "날짜: 미정" in rt and "가상 설명" in rt and "모임이 생성되었습니다." in c.status(), (rt[:160], c.status()))
    slug = pg.evaluate("window.__tc3App.state.params.slug")
    room = pg.evaluate("async (slug) => { const list = await window.__tc3App.getAdapter('a').gatherings.list({ limit: 50 }); return list.items.find(x => x.slug === slug); }", slug)
    check("J6 모임 생성 시 만든 사람의 현재 개인 컬러(Burgundy)를 '내 모임 명함' 초기값으로 상속(myCardColor·myCardColorVersion)",
          room["myCardColor"] == "Burgundy" and room["myCardColorVersion"] == 1 and "roomCardColor" not in room, room)
    check("J7 모임방 내 모임용 명함 = 상속된 Burgundy",
          c.attr("#root .card[data-room-card]", "data-room-color") == "Burgundy" and c.css("#root .card[data-room-card]", "backgroundColor") == "rgb(74, 22, 34)",
          c.attr("#root .card[data-room-card]", "data-room-color"))
    inv = pg.locator('#root input[aria-label="초대 코드"]')
    check("J8 초대 코드 읽기 전용 · 값=slug · 표시", inv.get_attribute("readonly") is not None and inv.input_value() == slug and ("초대 코드: " + slug) in rt)
    pg.locator("#root").get_by_role("button", name="초대 코드 복사", exact=True).click()
    pg.wait_for_timeout(150)
    check("J9 초대 코드 복사 → 토스트", ("초대 코드 복사 완료" in c.status()) or ("코드를 선택했습니다" in c.status()), c.status())

    # 개인 명함 컬러 변경 → '내 모임 명함' 색 불변 (개인↔모임 독립)
    c.show("theme")
    pg.locator('#root [data-action="card-color"][data-value="Forest Green"]').click()
    pg.wait_for_timeout(120)
    room2 = pg.evaluate("async (slug) => { const list = await window.__tc3App.getAdapter('a').gatherings.list({ limit: 50 }); return list.items.find(x => x.slug === slug); }", slug)
    check("J10 개인 명함 컬러를 바꿔도 내 모임 명함 색(myCardColor) 불변", room2["myCardColor"] == "Burgundy", room2["myCardColor"])
    c.show("room", {"slug": slug})
    pg.wait_for_timeout(160)
    check("J11 모임방 내 모임용 명함 색도 여전히 Burgundy", c.css("#root .card[data-room-card]", "backgroundColor") == "rgb(74, 22, 34)")

    # 모임방에서 '내 모임 명함' 색 변경 (Burgundy → Sage) — 호스트/참석자 모두 자기 것만
    sw = pg.evaluate("Array.from(document.querySelectorAll('#root [data-action=\"my-room-color\"]')).map(b => [b.getAttribute('data-value'), b.getAttribute('aria-pressed')])")
    check("J11b 모든 참석자(호스트 포함)가 자기 모임 명함 색 9종 스와치를 본다",
          len(sw) == 9 and sw[0][0] == "Ivory" and sw[2][0] == "Burgundy" and any(x[0] == "Burgundy" and x[1] == "true" for x in sw), sw)
    pg.locator('#root [data-action="my-room-color"][data-value="Sage"]').click()
    pg.wait_for_timeout(220)
    check("J12 내 모임 명함 색 Sage 로 변경 → 카드 배경 Sage · 라벨 갱신 · 토스트",
          c.css("#root .card[data-room-card]", "backgroundColor") == "rgb(230, 234, 221)"
          and c.attr("#root [data-current-room-color]", "data-current-room-color") == "Sage"
          and "내 모임 명함 색: Sage" in c.text()
          and "내 모임 명함 색을 Sage로 저장했습니다." in c.status(),
          (c.attr("#root [data-current-room-color]", "data-current-room-color"), c.status()))
    lc = pg.evaluate("JSON.parse(localStorage.getItem(TasteCardV3.Theme.KEYS.roomCardColor) || '{}')")
    check("J13 roomCardColor 캐시가 모임×사용자 키(a::모임)로 저장됨", lc.get("a::" + slug) == "Sage", lc)

    # 시드 모임(demo-room-1): 참석자별 색이 서로 다르다 (a Ivory · b Navy · c Sage)
    c.show("room", {"slug": "demo-room-1"})
    pg.wait_for_timeout(220)
    member_colors = pg.evaluate("""() => { const out = {}; document.querySelectorAll('#root .card[data-user-id]').forEach(e => { out[e.getAttribute('data-user-id')] = e.getAttribute('data-card-color'); }); return out; }""")
    check("J13a 시드 모임 참석자별 모임 카드 색이 각자 개인 컬러 상속으로 다르다(a Ivory · b Navy · c Sage)",
          member_colors.get("a") == "Ivory" and member_colors.get("b") == "Navy" and member_colors.get("c") == "Sage", member_colors)
    pg.locator('#root [data-action="my-room-color"][data-value="Sage"]').click()
    pg.wait_for_timeout(220)
    lc2 = pg.evaluate("JSON.parse(localStorage.getItem(TasteCardV3.Theme.KEYS.roomCardColor) || '{}')")
    check("J13b 시드 모임(demo-room-1) a 모임 명함 색 Sage 저장(캐시 a::g1)",
          lc2.get("a::g1") == "Sage" and c.css("#root .card[data-room-card]", "backgroundColor") == "rgb(230, 234, 221)", lc2)
    mc_after = pg.evaluate("""() => { const out = {}; document.querySelectorAll('#root .card[data-user-id]').forEach(e => { out[e.getAttribute('data-user-id')] = e.getAttribute('data-card-color'); }); return out; }""")
    check("J13c a 가 자기 색을 바꿔도 b Navy · c Sage 는 그대로",
          mc_after.get("a") == "Sage" and mc_after.get("b") == "Navy" and mc_after.get("c") == "Sage", mc_after)

    c.reload()
    pg.evaluate("(slug) => window.__tc3App.show('room', { slug })", "demo-room-1")
    pg.wait_for_timeout(250)
    check("J14 새로고침 뒤 모임 명함 색 Sage 유지(목업: localStorage → 어댑터 복원)",
          c.attr("#root .card[data-room-card]", "data-room-color") == "Sage" and c.css("#root .card[data-room-card]", "backgroundColor") == "rgb(230, 234, 221)",
          c.attr("#root .card[data-room-card]", "data-room-color"))
    pg.evaluate("() => window.__tc3App.show('theme', {})")
    pg.wait_for_timeout(150)
    check("J15 새로고침 뒤 개인 명함 Forest Green 유지", c.attr("#root .card", "data-card-color") == "Forest Green" and c.css("#root .card", "backgroundColor") == "rgb(38, 75, 62)", c.attr("#root .card", "data-card-color"))
    pg.evaluate("() => window.__tc3App.show('room', { slug: 'demo-room-1' })")
    pg.wait_for_timeout(250)

    # 내 모임 명함 자유 색 — 색상 선택기 + HEX 텍스트 + 검증
    pg.evaluate("""() => { const e = document.querySelector('#roomCustomColor'); e.value = '#1b2430'; e.dispatchEvent(new Event('change', { bubbles: true })); }""")
    pg.wait_for_timeout(250)
    check("J16 내 모임 명함 자유 색 #1b2430 → Custom(#1B2430) · 카드 배경/흰 글자 · 프리셋 ✓ 해제",
          c.attr("#root .card[data-room-card]", "data-room-color") == "#1B2430"
          and c.css("#root .card[data-room-card]", "backgroundColor") == "rgb(27, 36, 48)"
          and c.css("#root .card[data-room-card]", "color") == "rgb(255, 255, 255)"
          and "내 모임 명함 색: Custom (#1B2430)" in c.text()
          and pg.locator('#root [data-action="my-room-color"][aria-pressed="true"]').count() == 0,
          (c.attr("#root .card[data-room-card]", "data-room-color"), c.text()[-120:]))
    pg.fill("#roomCustomHex", "#aabbcc")
    pg.click("#roomCustomHexApply")
    pg.wait_for_timeout(250)
    check("J16b 모임 명함 HEX 텍스트 입력(#aabbcc→#AABBCC) · 라벨 Custom (#AABBCC)",
          c.attr("#root .card[data-room-card]", "data-room-color") == "#AABBCC" and "내 모임 명함 색: Custom (#AABBCC)" in c.text()
          and c.css("#root .card[data-room-card]", "color") == "rgb(0, 0, 0)", c.attr("#root .card[data-room-card]", "data-room-color"))
    pg.fill("#roomCustomHex", "#12345")
    pg.click("#roomCustomHexApply")
    pg.wait_for_timeout(80)
    check("J16c 잘못된 모임 HEX(#12345)는 오류 문구 · 색 유지",
          "6자리 HEX" in pg.locator("#roomCustomHexError").inner_text() and c.attr("#root .card[data-room-card]", "data-room-color") == "#AABBCC",
          (pg.locator("#roomCustomHexError").inner_text(), c.attr("#root .card[data-room-card]", "data-room-color")))

    # 초대 코드 참여: 잘못된 코드 → 오류, 맞는 코드(demo-room-2) → 참여
    c.show("gatherings")
    pg.wait_for_timeout(120)
    c.click("초대 코드로 참여", wait=150)
    check("J17 '초대 코드로 참여' → roomForm(join)", pg.evaluate("window.__tc3App.state.mode") == "roomForm" and pg.locator('#root form[data-room-form="join"]').count() == 1)
    pg.fill('#root input[aria-label="모임 코드"]', "no-such-room")
    pg.locator("#root").get_by_role("button", name="참여하기", exact=True).click()
    pg.wait_for_timeout(200)
    check("J18 잘못된 초대 코드 거부", "모임 코드를 확인해 주세요." in pg.locator('#root [role="alert"]').inner_text())
    pg.fill('#root input[aria-label="모임 코드"]', "demo-room-2")
    pg.locator("#root").get_by_role("button", name="참여하기", exact=True).click()
    pg.wait_for_timeout(300)
    jt = c.text()
    check("J19 참여 → 자동 모임방 이동 · 2명 참여 · 토스트", pg.evaluate("window.__tc3App.state.mode") == "room"
          and "연말 팀 디너 (가상)" in jt and "2명 참여" in jt and "모임에 참여했습니다." in c.status(), (jt[:140], c.status()))
    # 참석자 a 도 자기 모임 명함 색을 가진다(참여 시점 개인 컬러 Forest Green 상속)
    g2cards = pg.evaluate("async () => { const list = await window.__tc3App.getAdapter('a').demoRoom.cards('demo-room-2'); const o = {}; list.forEach(x => { o[x.userId] = x.cardColor; }); return o; }")
    check("J19b 참여자 a 의 모임 명함은 참여 시점 개인 컬러(Forest Green) 상속 · 호스트 c 는 Sage",
          g2cards.get("a") == "Forest Green" and g2cards.get("c") == "Sage", g2cards)
    check("J20 참여자(guest)도 자기 모임 명함 색 스와치를 보고 바꿀 수 있다(주최자 전용 아님)",
          pg.locator('#root [data-action="my-room-color"]').count() == 9 and "주최자만" not in jt, jt[:200])
    pg.locator('#root [data-action="my-room-color"][data-value="Navy"]').click()
    pg.wait_for_timeout(250)
    g2b = pg.evaluate("async () => { const list = await window.__tc3App.getAdapter('a').demoRoom.cards('demo-room-2'); const o = {}; list.forEach(x => { o[x.userId] = x.cardColor; }); return o; }")
    check("J20b guest a 가 자기 모임 명함을 Navy 로 변경 · 호스트 c 카드는 Sage 그대로",
          g2b.get("a") == "Navy" and g2b.get("c") == "Sage", g2b)
    g1a = pg.evaluate("async () => { const list = await window.__tc3App.getAdapter('a').demoRoom.cards('demo-room-1'); const m = list.find(x => x.userId === 'a'); return m ? m.cardColor : null; }")
    check("J21 같은 사용자 a 라도 모임마다 색이 독립(모임1 #AABBCC · 모임2 Navy)", g1a == "#AABBCC" and g2b.get("a") == "Navy", (g1a, g2b.get("a")))

    # 호스트 c 로 전환 — 호스트도 자기 카드만 바꾸고, guest a 의 카드는 건드리지 못한다
    c.set_actor("c", "박서연")
    c.show("room", {"slug": "demo-room-2"})
    pg.wait_for_timeout(220)
    check("J22 호스트 c 시점: 자기 모임 카드 Sage · a 카드 Navy · 스와치 있음",
          c.attr("#root .card[data-room-card]", "data-room-color") == "Sage" and pg.locator('#root [data-action="my-room-color"]').count() == 9)
    pg.locator('#root [data-action="my-room-color"][data-value="Rose"]').click()
    pg.wait_for_timeout(250)
    g2c = pg.evaluate("async () => { const list = await window.__tc3App.getAdapter('c').demoRoom.cards('demo-room-2'); const o = {}; list.forEach(x => { o[x.userId] = x.cardColor; }); return o; }")
    check("J22b 호스트가 자기 색만 Rose 로 바꾼다 · guest a 의 Navy 는 그대로",
          g2c.get("c") == "Rose" and g2c.get("a") == "Navy", g2c)
    # a 로 돌아가 자기 카드 확인
    c.set_actor("a", "가상테스터A")
    c.show("room", {"slug": "demo-room-2"})
    pg.wait_for_timeout(220)
    check("J22c a 시점 모임 카드 색은 여전히 Navy (호스트 변경과 무관)", c.attr("#root .card[data-room-card]", "data-room-color") == "Navy",
          c.attr("#root .card[data-room-card]", "data-room-color"))

    # 모임 참석자 명함 상세(roomPerson): 다른 사람 카드는 자기 색, 편집기 없음 / 내 카드는 편집기 있음
    c.show("roomPerson", {"slug": "demo-room-1", "userId": "b"})
    pg.wait_for_timeout(220)
    check("J23 roomPerson(다른 참석자 b): b 의 모임 명함 색 Navy · 편집 스와치 없음 · 다른 사람 색은 바꿀 수 없다는 안내",
          pg.locator("#root .card").count() >= 1 and pg.locator("#root .card").first.get_attribute("data-card-color") == "Navy"
          and pg.locator('#root [data-action="my-room-color"]').count() == 0
          and "각자 자신의 모임 명함" in c.text(), c.text()[:160])
    c.show("roomPerson", {"slug": "demo-room-2", "userId": "a"})
    pg.wait_for_timeout(220)
    check("J24 roomPerson(내 카드 a): 내 모임 명함 편집기 표시 · 현재 Navy",
          pg.locator('#root [data-action="my-room-color"]').count() == 9
          and pg.locator("#root .card").first.get_attribute("data-card-color") == "Navy", c.attr("#root .card", "data-card-color"))
    pg.locator('#root [data-action="my-room-color"][data-value="Sand"]').click()
    pg.wait_for_timeout(300)
    check("J24b roomPerson 내 카드에서 Sand 로 변경 → 카드 Sand · 토스트",
          pg.locator("#root .card").first.get_attribute("data-card-color") == "Sand"
          and "내 모임 명함 색을 Sand로 저장했습니다." in c.status(), (c.attr("#root .card", "data-card-color"), c.status()))

    # 낙관적 동시성 (목업): 오래된 기대 버전 거부 · 색 불변 · 올바른 버전은 +1
    vc = pg.evaluate("""async () => {
      const a = window.__tc3App.getAdapter('a');
      const list = await a.gatherings.list({ limit: 50 });
      const g = list.items.find(x => x.slug === 'demo-room-2');
      const stale = await a.demoRoom.setMyCardColor('demo-room-2', 'Ivory', { expectedVersion: 999 }).then(() => null).catch(e => e);
      const still = await a.gatherings.list({ limit: 50 });
      const g2 = still.items.find(x => x.slug === 'demo-room-2');
      const ok = await a.demoRoom.setMyCardColor('demo-room-2', 'Lavender', { expectedVersion: g2.myCardColorVersion });
      const after = (await a.gatherings.list({ limit: 50 })).items.find(x => x.slug === 'demo-room-2');
      return { before: g.myCardColorVersion, stale: stale && stale.code, colorAfterStale: g2.myCardColor, okVersion: ok.version, color: after.myCardColor, afterVersion: after.myCardColorVersion };
    }""")
    check("J25 오래된 기대 버전 → version_conflict · 색 불변 · 올바른 버전 → version +1",
          vc["stale"] == "version_conflict" and vc["colorAfterStale"] == "Sand" and vc["okVersion"] == vc["before"] + 1
          and vc["color"] == "Lavender" and vc["afterVersion"] == vc["before"] + 1, vc)
    # R-02 (목업 계약): expectedVersion 이 없거나 null·음수이면 version_required / invalid_input · 색 불변
    mv = pg.evaluate("""async () => {
      const a = window.__tc3App.getAdapter('a');
      const s0 = await a.gatherings.list({ limit: 50 });
      const g0 = s0.items.find(x => x.slug === 'demo-room-2');
      const r1 = await a.demoRoom.setMyCardColor('demo-room-2', 'Ivory').then(() => null).catch(e => e);
      const r2 = await a.demoRoom.setMyCardColor('demo-room-2', 'Ivory', { expectedVersion: null }).then(() => null).catch(e => e);
      const r3 = await a.demoRoom.setMyCardColor('demo-room-2', 'Ivory', { expectedVersion: -1 }).then(() => null).catch(e => e);
      const r4 = await a.profile.setCardColor('Rose').then(() => null).catch(e => e);
      const r5 = await a.profile.setCardColor('Rose', { expectedVersion: null }).then(() => null).catch(e => e);
      const r6 = await a.profile.setCardColor('Rose', { expectedVersion: -1 }).then(() => null).catch(e => e);
      const s1 = await a.gatherings.list({ limit: 50 });
      const g1 = s1.items.find(x => x.slug === 'demo-room-2');
      const p1 = await a.profile.get();
      return { roomCodes: [r1 && r1.code, r2 && r2.code, r3 && r3.code], profCodes: [r4 && r4.code, r5 && r5.code, r6 && r6.code],
               roomColor: g1.myCardColor, roomVersion: g1.myCardColorVersion, g0Color: g0.myCardColor, g0Version: g0.myCardColorVersion,
               profColor: p1.cardColor, profVersion: p1.version };
    }""")
    check("J26 (R-02 목업) setMyCardColor·setCardColor expectedVersion 누락/null → version_required · 음수 → invalid_input · 색·버전 불변",
          mv["roomCodes"] == ["version_required", "version_required", "invalid_input"]
          and mv["profCodes"] == ["version_required", "version_required", "invalid_input"]
          and mv["roomColor"] == mv["g0Color"] and mv["roomVersion"] == mv["g0Version"]
          and mv["profColor"] != "Rose", mv)
    c.close()


# ============================================================
# K. 뷰포트 / 반응형
# ============================================================
VIEWPORTS = [(1440, 900), (820, 1180), (768, 1024), (390, 844), (375, 667)]

SCREEN_NAV = [("card", {}), ("theme", {}), ("share", {}), ("settings", {}), ("blocks", {}),
              ("gatherings", {}), ("roomForm", {"kind": "create"}), ("roomForm", {"kind": "join"}),
              ("room", {"slug": "demo-room-1"}), ("roomPerson", {"slug": "demo-room-1", "userId": "b"}),
              ("following", {}), ("archive", {}), ("records", {}), ("view", {"target": TARGET_B}),
              ("search", {}), ("person", {"target": TARGET_D}), ("send", {"target": TARGET_D}),
              ("followers", {}), ("permissions", {"target": TARGET_C}), ("inbox", {}), ("sent", {})]


def sec_k(browser):
    section("K. 5개 뷰포트 반응형 (가로 넘침·겹침·잘림 0 · 터치 ≥44px · 다이얼로그 폭)")
    for (vw, vh) in VIEWPORTS:
        c = Ctx(browser, vw=vw, vh=vh)
        pg = c.page
        over, small = [], []
        for mode, params in SCREEN_NAV:
            c.show(mode, params)
            pg.wait_for_timeout(30)
            m = pg.evaluate("""() => {
              const w = window.innerWidth;
              const doc = document.documentElement;
              let maxRight = 0, small = [];
              const area = [document.querySelector('.app-header'), document.querySelector('#root')];
              area.forEach(root => { if (!root) return; root.querySelectorAll('*').forEach(e => { const r = e.getBoundingClientRect(); if (r.width === 0 || r.height === 0) return; if (r.right > maxRight) maxRight = r.right; }); });
              document.querySelectorAll('#root button, #root select, #root textarea, #root input:not([type=checkbox]), #top button, #sub button').forEach(e => { const r = e.getBoundingClientRect(); if (r.width === 0 || r.height === 0) return; if (r.height < 43.5) small.push([e.tagName, (e.textContent || e.getAttribute('aria-label') || '').trim().slice(0, 12), Math.round(r.height)]); });
              return { sw: doc.scrollWidth, iw: w, maxRight: Math.round(maxRight), small };
            }""")
            if m["sw"] > m["iw"] + 1 or m["maxRight"] > m["iw"] + 1:
                over.append((mode, m["sw"], m["iw"], m["maxRight"]))
            if m["small"]:
                small.append((mode, m["small"][:3]))
        check("K %dx%d: 21개 화면 가로 넘침·겹침·잘림 0" % (vw, vh), len(over) == 0, over[:3])
        check("K %dx%d: 터치 대상 높이 ≥44px" % (vw, vh), len(small) == 0, small[:3])
        # 다이얼로그 폭
        c.show("view", {"target": TARGET_B})
        pg.wait_for_timeout(60)
        pg.locator("#root details summary").click()
        pg.wait_for_timeout(40)
        pg.locator("#root details").get_by_role("button", name="팔로우 종료", exact=True).click()
        pg.wait_for_timeout(80)
        d = pg.evaluate("""() => { const d = document.querySelector('dialog'); if (!d) return null; const r = d.getBoundingClientRect(); return { left: Math.round(r.left), right: Math.round(r.right), w: Math.round(r.width), iw: window.innerWidth, btnH: Math.min(...Array.from(d.querySelectorAll('button')).map(b => Math.round(b.getBoundingClientRect().height))) }; }""")
        okd = d is not None and d["left"] >= 0 and d["right"] <= d["iw"] and d["w"] <= d["iw"] - 8 and d["btnH"] >= 44
        check("K %dx%d: 확인 다이얼로그 폭·버튼 높이" % (vw, vh), okd, d)
        pg.locator("dialog").get_by_role("button", name="취소", exact=True).click()
        pg.wait_for_timeout(60)
        check("K %dx%d: 콘솔 오류 0" % (vw, vh), len(c.errors) == 0, c.errors[:2])
        c.close()


# ============================================================
# L. 정적 스캔
# ============================================================
def sec_l(browser=None):
    section("L. 정적 스캔 (가상 데이터만 · 쇼룸 문구 없음 · 인라인 스크립트 없음 · CSP)")
    files = []
    for d, _, fs in os.walk(os.path.join(ROOT, "v3")):
        if "screenshots" in d:
            continue
        for f in fs:
            if f.endswith((".js", ".html", ".css")) and f != "store-v3.js":
                files.append(os.path.join(d, f))
    blob = ""
    for f in files:
        try:
            blob += "\n" + open(f, encoding="utf-8").read()
        except Exception:
            pass
    # L1 가드 — 실제 개인정보·계정 문자열 조각은 저장소에 원문을 두지 않는다.
    # 금지 문자열은 (길이, 소문자 SHA-256) 해시로만 보관하고, v3 코드 blob 의 같은 길이
    # 부분문자열을 해시해 대조한다. (원문 목록은 저장소 밖 비공개 목록에서 관리)
    forbidden_real_hashes = [
        (9, "7ec6c70e545f0f9a65f76cbc49be1e2945d25df0c75d88bd166b510255419f38"),  # A_EMAIL_LOCAL
        (5, "91ae098514668c747e257445fe8fcb6aa74cbc70d6ab5e0c6c49ad5aeb095925"),  # B_EMAIL_LOCAL
        (8, "f9032ffee58c9fe996f58cb90a5625e4bb3cfe244d0410ca25cc290fd0950eee"),  # PHONE_PREFIX
        (4, "2ec4b278990d6a9283ecc767b1abbbbf3bcdc6c195123c98c2b3a7065f0508b5"),  # ADDR_BUILDING
        (3, "811a3297dc5f077b3a25ed69626009142fac6d23d9ba602de751eb04dbe61843"),  # ADDR_ROAD
        (5, "a6db61f3764f484b0ed85da76dc60fd6ffc106acbec23230585a60b7ebe6f1c7"),  # WORK_1
        (4, "73b47d6729b4db7771aa0420f7acb25500b525b13e8141841fc446924445d868"),  # WORK_2
        (3, "a691b6bc04f1996c0ae05aab9c29067fdbcd2d521788b728071b453b1efd840f"),  # SCHOOL
        (3, "8561082eddb2b3f3fa359fb330eac4a1c241798adae16dbb074fa031f2e4e124"),  # NAME_HONORIFIC
    ]
    low = blob.lower()
    hits_real = []
    for tok_len, digest in forbidden_real_hashes:
        for i in range(0, len(low) - tok_len + 1):
            if hashlib.sha256(low[i:i + tok_len].encode("utf-8")).hexdigest() == digest:
                hits_real.append("len%d:%s…" % (tok_len, digest[:8]))
                break
    check("L1 실제 개인정보·계정 문자열 0 (가상 데이터만 · 해시 대조)", len(hits_real) == 0, hits_real)
    # L1b 패턴 보조 가드 — 소비자 이메일 도메인·비합성 휴대폰 번호가 v3 코드에 없다
    consumer_email = re.findall(r"@(?:gmail|naver|kakao|daum|hanmail|nate)\.", low)
    non_synthetic_phone = [m for m in re.findall(r"(?<!\d)01[016789][-. ]?\d{3,4}[-. ]\d{4}(?!\d)", blob) if not m.startswith("010-0000")]
    check("L1b 소비자 이메일 도메인·비합성 휴대폰 번호 0", len(consumer_email) == 0 and len(non_synthetic_phone) == 0, (consumer_email[:5], non_synthetic_phone[:5]))
    leftovers = ["모든 시안", "DESIGN PROTOTYPE", "화면과 테마는", "쇼룸", "STAGE 4B.3 / DESIGN", "concept"]
    hits_left = [x for x in leftovers if x in blob]
    check("L2 쇼룸·프로토타입 잔재 문구 0", len(hits_left) == 0, hits_left)
    idx = open(os.path.join(ROOT, "v3", "index.html"), encoding="utf-8").read()
    inline = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", idx)
    check("L3 v3/index.html 인라인 <script> 없음 (CSP script-src 'self')", len(inline) == 0, inline)
    check("L4 CSP meta 존재 · connect-src 'self' (외부 연결 없음)", "Content-Security-Policy" in idx and "connect-src 'self'" in idx)
    ext_urls = re.findall(r"https?://(?!127\.0\.0\.1|www\.w3\.org)", blob)
    ext_urls = [u for u in ext_urls if "example.invalid" not in u]
    check("L5 v3 코드에 외부 http(s) URL 없음", len(ext_urls) == 0, ext_urls[:5])
    check("L6 v3/index.html 에 theme.js·mock·ui 모듈·store-v3 순서 로드", all(x in idx for x in ["theme.js", "share-png.js", "mock/memory-adapter.js", "ui/card-view.js", "ui/request-flow.js", "ui/relationship.js", "ui/following-directory.js", "ui/archive-directory.js", "ui/integration-settings.js", "ui/navigation-shell.js", "ui/room-view.js", "ui/menu-config.js", "store-v3.js", "app.js", "boot.js"]))


# ============================================================
# M. 서버 소스 오브 트루스 (P1-4) · appTheme 로컬 (P1-5)
# ============================================================
def sec_m(browser):
    section("M. P1-4 서버 어댑터(비목업)에서는 카드 컬러를 서버 DTO 에서만 · localStorage 캐시로 덮어쓰지 않음")
    c = Ctx(browser)
    pg = c.page
    res = pg.evaluate("""async () => {
      // 목업 캐시에 일부러 다른 색을 넣어 둔다 — 서버 모드에서는 무시되어야 한다.
      localStorage.setItem(TasteCardV3.Theme.KEYS.cardColor, JSON.stringify({ a: 'Burgundy' }));
      localStorage.setItem(TasteCardV3.Theme.KEYS.roomCardColor, JSON.stringify({ 'a::g1': 'Rose' }));
      localStorage.setItem(TasteCardV3.Theme.KEYS.appTheme, JSON.stringify({ a: 'Obsidian' }));
      const calls = [];
      const profile = {
        exists: true, userId: 'a', handle: 'demo_a', version: 7, updatedAt: '2026-12-23T00:00:00Z',
        searchable: true, searchableExplicit: true, searchPolicy: null, adultConfirmed: true,
        cardColor: 'Forest Green',
        card: { nameKo: '가상테스터A', nameEn: 'Demo A', likes: ['프렌치'], avoids: ['고수'], drinkPrefs: ['와인'], notes: ['조용한 자리'],
                into: ['골프'], regions: ['서울'], noAlcohol: false, role: '기획', theme: 'ivory', cardColor: 'Forest Green' },
        sensitive: { contact: '', allergies: [], allergyStatus: 'unknown', allergyCollectConsent: false },
        recovery: { enabled: false, hasCode: false }, policy: { version: 'v' }
      };
      const roomCard = function (uid, color) {
        return { userId: uid, handle: 'h_' + uid, displayName: { ko: uid === 'a' ? '가상테스터A' : '홍길동', en: 'Demo' },
          cardColor: color, cardColorVersion: 2,
          card: { nameKo: uid === 'a' ? '가상테스터A' : '홍길동', nameEn: 'Demo', likes: ['프렌치'], avoids: ['고수'], drinkPrefs: ['와인'],
                  notes: [], into: [], regions: [], noAlcohol: false, role: '', theme: 'ivory', cardColor: color } };
      };
      const items = [{ id: 'g1', slug: 'demo-room-1', title: '와인 모임 (가상)', date: '2027-01-10', description: '',
        status: 'active', role: 'host', memberCount: 2, myCardColor: 'Sage', myCardColorVersion: 2,
        createdAt: null, expiresAt: null, lastActivityAt: null }];
      const db = {   // __mock 없음 → 실제 서버 어댑터로 취급
        adapter: function (uid) {
          return {
            session: function () { return { userId: uid, isPermanent: true, handle: 'demo_a' }; },
            profile: {
              get: async function () { calls.push('profile.get'); return JSON.parse(JSON.stringify(profile)); },
              setCardColor: async function (c, o) { calls.push('profile.setCardColor:' + c); return { ok: true, cardColor: c, version: 8 }; }
            },
            gatherings: {
              list: async function () { calls.push('gatherings.list'); return { items: JSON.parse(JSON.stringify(items)), nextCursor: null, total: 1 }; }
            },
            demoRoom: {
              cards: async function () { calls.push('demoRoom.cards'); return [roomCard('a', 'Sage'), roomCard('b', 'Navy')]; },
              roster: async function () { return [{ displayName: '가상테스터A', access: 'visible' }, { displayName: '홍길동', access: 'visible' }]; },
              setMyCardColor: async function (slug, c, o) { calls.push('demoRoom.setMyCardColor:' + c); return { ok: true, cardColor: c, version: 3 }; }
            },
            requests: { list: async function () { return { items: [], nextCursor: null, total: 0, counts: {} }; } },
            subscribe: function () { return function () {}; }
          };
        }
      };
      const app = await TasteCardV3.App.boot({ db: db, skipSeedRelationships: true, actor: 'a' });
      const afterBootCalls = calls.slice();
      const flag = app.host.flags.cardColorSource;
      const personalShown = (app.show('card', {}), await new Promise(r => setTimeout(r, 120)), document.querySelector('#root .card').getAttribute('data-card-color'));
      await app.show('room', { slug: 'demo-room-1' });
      await new Promise(r => setTimeout(r, 200));
      const roomShown = document.querySelector('#root .card[data-room-card]').getAttribute('data-room-color');
      const theme = document.documentElement.dataset.appTheme;
      return { afterBootCalls: afterBootCalls, calls: calls, flag: flag, personalShown: personalShown, roomShown: roomShown, theme: theme };
    }""")
    check("M1 서버 어댑터(비목업) 부팅·hydrate 에서 localStorage 카드 컬러로 setCardColor/setMyCardColor 를 부르지 않는다",
          res["flag"] == "server" and not any("setCardColor" in x or "setMyCardColor" in x for x in res["afterBootCalls"]),
          res["afterBootCalls"])
    check("M2 개인 명함 컬러는 localStorage 캐시(Burgundy)가 아니라 서버 DTO(Forest Green)로 표시된다",
          res["personalShown"] == "Forest Green", res["personalShown"])
    check("M3 모임 명함 컬러도 localStorage 캐시(Rose)가 아니라 서버 DTO(myCardColor Sage)로 표시된다",
          res["roomShown"] == "Sage", res["roomShown"])
    check("M4 앱 테마(appTheme)는 서버 모드에서도 사용자 로컬(localStorage) 값(Obsidian)을 적용한다",
          res["theme"] == "Obsidian", res["theme"])
    check("M5 서버 DTO·호출 어디에도 appTheme 이 실리지 않는다", not any("appTheme" in x or "Obsidian" in x for x in res["calls"]), res["calls"])
    c.close()


# ============================================================
# N. P0-02 목업 Archive 파기 정합성 (3경로 + 단일 출처)
# ============================================================
def sec_n(browser):
    section("N. P0-02 목업 Archive 파기 정합성 — 동의 철회·명함 삭제·차단, 색 단일 출처(card.cardColor)")
    c = Ctx(browser)
    pg = c.page
    out = pg.evaluate("""async () => {
      const S = TasteCardV3.MemoryAdapter;
      const seed = JSON.parse(JSON.stringify(TasteCardV3.App.SEED));
      const mk = async () => {
        const db = S.create(JSON.parse(JSON.stringify(seed)), { gatherings: JSON.parse(JSON.stringify(TasteCardV3.App.GATHERINGS)) });
        const r1 = await db.adapter('b').requests.send({ targetUserId: 'a', intro: {}, requestDisclosure: {} });
        await db.adapter('a').requests.respond(r1.id, 'accept', { permissions: {} });
        const r2 = await db.adapter('a').requests.send({ targetUserId: 'b', intro: {}, requestDisclosure: {} });
        await db.adapter('b').requests.respond(r2.id, 'accept', { permissions: {} });
        return db;
      };
      const snap = async (db) => {
        await db.adapter('a').following.remove('b');   // a→b 언팔로우 → b(동의 true) 스냅샷
        const lst = await db.adapter('a').archive.list({});
        return lst.items.find(x => x.userId === 'b');
      };
      const res = {};

      // (a) 동의 철회
      let db = await mk();
      let it = await snap(db);
      res.preserved = { cardStatus: it.cardStatus, cardColor: it.card && it.card.cardColor, hasTopLevel: Object.prototype.hasOwnProperty.call(it, 'cardColor') };
      await db.adapter('b').archive.setConsent(false);
      let lst = await db.adapter('a').archive.list({});
      let it2 = lst.items.find(x => x.userId === 'b');
      res.revoked = it2 ? { cardStatus: it2.cardStatus, card: it2.card, topColor: it2.cardColor == null ? null : it2.cardColor, displayName: it2.displayName } : null;

      // (b) 명함 삭제
      db = await mk();
      it = await snap(db);
      await db.adapter('b').profile.deleteAll(true);
      lst = await db.adapter('a').archive.list({});
      let it3 = lst.items.find(x => x.userId === 'b');
      res.purged = it3 ? { cardStatus: it3.cardStatus, card: it3.card, topColor: it3.cardColor == null ? null : it3.cardColor, displayName: it3.displayName } : null;

      // (c) 차단
      db = await mk();
      it = await snap(db);
      await db.adapter('a').blocks.add('b');
      lst = await db.adapter('a').archive.list({});
      res.afterBlock = lst.items.filter(x => x.userId === 'b').length;
      return res;
    }""")
    check("N1 보존 스냅샷은 card.cardColor 하나만(최상위 cardColor 중복 없음) · 시점 색 Navy",
          out["preserved"]["cardStatus"] == "preserved" and out["preserved"]["cardColor"] == "Navy" and out["preserved"]["hasTopLevel"] is False, out["preserved"])
    check("N2 (a) 동의 철회 → cardStatus revoked · card=null(색 포함 NULL) · displayName null",
          out["revoked"] is not None and out["revoked"]["cardStatus"] == "revoked" and out["revoked"]["card"] is None
          and out["revoked"]["topColor"] is None and out["revoked"]["displayName"] is None, out["revoked"])
    check("N3 (b) 명함 삭제 → cardStatus purged · card=null(색 포함 NULL) · displayName null",
          out["purged"] is not None and out["purged"]["cardStatus"] == "purged" and out["purged"]["card"] is None
          and out["purged"]["topColor"] is None and out["purged"]["displayName"] is None, out["purged"])
    check("N4 (c) 차단 → Archive 행 삭제(남은 카드·색 없음)", out["afterBlock"] == 0, out["afterBlock"])
    c.close()


def sec_o(browser):
    section("O. Stage 5.3 계정 설정 — 기본 로그아웃(local) · 모든 기기에서 로그아웃(global) 별도 버튼 + 확인 절차")
    c = Ctx(browser)
    pg = c.page
    # 내 카드 → '계정 설정' 버튼으로 이동
    c.click("계정 설정", scope="#root")
    t = c.text()
    check("O1 '계정 설정' 버튼 → account 화면(라우트 account) · 제목·두 로그아웃 영역",
          pg.evaluate("window.__tc3App.state.mode") == "account" and "계정 설정" in t
          and pg.locator('#root [data-logout-section="local"]').count() == 1 and pg.locator('#root [data-logout-section="global"]').count() == 1, t[:160])
    btn_local = pg.locator('#root [data-action="logout-local"]')
    btn_global = pg.locator('#root [data-action="logout-global"]')
    check("O2 '이 기기에서 로그아웃' · '모든 기기에서 로그아웃' 별도 버튼(서로 다른 영역)",
          btn_local.count() == 1 and btn_global.count() == 1 and btn_local.inner_text() == "이 기기에서 로그아웃"
          and btn_global.inner_text() == "모든 기기에서 로그아웃")
    check("O3 목업(인증 없음)에서는 두 버튼 비활성 + 안내 문구",
          btn_local.is_disabled() and btn_global.is_disabled() and "서버 로그인 연결 후 사용할 수 있습니다" in t, t[-120:])
    # 호스트 인증 스텁 주입 후 동작·확인 절차 실측(목업 UI)
    pg.evaluate("""() => {
      window.__scopes = [];
      window.__tc3App.host.auth = { signOut: function (scope) { window.__scopes.push(scope); return Promise.resolve({ ok: true }); } };
    }""")
    c.show("account", {})
    t2 = c.text()
    btn_local = pg.locator('#root [data-action="logout-local"]')
    btn_global = pg.locator('#root [data-action="logout-global"]')
    check("O4 인증 연결 시 두 버튼 활성", (not btn_local.is_disabled()) and (not btn_global.is_disabled()))
    # 기본 로그아웃: 확인창 없이 local
    btn_local.click()
    pg.wait_for_timeout(160)
    check("O5 '이 기기에서 로그아웃' → 확인창 없이 scope 'local' 호출",
          pg.evaluate("window.__scopes") == ["local"] and pg.locator("dialog").count() == 0,
          pg.evaluate("window.__scopes"))
    # 모든 기기에서 로그아웃: 확인창 → 취소면 호출 없음
    btn_global.click()
    pg.wait_for_timeout(160)
    dlg = pg.locator("dialog")
    check("O6 '모든 기기에서 로그아웃' → 확인 모달 표시(문구에 모든 기기·세션 종료)",
          dlg.count() == 1 and "모든 기기" in dlg.inner_text() and "세션" in dlg.inner_text(), dlg.inner_text()[:160] if dlg.count() else "")
    dlg.get_by_role("button", name="취소", exact=True).click()
    pg.wait_for_timeout(160)
    check("O7 확인창 취소 → global 호출 없음(여전히 local 1건)", pg.evaluate("window.__scopes") == ["local"], pg.evaluate("window.__scopes"))
    btn_global.click()
    pg.wait_for_timeout(160)
    pg.locator("dialog").get_by_role("button", name="확인", exact=True).click()
    pg.wait_for_timeout(200)
    check("O8 확인창 확인 → scope 'global' 호출 · 상태 문구 표시",
          pg.evaluate("window.__scopes") == ["local", "global"] and "모든 기기에서 로그아웃되었습니다" in c.text(), pg.evaluate("window.__scopes"))
    # 기본 로그아웃 정책이 storage.js 기본값도 local 인지(정적 확인)
    src = open(os.path.join(ROOT, "storage.js"), encoding="utf-8").read()
    check("O9 storage.js auth.signOut 기본 scope='local' · signOutAll(global) 별도 함수",
          "var scope = (options && options.scope === 'global') ? 'global' : 'local';" in src
          and "sb.auth.signOut({ scope: scope })" in src and "signOutAll: function" in src and "scope: 'global'" in src)
    c.close()


# ============================================================
# P. Stage 5.4.2 — 모임 날짜·설명 DTO: 생성(날짜 지정) · 상세 표시 · 호스트 수정 · 비호스트 숨김 · XSS 안전
# ============================================================
def sec_p(browser):
    section("P. Stage 5.4.2 모임 날짜·설명 DTO — 생성 · 상세 · 호스트 수정 · 비호스트 · XSS 안전 렌더")
    c = Ctx(browser)
    pg = c.page
    c.show("roomForm", {"kind": "create"})
    pg.fill('#root input[aria-label="모임 이름"]', "날짜 지정 모임")
    raw_desc = '<img src=x onerror="window.__xss=1"> 저녁 모임\n둘째 줄'
    pg.fill('#root input[aria-label="모임 날짜"]', "2027-02-06")
    pg.fill('#root textarea[aria-label="간단한 설명 (선택)"]', raw_desc)
    pg.locator("#root").get_by_role("button", name="모임 생성", exact=True).click()
    pg.wait_for_timeout(350)
    rt = c.text()
    check("P1 날짜 지정 생성 → 모임방에 '날짜: 2027-02-06' 표시 · data-room-date=2027-02-06",
          pg.evaluate("window.__tc3App.state.mode") == "room" and "날짜: 2027-02-06" in rt
          and c.attr("#root [data-room-date]", "data-room-date") == "2027-02-06", rt[:200])
    xss = pg.evaluate("""() => {
      const el = document.querySelector('#root [data-room-description]');
      return { xss: window.__xss === undefined ? null : window.__xss, hasImg: !!document.querySelector('#root [data-room-description] img'),
               text: el ? el.textContent : null };
    }""")
    check("P2 설명 XSS 안전 렌더 — <img> 요소 생성 0 · onerror 실행 0 · textContent 로 그대로 표시",
          xss["xss"] is None and xss["hasImg"] is False and xss["text"] == raw_desc, xss)
    slug = pg.evaluate("window.__tc3App.state.params.slug")
    dto = pg.evaluate("""async (slug) => { const l = await window.__tc3App.getAdapter('a').gatherings.list({ limit: 50 });
      const g = l.items.find(x => x.slug === slug); return g ? { date: g.date, dateTbd: g.dateTbd, description: g.description } : null; }""", slug)
    check("P3 list DTO — date=2027-02-06 · dateTbd=false · description 저장",
          dto and dto["date"] == "2027-02-06" and dto["dateTbd"] is False and dto["description"] == raw_desc, dto)
    check("P4 호스트에게 '모임 정보 수정' 버튼 표시", pg.locator('#root [data-action="edit-gathering"]').count() == 1)
    pg.locator('#root [data-action="edit-gathering"]').click()
    pg.wait_for_timeout(120)
    check("P5 수정 폼 열림 — 기존 날짜·설명 채워짐 · 날짜 미정 미체크",
          pg.locator('#root form[data-gathering-form="edit"]').count() == 1
          and pg.locator('#root form[data-gathering-form="edit"] input[aria-label="모임 날짜"]').input_value() == "2027-02-06"
          and pg.locator('#root form[data-gathering-form="edit"] textarea[aria-label="간단한 설명 (선택)"]').input_value() == raw_desc
          and not pg.locator('#root form[data-gathering-form="edit"] input[aria-label="날짜 미정"]').is_checked())
    pg.fill('#root form[data-gathering-form="edit"] input[aria-label="모임 날짜"]', "2027-02-10")
    pg.fill('#root form[data-gathering-form="edit"] textarea[aria-label="간단한 설명 (선택)"]', "수정된 설명")
    pg.locator("#root").get_by_role("button", name="모임 정보 저장", exact=True).click()
    pg.wait_for_timeout(300)
    rt2 = c.text()
    check("P6 호스트 수정 저장 → '날짜: 2027-02-10' · '수정된 설명' · 토스트",
          "날짜: 2027-02-10" in rt2 and "수정된 설명" in rt2 and "모임 정보를 저장했습니다." in c.status(), (rt2[:160], c.status()))
    pg.locator('#root [data-action="edit-gathering"]').click()
    pg.wait_for_timeout(120)
    pg.locator('#root form[data-gathering-form="edit"] input[aria-label="날짜 미정"]').check()
    check("P7 수정 폼에서 '날짜 미정' 체크 시 날짜 입력 비활성", pg.locator('#root form[data-gathering-form="edit"] input[aria-label="모임 날짜"]').is_disabled())
    pg.locator("#root").get_by_role("button", name="모임 정보 저장", exact=True).click()
    pg.wait_for_timeout(300)
    rt3 = c.text()
    check("P8 날짜 미정으로 저장 → '날짜: 미정' · data-room-date=tbd",
          "날짜: 미정" in rt3 and c.attr("#root [data-room-date]", "data-room-date") == "tbd", rt3[:120])
    # 비호스트(참석자): 수정 버튼 없음 · 날짜는 그대로 표시
    c.set_actor("b", "홍길동")
    c.show("room", {"slug": "demo-room-1"})
    check("P9 참석자(비호스트) 모임방 — 수정 버튼 없음 · 시드 날짜 표시(날짜: 2027-01-10)",
          pg.locator('#root [data-action="edit-gathering"]').count() == 0 and "날짜: 2027-01-10" in c.text(), c.text()[:160])
    err = pg.evaluate("""async () => { try { await window.__tc3App.getAdapter('b').demoRoom.update('demo-room-1', { date: '2027-01-11', dateTbd: false, description: '남의 수정' }); return null; }
      catch (e) { return e.code || String(e); } }""")
    check("P10 비호스트 수정 시도 → not_host 거부", err == "not_host", err)
    check("P11 UI 오류 없음", not [e for e in c.errors if "pageerror" in e or "console.error" in e], c.errors[:3])
    c.close()


def main():
    sections = [sec_a, sec_b, sec_c, sec_d, sec_e, sec_f, sec_g, sec_h, sec_i, sec_j, sec_m, sec_n, sec_o, sec_p, sec_k]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for fn in sections:
            try:
                fn(browser)
            except Exception as e:
                import traceback
                traceback.print_exc()
                check("%s 섹션 예외" % fn.__name__, False, str(e))
        browser.close()
    try:
        sec_l()
    except Exception as e:
        check("sec_l 예외", False, str(e))

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    print("\n" + "=" * 64)
    print("Stage 4B.3 UI 회귀: 통과 %d · 실패 %d" % (passed, failed))
    print("=" * 64)
    out = os.path.join(HERE, "stage4b3_results.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "failed": failed, "results": RESULTS}, f, ensure_ascii=False, indent=2)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
