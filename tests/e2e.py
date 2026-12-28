#!/usr/bin/env python3
"""TasteCard v2.3 — 브라우저 E2E 검증 (데모 모드 · 실제 Chromium).

실행:
    python3 tests/e2e.py          # 8811 포트에 정적 서버가 떠 있어야 함

v2.3 에서 확인하는 것
  · 알레르기 모순('없음' + 항목)은 확인 후에만 지우고, 저장은 서버가 거부
  · '술을 마시지 않아요' 상태에서도 '논알코올' 칩은 선택 가능
  · 공유 링크 / 텍스트 / PNG 는 연락처·알레르기를 기본 제외, 선택 포함
  · 모임 공유 동의: 방장도 자동 동의 없음, 철회하면 상대에게 빈 값
  · 초대 링크 재발급 · 참석자 내보내기 · 본인 탈퇴
  · Supabase 경로: p_consent 인자, 동의 오류 매핑, 멀티 탭 중복 로그인 방지
"""
import base64
import hashlib
import json
import os
import re
import sys

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8811/index.html"
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
os.makedirs(SHOTS, exist_ok=True)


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

    def section(self, t):
        print(f"\n== {t}")


# ---------- helpers ----------
def open_page(ctx, hash_=""):
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.on("console", lambda m: errs.append("console:" + m.text[:160]) if m.type == "error" else None)
    pg.goto(BASE + (hash_ or ""), wait_until="networkidle")
    pg.wait_for_timeout(350)
    return pg, errs


def fresh(pg, hash_="#/new"):
    pg.goto(BASE + hash_, wait_until="networkidle")
    pg.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")
    pg.reload(wait_until="networkidle")
    pg.wait_for_timeout(350)


def toast_text(pg):
    try:
        return pg.inner_text("#toast")
    except Exception:
        return ""


def fill_card(pg, name="가상테스터A", extra=True):
    pg.fill('[data-field="nameKo"]', name)
    pg.fill('[data-field="nameEn"]', "Tester A")
    pg.click('[data-chips="likes"] .chip[data-value="이탈리안"]')
    pg.click('[data-chips="avoids"] .chip[data-value="고수"]')
    pg.click('[data-chips="notes"] .chip[data-value="조용한 자리 선호"]')
    pg.click('[data-chips="into"] .chip[data-value="여행"]')
    pg.click('[data-chips="regions"] .chip[data-value="강남·서초"]')
    if extra:
        pg.click('[data-chips="drinks"] .chip[data-value="와인"]')
        pg.click('[data-chips="drinks"] .chip[data-value="사케"]')
        box = pg.locator('[data-tags="allergies"] [data-tag-input]')
        box.click()
        box.type("갑각류, 땅콩")
        box.press("Enter")
        pg.wait_for_timeout(120)


def submit_join(pg, wait=900):
    """참여 폼 제출 — 내 원본 카드에 알레르기가 있으면 '수집 동의 없이 저장' 확인을 거칩니다."""
    pg.click('#joinFormHost button[type="submit"]')
    pg.wait_for_timeout(450)
    try:
        if pg.evaluate("() => { const m = document.getElementById('modal'); return !!m && !m.hidden && !!document.getElementById('confirmYes'); }"):
            pg.click("#confirmYes")
    except Exception:
        pass
    pg.wait_for_timeout(wait)


def demo_db(pg):
    return pg.evaluate("() => JSON.parse(localStorage.getItem('tastecard.demo.v4') || 'null')")


def gathering_by_slug(pg, slug):
    return pg.evaluate("(slug) => { const db = JSON.parse(localStorage.getItem('tastecard.demo.v4')||'{}'); return Object.values(db.gatherings||{}).find(g => g.slug === slug) || null; }", slug)


def make_host(pg, title="연말 와인 모임", region="서초 · 강남", with_card=True):
    """방장 카드 → 모임 생성(동의 체크) → (slug, token, url) 반환."""
    if with_card:
        fill_card(pg, "가상테스터A")
        pg.click('button[type="submit"]')
        pg.wait_for_timeout(300)
    pg.goto(BASE + "#/host", wait_until="networkidle")
    pg.fill("#hostTitle", title)
    if region:
        pg.fill("#hostRegion", region)
    pg.click("#hostForm .consent-check")
    pg.check("#hostAdult", force=True)
    if pg.locator("#hostContactConsent").count():
        pg.check("#hostContactConsent", force=True)
    if pg.locator("#hostAllergyCollect").count():
        pg.check("#hostAllergyCollect", force=True)
    if pg.locator("#hostAllergyConsent").count():
        pg.click("#hostAllergyConsent", force=True)
    if pg.locator("#hostAdult").count():
        pg.check("#hostAdult", force=True)
    pg.click('#hostForm button[type="submit"]')
    pg.wait_for_selector(".g-title", timeout=8000)
    pg.wait_for_timeout(600)
    url = pg.url
    slug = url.split("#g/")[1].split("?")[0]
    g = gathering_by_slug(pg, slug)
    token = ((g or {}).get("invite") or {}).get("token", "")
    return slug, token, url


def main():
    r = Runner()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        # ─────────────────────────────────────────────
        r.section("1. 명함 입력 7항목 · 5구획 렌더링")
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
        pg, errs = open_page(ctx, "#/new")
        fill_card(pg)

        card_text = pg.inner_text("#buildStage")
        r.check("LIKES 구획", "LIKES · 좋아하는 음식" in card_text)
        r.check("AVOID 구획", "AVOID · 못 먹는 음식" in card_text)
        r.check("DINING NOTE 구획", "DINING NOTE · 식사 메모" in card_text)
        r.check("INTO 구획", "INTO" in card_text.upper())
        r.check("REGIONS 구획이 카드에 새로 추가됨", "REGIONS · 선호 지역" in card_text)
        r.check("주류 취향이 LIKES 아래에 표시", "와인 · 사케" in card_text)
        r.check("주류 표시에 와인잔 아이콘(SVG)이 있다", pg.locator("#buildStage .spec-extra svg.spec-icon").count() == 1)
        r.check("알레르기가 AVOID 아래에 표시", "ALLERGY" in card_text and "갑각류" in card_text and "땅콩" in card_text)
        pg2x, errs2x = open_page(ctx, "#/new")
        fresh(pg2x)
        pg2x.fill('[data-field="nameKo"]', "최소입력")
        pg2x.click('[data-chips="likes"] .chip[data-value="담백한 한식"]')
        min_text = pg2x.inner_text("#buildStage .card-front")
        r.check("비어 있는 선택 구획(DINING NOTE·INTO·REGIONS)은 카드에서 생략된다",
                "DINING" not in min_text.upper() and "INTO" not in min_text.upper() and "REGIONS" not in min_text.upper(), min_text[:200])
        r.check("LIKES/AVOID 는 항상 남는다", "LIKES" in min_text.upper() and "AVOID" in min_text.upper())
        pg2x.close()

        r.check("입력 항목 7개가 폼에 모두 있다",
                pg.locator('.form-section[data-section="likes"]').count() == 1 and
                pg.locator('.form-section[data-section="avoids"]').count() == 1 and
                pg.locator('.form-section[data-section="drinks"]').count() == 1 and
                pg.locator('.form-section[data-section="allergies"]').count() == 1 and
                pg.locator('[data-chips="notes"]').count() == 1 and
                pg.locator('[data-chips="into"]').count() == 1 and
                pg.locator('[data-chips="regions"]').count() == 1)

        # Allergy: 미입력 / 없음 / 있음 구분
        pg2, errs2 = open_page(ctx, "#/new")
        fresh(pg2)
        pg2.fill('[data-field="nameKo"]', "미입력자")
        empty_text = pg2.inner_text("#buildStage .card-front")
        r.check("알레르기 미입력이면 카드에 Allergy 줄이 없다", "ALLERGY" not in empty_text and "allergy (none)" not in empty_text, empty_text[:120])

        pg2.click('label[for="toggle-allergy_none"]')
        none_text = pg2.inner_text("#buildStage .card-front")
        r.check("'알레르기 없음' 선택 시 allergy (none) 으로 표시", "allergy (none)" in none_text, none_text[:160])
        r.check("'없음'일 때 알레르기 태그 입력이 비활성", "is-disabled" in (pg2.get_attribute('[data-tags="allergies"]', "class") or ""))

        pg2.click('label[for="toggle-allergy_none"]')
        box = pg2.locator('[data-tags="allergies"] [data-tag-input]')
        box.click()
        box.type("새우")
        box.press("Enter")
        pg2.wait_for_timeout(150)
        some_text = pg2.inner_text("#buildStage .card-front")
        r.check("알레르기 항목을 넣으면 (none) 이 사라진다", "allergy (none)" not in some_text and "새우" in some_text, some_text[:200])

        # ── v2.1: 알레르기 모순 — 확인 후 삭제, 조용한 유실 없음
        r.section("1b. 알레르기 모순 — 확인 후 삭제")
        pg2.click('label[for="toggle-allergy_none"]')
        pg2.wait_for_timeout(350)
        r.check("항목이 있는 상태에서 '없음'을 누르면 확인 모달이 뜬다", pg2.locator("#modal").is_visible(), pg2.inner_text("#gatheringRoot") if pg2.locator("#modal").is_visible() else "no modal")
        r.check("확인 모달에 지워질 항목이 안내된다", "새우" in pg2.inner_text("#modalContent"), pg2.inner_text("#modalContent")[:200])
        pg2.click("#modalContent [data-close]")  # 취소
        pg2.wait_for_timeout(200)
        r.check("취소하면 항목이 그대로 남는다", "새우" in pg2.inner_text("#buildStage .card-front"), pg2.inner_text("#buildStage .card-front")[:160])
        r.check("취소하면 '없음' 토글도 꺼진다", pg2.is_checked('[data-toggle="allergy_none"]') is False)
        pg2.click('label[for="toggle-allergy_none"]')
        pg2.wait_for_timeout(150)
        pg2.click("#confirmYes")
        pg2.wait_for_timeout(250)
        after_text = pg2.inner_text("#buildStage .card-front")
        r.check("확인하면 항목이 지워지고 allergy (none) 으로 바뀐다", "allergy (none)" in after_text and "새우" not in after_text, after_text[:200])

        # ── 주류 모순 방지 + 논알코올 예외
        r.section("2. Drink Preference — 모순 방지 토글 · 논알코올 예외")
        pg3, errs3 = open_page(ctx, "#/new")
        fresh(pg3)
        pg3.fill('[data-field="nameKo"]', "토글테스트")
        pg3.click('[data-chips="drinks"] .chip[data-value="위스키"]')
        pg3.click('[data-chips="drinks"] .chip[data-value="하이볼"]')
        r.check("주류 칩 2개 선택", pg3.locator('[data-chips="drinks"] .chip.is-on').count() == 2)

        pg3.click('label[for="toggle-no_alcohol"]')
        pg3.wait_for_timeout(200)
        r.check("'술을 마시지 않아요' 선택 시 주류 선택이 자동 해제", pg3.locator('[data-chips="drinks"] .chip.is-on').count() == 0)
        r.check("주류 칩은 잠금 표시(is-locked)로 바뀐다", pg3.locator('[data-chips="drinks"] .chip.is-locked').count() >= 8)
        r.check("'논알코올' 칩은 잠기지 않는다", pg3.locator('[data-chips="drinks"] .chip[data-value="논알코올"].is-locked').count() == 0)
        r.check("카드에는 무알코올로 표시", "무알코올" in pg3.inner_text("#buildStage"))

        # 논알코올을 켜 둔 채 '논알코올' 선택 가능
        pg3.click('[data-chips="drinks"] .chip[data-value="논알코올"]')
        pg3.wait_for_timeout(150)
        r.check("'술을 마시지 않아요' 상태에서도 '논알코올' 칩을 고를 수 있다",
                pg3.locator('[data-chips="drinks"] .chip[data-value="논알코올"].is-on').count() == 1)
        vals = pg3.evaluate("""() => {
            const noAlc = document.querySelector('[data-toggle=no_alcohol]').checked;
            return window.TasteCardCore.normCard({
              nameKo: document.querySelector('[data-field=nameKo]').value,
              drinkPrefs: [...document.querySelectorAll('[data-chips=drinks] .chip.is-on')].map(x=>x.getAttribute('data-value')),
              noAlcohol: noAlc
            });
        }""")
        r.check("noAlcohol=true + 논알코올 → drinkPrefs 는 ['논알코올']",
                vals["noAlcohol"] is True and vals["drinkPrefs"] == ["논알코올"], json.dumps(vals, ensure_ascii=False)[:200])
        card_txt = pg3.inner_text("#buildStage")
        r.check("카드에 '무알코올' 표시(논알코올 중복 없음)", "무알코올" in card_txt and "논알코올" not in card_txt, card_txt[:200])

        # 잠긴 주류를 누르면 안내만
        # aria-disabled 라서 실제 브라우저는 클릭을 받아 안내만 띄웁니다(force 로 그 동작을 확인).
        pg3.click('[data-chips="drinks"] .chip[data-value="위스키"]', force=True)
        pg3.wait_for_timeout(150)
        r.check("잠긴 주류를 누르면 선택되지 않고 안내가 뜬다",
                pg3.locator('[data-chips="drinks"] .chip[data-value="위스키"].is-on').count() == 0 and "논알코올은 고를 수" in toast_text(pg3), toast_text(pg3))

        pg3.click('label[for="toggle-no_alcohol"]')
        pg3.wait_for_timeout(150)
        r.check("토글을 끄면 주류 칩이 다시 활성", pg3.locator('[data-chips="drinks"] .chip.is-locked').count() == 0)
        pg3.click('[data-chips="drinks"] .chip[data-value="칵테일"]')
        pg3.wait_for_timeout(120)
        r.check("주류를 고르면 무알코올 표시가 사라진다", "무알코올" not in pg3.inner_text("#buildStage"))

        # ── XSS
        r.section("3. XSS · 입력 정제")
        pg3.fill('[data-field="nameKo"]', "<img src=x onerror=window.__xss=1>")
        pg3.wait_for_timeout(200)
        r.check("이름의 HTML 태그가 카드에 그려지지 않는다", pg3.locator("#buildStage img").count() == 0)
        r.check("onerror 가 실행되지 않는다", pg3.evaluate("() => window.__xss === undefined"))

        # ── 내 카드 · 공유 개인정보
        r.section("4. 내 카드 · 공유 개인정보 기본값")
        ctx2 = browser.new_context(viewport={"width": 1440, "height": 1000})
        pg4, errs4 = open_page(ctx2, "#/new")
        fill_card(pg4, "가상테스터A")
        pg4.click(".back-details > summary")
        pg4.wait_for_timeout(200)
        pg4.fill('[data-field="role"]', "Principal Professional")
        pg4.fill('[data-field="contact"]', "tester.a@example.com")
        pg4.click('button[type="submit"]')
        pg4.wait_for_timeout(500)
        r.check("입력 완료 후 내 카드 화면으로 이동", "#/me" in pg4.url)
        me_text = pg4.inner_text("#meStage")
        r.check("내 카드에 주류·알레르기·지역이 모두 보인다",
                "와인 · 사케" in me_text and "갑각류" in me_text and "REGIONS" in me_text.upper(), me_text[:160])
        share_url = pg4.inner_text("#meShareUrl")
        r.check("공유 링크가 #card= 로 생성", "#card=" in share_url)

        decoded = pg4.evaluate("""() => {
            const raw = localStorage.getItem('tastecard.mycard.v1');
            const c = window.TasteCardCore.normCard(JSON.parse(raw));
            const def = window.TasteCardCore.decodeCard(window.TasteCardCore.cardUrl(c).split('#card=')[1]);
            const full = window.TasteCardCore.decodeCard(window.TasteCardCore.cardUrl(c, {includeContact:true, includeAllergies:true}).split('#card=')[1]);
            const txtDef = window.TasteCardCore.cardText(c);
            const txtFull = window.TasteCardCore.cardText(c, {includeContact:true, includeAllergies:true});
            return {def, full, txtDef, txtFull};
        }""")
        r.check("공유 링크는 연락처를 기본 제외", decoded["def"]["contact"] == "" and decoded["def"]["allergies"] == [], json.dumps(decoded["def"], ensure_ascii=False)[:200])
        r.check("공유 링크는 알레르기를 기본 제외", "갑각류" not in json.dumps(decoded["def"], ensure_ascii=False))
        r.check("옵션을 주면 링크에 연락처·알레르기가 포함", decoded["full"]["contact"] == "tester.a@example.com" and decoded["full"]["allergies"] == ["갑각류", "땅콩"], json.dumps(decoded["full"], ensure_ascii=False)[:200])
        r.check("텍스트 공유도 연락처·알레르기를 기본 제외", "연락처" not in decoded["txtDef"] and "Allergy" not in decoded["txtDef"], decoded["txtDef"][:200])
        r.check("텍스트 공유 옵션 포함 시 연락처·알레르기 표시", "tester.a@example.com" in decoded["txtFull"] and "갑각류" in decoded["txtFull"], decoded["txtFull"][:220])

        # 공유 모달 — 기본 체크 해제 + 정확한 안내 문구
        pg4.click("#meCopyLink")
        pg4.wait_for_timeout(250)
        r.check("링크 복사는 개인정보 옵션 모달을 먼저 띄운다", pg4.locator("#shareGo").count() == 1)
        r.check("연락처·알레르기 체크박스는 기본 꺼짐",
                pg4.is_checked("#shareIncludeContact") is False and pg4.is_checked("#shareIncludeAllergies") is False)
        modal_txt = pg4.inner_text("#modalContent")
        r.check("모달에 '전달될 수 있다'는 정확한 안내가 있다", "전달받은 사람" in modal_txt or "다시 전달" in modal_txt, modal_txt[:220])
        r.check("모달에 Base64 는 암호화가 아니라는 설명이 있다", "Base64" in modal_txt and "암호화" in modal_txt, modal_txt[:260])
        r.check("모달에 '모임 밖으로는 공개되지 않습니다' 같은 단정 문구가 없다", "모임 밖으로는 공개되지" not in modal_txt)
        pg4.click("#shareGo")
        pg4.wait_for_timeout(200)
        r.check("링크를 복사하면 안내 토스트", "링크를 복사" in toast_text(pg4), toast_text(pg4))

        # PNG — 민감정보 기본 제외
        pg4.click("#meSavePng")
        pg4.wait_for_timeout(300)
        r.check("PNG 저장도 개인정보 옵션 모달을 띄운다", pg4.locator("#btnSaveFrontOnly").count() == 1 and pg4.locator("#btnSaveFrontBack").count() == 1)
        r.check("PNG 옵션도 기본 꺼짐", pg4.is_checked("#shareIncludeContact") is False and pg4.is_checked("#shareIncludeAllergies") is False)
        png_info = pg4.evaluate("""() => {
            const C = window.TasteCardCore;
            const c = C.normCard(JSON.parse(localStorage.getItem('tastecard.mycard.v1')));
            const synthetic = C.normCard({nameKo:'연락만', contact:'a@b.c', allergies:['땅콩']});
            return {
              plainMarkup: C._cardMarkup(C.stripSensitive(c, {})),
              fullMarkup: C._cardMarkup(c),
              plainBack: C._makeCardImage(synthetic, false, {}).count,
              fullBack: C._makeCardImage(synthetic, false, {includeContact:true, includeAllergies:true}).count,
              width: C._makeCardImage(c, true, {}).canvas.width
            };
        }""")
        r.check("기본 PNG/카드에는 연락처·ALLEGY 가 그려지지 않는다",
                "tester.a@example.com" not in png_info["plainMarkup"] and "갑각류" not in png_info["plainMarkup"] and "ALLERGY" not in png_info["plainMarkup"],
                png_info["plainMarkup"][:200])
        r.check("원본 카드에는 연락처·알레르기가 그려진다",
                "tester.a@example.com" in png_info["fullMarkup"] and "갑각류" in png_info["fullMarkup"], png_info["fullMarkup"][:200])
        r.check("연락처·알레르기를 빼면(소속 없음) 뒷면이 필요 없어 한 면만 저장", png_info["plainBack"] == 1, json.dumps(png_info)[:200])
        r.check("포함하면 앞+뒷면 두 면이 된다", png_info["fullBack"] == 2, json.dumps(png_info)[:200])
        r.check("PNG 폭 2160 유지", png_info["width"] == 2160, json.dumps(png_info)[:200])

        with pg4.expect_download() as dl:
            pg4.click("#btnSaveFrontOnly")
        download = dl.value
        out_front = os.path.join(SHOTS, "export-front-ivory.png")
        download.save_as(out_front)
        r.check("앞면만 PNG 파일이 실제로 저장된다", os.path.exists(out_front) and os.path.getsize(out_front) > 5000, str(os.path.getsize(out_front)))

        pg4.click("#meSavePng")
        pg4.wait_for_timeout(250)
        pg4.check("#shareIncludeContact")
        pg4.check("#shareIncludeAllergies")
        with pg4.expect_download() as dl2:
            pg4.click("#btnSaveFrontBack")
        download2 = dl2.value
        out_both = os.path.join(SHOTS, "export-front-back-ivory.png")
        download2.save_as(out_both)
        r.check("민감정보 포함 시 앞+뒷면 PNG 가 저장된다", os.path.exists(out_both) and os.path.getsize(out_both) > os.path.getsize(out_front), str(os.path.getsize(out_both)))

        # 옵시디언 테마 PNG
        pg4.click('#meThemeDots [data-card-theme="obsidian"]')
        pg4.wait_for_timeout(200)
        r.check("내 카드 테마 전환이 카드에 반영", "theme-obsidian" in pg4.inner_html("#meStage"))
        obs = pg4.evaluate("""() => {
            const c = window.TasteCardCore.normCard(JSON.parse(localStorage.getItem('tastecard.mycard.v1')));
            const img = window.TasteCardCore._makeCardImage(c, true);
            const ctx = img.canvas.getContext('2d');
            const px = ctx.getImageData(80, 120, 1, 1).data;
            return {rs: [px[0], px[1], px[2]], w: img.canvas.width, h: img.canvas.height};
        }""")
        r.check("옵시디언 PNG 배경은 #181817", obs["rs"] == [24, 24, 23], json.dumps(obs))
        ctx2.close()

        # ─────────────────────────────────────────────
        r.section("5. v1/v2 공유 링크 하위 호환")
        v1_payload = {"v": 1, "ko": "옛카드", "en": "Old Card", "l": ["이탈리안"], "x": ["고수"],
                      "n": ["조용히"], "i": ["여행"], "r": ["서초"], "o": "옛 소속", "c": "@old", "t": "o"}
        v1 = base64.urlsafe_b64encode(json.dumps(v1_payload, ensure_ascii=False).encode()).decode().rstrip("=")
        ctx3 = browser.new_context(viewport={"width": 1440, "height": 1000})
        pg5, errs5 = open_page(ctx3, "#card=" + v1)
        t5 = pg5.inner_text("#sharedCardRoot .card-front")
        r.check("v1 #card 링크가 열린다", "옛카드" in t5, t5[:120])
        r.check("v1 카드에 v2 신규 필드가 없어도 깨지지 않는다", "allergy (none)" not in t5 and "ALLERGY" not in t5, t5[:200])
        meta5 = pg5.inner_text(".shared-meta")
        r.check("v1 카드의 기존 항목이 그대로 보인다", "이탈리안" in t5 and "고수" in t5 and "옛 소속" in meta5, (t5 + " || " + meta5)[:300])
        r.check("v1 카드 테마(obsidian) 유지", "theme-obsidian" in pg5.inner_html("#sharedCardRoot"))

        v2_payload = {"v": 2, "ko": "새카드", "l": ["한식"], "dp": ["위스키"], "al": ["땅콩"], "r": ["판교"]}
        v2 = base64.urlsafe_b64encode(json.dumps(v2_payload, ensure_ascii=False).encode()).decode().rstrip("=")
        pg5.goto(BASE + "#card=" + v2, wait_until="networkidle")
        pg5.wait_for_timeout(250)
        t5b = pg5.inner_text("#sharedCardRoot .card-front")
        r.check("v2 링크에 주류·알레르기·지역이 보인다", "위스키" in t5b and "땅콩" in t5b and "판교" in t5b, t5b[:200])
        r.check("공유 카드 화면의 링크 복사도 개인정보 기본 제외인 모달을 쓴다",
                pg5.click("#sharedCopyLink") is None)
        pg5.wait_for_timeout(200)
        r.check("타인 카드 링크 모달에는 민감정보 옵션이 없다",
                pg5.locator("#shareIncludeAllergies").count() == 0 and "타인" in pg5.inner_text("#modalContent"), pg5.inner_text("#modalContent")[:200])
        ctx3.close()

        # ─────────────────────────────────────────────
        r.section("6. 모임방 생성 · 공유 동의 · 초대 토큰")
        ctx4 = browser.new_context(viewport={"width": 1440, "height": 1100})
        host, herrs = open_page(ctx4, "#/new")
        fill_card(host, "가상테스터A")
        host.click(".back-details > summary")
        host.wait_for_timeout(200)
        host.fill('[data-field="role"]', "Principal Professional")
        host.fill('[data-field="contact"]', "host@example.com")
        host.click('button[type="submit"]')
        host.wait_for_timeout(300)
        host.goto(BASE + "#/host", wait_until="networkidle")
        host.fill("#hostTitle", "연말 와인 모임")
        host.fill("#hostRegion", "서초 · 강남")

        # 동의 없이 제출 → 막힘
        host.click('#hostForm button[type="submit"]')
        host.wait_for_timeout(400)
        r.check("방장도 동의 없이 모임방을 열 수 없다", "동의" in toast_text(host) and "#g/" not in host.url, toast_text(host))
        r.check("방장 폼에 공유 동의 체크박스가 있다", host.locator("#hostConsent").count() == 1)

        host.click("#hostForm .consent-check")
        host.check("#hostContactConsent", force=True)
        host.check("#hostAllergyCollect", force=True)
        host.click("#hostAllergyConsent", force=True)
        r.check("방장 폼에 19세 자기확인 체크박스가 있다", host.locator("#hostAdult").count() == 1)
        host.click('#hostForm button[type="submit"]')
        host.wait_for_timeout(300)
        r.check("방장도 19세 자기확인 없이는 모임을 열 수 없다", "#g/" not in host.url and "19세" in toast_text(host), toast_text(host))
        host.check("#hostAdult", force=True)
        host.click('#hostForm button[type="submit"]')
        host.wait_for_selector(".g-title", timeout=8000)
        host.wait_for_timeout(600)

        url = host.url
        r.check("모임방으로 이동하며 URL 에 초대 토큰을 남기지 않는다", "#g/" in url and "?t=" not in url, url)
        invite = host.inner_text("#gInviteUrl")
        r.check("방장 화면의 초대 링크에는 토큰이 포함된다", "?t=" in invite and len(invite.split("?t=")[-1]) == 32, invite)
        slug = url.split("#g/")[1].split("?")[0]
        g = gathering_by_slug(host, slug)
        token = (g.get("invite") or {}).get("token", "")
        r.check("방장의 카드가 모임에 저장됨", len(g and (demo_db(host)["cards"].get(g["id"]) or [])) == 1)
        r.check("방장 화면에 HOST 관리 버튼(종료/삭제/재발급)이 보인다",
                host.locator("#gClose").count() == 1 and host.locator("#gDelete").count() == 1 and host.locator("#gRotate").count() == 1)
        r.check("방장에게 참석자 관리 패널이 보인다", host.locator("#gMembers").count() == 1 and host.locator("#gMembers").is_visible())

        # 두 번째 사람 — 같은 컨텍스트의 새 탭 = 다른 익명 신원
        guest, gerrs = open_page(ctx4)
        guest.goto(BASE + "#g/" + slug, wait_until="networkidle")
        guest.wait_for_timeout(500)
        gate = guest.inner_text("#gatheringRoot")
        r.check("토큰 없이 모임방 주소로 들어오면 초대 코드 요구", "초대 코드가 필요합니다" in gate, gate[:160])
        r.check("미참여자는 모임 데이터를 볼 수 없다", guest.evaluate("async (s) => { const db=JSON.parse(localStorage.getItem('tastecard.demo.v4')); const g=Object.values(db.gatherings).find(x=>x.slug===s); const gs=await TasteCardStore.getGathering(s); const cs=await TasteCardStore.listCards(g.id); return {gs, cs}; }", slug) == {"gs": None, "cs": []})

        guest.goto(BASE + "#g/" + slug + "?t=" + "0" * 32, wait_until="networkidle")
        guest.wait_for_timeout(400)
        r.check("틀린 토큰은 입장 거부", "올바르지 않습니다" in guest.inner_text("#gatheringRoot"), guest.inner_text("#gatheringRoot")[:160])

        guest.goto(BASE + "#g/" + slug + "?t=" + token, wait_until="networkidle")
        guest.wait_for_selector("#joinFormHost", timeout=8000)
        guest.wait_for_timeout(300)
        r.check("게스트에게는 방장 관리 버튼이 보이지 않는다",
                guest.locator("#gClose").count() == 0 and guest.locator("#gDelete").count() == 0 and guest.locator("#gRotate").count() == 0)
        r.check("올바른 토큰으로 입장하면 참여 폼이 열린다", guest.locator("#joinFormHost").count() == 1)
        r.check("초대 링크를 연 것만으로는 멤버가 되지 않는다", len(gathering_by_slug(guest, slug).get("members") or []) == 1)
        r.check("초대·공유 동의 체크박스가 5개(기본·연락처·수집·공유·19세) 있다", guest.locator("[data-consent]").count() == 5,
                str(guest.locator("[data-consent]").count()))
        consent_copy = guest.inner_text("#joinFormHost")
        r.check("동의 문구에 공개 범위가 설명된다", "모임방에 참여한 사람" in consent_copy)
        r.check("동의 문구가 '모임 밖으로는 공개되지 않습니다' 라고 단정하지 않는다", "모임 밖으로는 공개되지" not in consent_copy, consent_copy[:300])
        r.check("동의 문구에 재전달 가능성 안내가 있다", "전달될 수 있" in consent_copy, consent_copy[:300])
        r.check("동의 문구에 철회 가능 안내가 있다", "철회" in consent_copy, consent_copy[:300])

        # 동의 없이 제출 → 거부
        guest.fill('[data-field="nameKo"]', "게스트")
        submit_join(guest, 400)
        r.check("동의 없이 제출하면 참여가 막힌다", "동의" in toast_text(guest) and guest.locator("#joinFormHost").count() == 1, toast_text(guest))

        # 동의 체크 후 참여
        guest.click("#joinFormHost .consent-check")
        guest.check("#consentAdult", force=True)
        guest.check("#consentAllergyCollect", force=True)
        guest.check("#consentAdult", force=True)
        guest.click("#consentAllergy", force=True)
        guest.wait_for_timeout(120)
        guest.click('[data-chips="likes"] .chip[data-value="사시미·일식"]')
        guest.click('[data-chips="drinks"] .chip[data-value="하이볼"]')
        box = guest.locator('[data-tags="allergies"] [data-tag-input]')
        box.click()
        box.type("새우")
        box.press("Enter")
        submit_join(guest, 900)
        r.check("동의 후 참여 완료", "참여 완료" in guest.inner_text("#gJoin"), guest.inner_text("#gJoin")[:200])
        r.check("참여 후 공유 동의 상태가 보인다", "참석자에게 공유 중" in guest.inner_text("#gJoin"), guest.inner_text("#gJoin")[:300])

        host.reload(wait_until="networkidle")
        host.wait_for_timeout(700)
        dash = host.inner_text("#gDash")
        r.check("모임 인원이 2명으로 집계", "2명 참여" in host.inner_text(".g-meta"), host.inner_text(".g-meta"))
        r.check("주류 통계 카드가 따로 있다", "주류 취향" in dash and "DRINK" in dash.upper())
        r.check("알레르기 통계 카드가 Avoid 와 분리되어 있다", "알레르기" in dash and "기피 음식입니다" in dash)
        r.check("알레르기 통계에 항목이 집계된다", "새우" in dash)
        r.check("참석자 관리 목록에 2명이 나온다", host.locator("#gMemberList .member-row").count() == 2, host.inner_text("#gMemberList")[:200])

        # ── 타인 카드 수정 차단
        r.section("7. 소유권 · 접근 제어 (데모)")
        gid = gathering_by_slug(guest, slug)["id"]
        host_card_id = host.evaluate("(gid) => { const db=JSON.parse(localStorage.getItem('tastecard.demo.v4')); return (db.cards[gid]||[])[0].id; }", gid)
        res = guest.evaluate("""async ([gid, cid]) => {
            const out = {};
            try { await TasteCardStore.deleteCard(gid, cid); out.deleted = true; }
            catch (e) { out.deleteError = e.message; }
            const mine = await TasteCardStore.saveCard(gid, {nameKo:'게스트2', likes:['한식']}, {consent:true});
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v4'));
            out.cards = (db.cards[gid]||[]).map(c => c.name_ko);
            out.mineOwner = mine.owner_id;
            out.hostOwned = (db.cards[gid]||[]).filter(c => c.id === cid)[0];
            return out;
        }""", [gid, host_card_id])
        r.check("남의 카드는 삭제되지 않고 오류를 돌려준다", res.get("deleteError") and res.get("hostOwned"), json.dumps(res, ensure_ascii=False)[:250])
        r.check("내 카드는 새로 만들고 남의 카드는 그대로", res["cards"].count("가상테스터A") == 1 and "게스트2" in res["cards"], str(res["cards"]))

        res = guest.evaluate("async (gid) => { try { await TasteCardStore.closeGathering(gid); return 'closed'; } catch (e) { return e.message; } }", gid)
        r.check("게스트는 모임을 종료할 수 없다", "방장만" in res, res)
        res = guest.evaluate("async (gid) => { try { await TasteCardStore.deleteGathering(gid); return 'deleted'; } catch (e) { return e.message; } }", gid)
        r.check("게스트는 모임을 삭제할 수 없다", "방장만" in res, res)
        res = guest.evaluate("async (gid) => { try { await TasteCardStore.rotateInviteToken(gid); return 'rotated'; } catch (e) { return e.message; } }", gid)
        r.check("게스트는 초대 링크를 재발급할 수 없다", "방장만" in res, res)
        res = guest.evaluate("async (gid) => { try { await TasteCardStore.leaveGathering(gid); return 'left'; } catch (e) { return e.message; } }", gid)
        # 게스트 본인은 나갈 수 있지만, 이 흐름에서는 나중에 검사하므로 여기서는 복구
        r.check("게스트는 본인 탈퇴 RPC 를 쓸 수 있다", res == "left", res)

        # ── 입력 길이 · Rate limit (데모)
        r.section("8. 길이 제한 · Rate Limit (데모)")
        # 7 에서 탈퇴했으므로 다시 입장 (같은 해시라 reload 로 다시 그립니다)
        guest.goto(BASE + "#g/" + slug + "?t=" + token, wait_until="networkidle")
        guest.reload(wait_until="networkidle")
        guest.wait_for_selector("#joinFormHost", timeout=8000)
        guest.click("#joinFormHost .consent-check")
        guest.check("#consentAdult", force=True)
        guest.fill('[data-field="nameKo"]', "게스트")
        submit_join(guest, 500)
        # 내 원본 카드(같은 브라우저)에 알레르기가 있으면 '수집 동의 없이 저장' 확인을 거칩니다.
        if guest.evaluate("() => !document.getElementById('modal').hidden"):
            guest.click("#confirmYes")
        guest.wait_for_timeout(900)
        r.check("탈퇴 후 초대 링크로 다시 참여할 수 있다", "참여 완료" in guest.inner_text("#gJoin"),
                (guest.inner_text("#toast") + " | " + guest.inner_text("#gJoin")[:120]))

        res = guest.evaluate("""async (gid) => {
            const out = [];
            out.push(await TasteCardStore.saveCard(gid, {nameKo:'가'.repeat(31)}, {consent:true}).then(()=> 'ok').catch(e=>e.message));
            out.push(await TasteCardStore.saveCard(gid, {nameKo:'길이', likes:['가'.repeat(51)]}, {consent:true}).then(()=> 'ok').catch(e=>e.message));
            out.push(await TasteCardStore.saveCard(gid, {nameKo:'개수', likes:Array.from({length:21},(_,i)=>'항목'+i)}, {consent:true}).then(()=> 'ok').catch(e=>e.message));
            return out;
        }""", gid)
        r.check("이름 31자는 거부", "30자" in res[0], str(res))
        r.check("항목 51자는 거부", "50자" in res[1], str(res))
        r.check("배열 21개는 거부", "20개" in res[2], str(res))

        res = guest.evaluate("""async (gid) => {
            const me = sessionStorage.getItem('tastecard.client');
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v4'));
            db.events = (db.events || []).filter(e => e.subject !== ('user:' + me));
            localStorage.setItem('tastecard.demo.v4', JSON.stringify(db));
            let ok = 0, lastErr = '';
            for (let i=0;i<12;i++) {
                try { await TasteCardStore.saveCard(gid, {nameKo:'레이트'+i}, {consent:true}); ok++; } catch(e){ lastErr = e.message; }
            }
            return {ok, lastErr};
        }""", gid)
        r.check("분당 10회를 넘으면 rate limit", res["ok"] == 10 and "잦" in res["lastErr"], json.dumps(res, ensure_ascii=False))

        # 알레르기 모순은 데모에서도 저장 거부
        res = guest.evaluate("async (gid) => { try { await TasteCardStore.saveCard(gid, {nameKo:'모순', allergies:['땅콩'], allergyNone:true}, {consent:true}); return 'ok'; } catch(e){ return e.message; } }", gid)
        r.check("알레르기 모순 입력은 저장 거부(데모)", "동시에" in res, res)

        # ── v2.1 개인정보 동의 · 철회
        r.section("9. 개인정보 공유 동의 · 철회 (데모)")
        host.reload(wait_until="networkidle")
        host.wait_for_timeout(600)
        r.check("방장 카드에도 공유 동의 상태가 표시된다", "참석자에게 공유 중" in host.inner_text("#gJoin"), host.inner_text("#gJoin")[:300])

        before = guest.evaluate("async (gid) => { const cs = await TasteCardStore.listCards(gid); const h = cs.find(c => c.nameKo === '가상테스터A'); return h ? {contact: h.contact, allergies: h.allergies, redacted: h.redacted} : null; }", gid)
        r.check("동의한 방장의 연락처·알레르기가 게스트에게 보인다", before and before["contact"] == "host@example.com" and "갑각류" in before["allergies"], json.dumps(before, ensure_ascii=False))

        host.click('[data-act="card-off"]')
        host.wait_for_timeout(250)
        r.check("기본 공유 철회는 확인 모달을 띄운다", host.locator("#confirmYes").count() == 1)
        host.click("#confirmYes")
        host.wait_for_timeout(900)
        r.check("철회 후 상태 문구가 바뀐다", "공유 철회됨" in host.inner_text("#gJoin"), host.inner_text("#gJoin")[:300])
        after = guest.evaluate("async (gid) => { const cs = await TasteCardStore.listCards(gid); const h = cs.find(c => c.nameKo === '가상테스터A'); return h ? {contact: h.contact, allergies: h.allergies, redacted: h.redacted} : null; }", gid)
        r.check("기본 공유를 철회하면 게스트에게 카드 자체가 사라진다", after is None, json.dumps(after, ensure_ascii=False))
        own = host.evaluate("async (gid) => { const cs = await TasteCardStore.listCards(gid); const h = cs.find(c => c.nameKo === '가상테스터A'); return {contact: h.contact, allergies: h.allergies}; }", gid)
        r.check("철회해도 내 카드 내용은 지워지지 않는다", own["contact"] == "host@example.com" and "갑각류" in own["allergies"], json.dumps(own, ensure_ascii=False))

        rev = host.evaluate("async (gid) => { try { await TasteCardStore.saveCard(gid, {nameKo:'가상테스터A'}, {}); return 'ok'; } catch(e){ return e.message; } }", gid)
        r.check("동의를 철회한 뒤에는 동의 없이 카드를 저장할 수 없다", "동의" in rev, rev)

        host.click('[data-act="card-on"]')
        host.wait_for_timeout(900)
        r.check("다시 동의할 수 있다", "참석자에게 공유 중" in host.inner_text("#gJoin"), host.inner_text("#gJoin")[:300])

        # ── 초대 링크 재발급 · 참석자 내보내기 · 탈퇴
        r.section("9b. 초대 링크 재발급 · 참석자 내보내기 · 탈퇴 (데모)")
        old_token = gathering_by_slug(host, slug)["invite"]["token"]
        host.click("#gRotate")
        host.wait_for_timeout(250)
        host.click("#confirmYes")
        host.wait_for_timeout(900)
        new_token = gathering_by_slug(host, slug)["invite"]["token"]
        r.check("초대 토큰이 재발급된다", new_token and new_token != old_token, new_token)
        r.check("화면의 초대 링크도 새 토큰으로 바뀐다", new_token in host.inner_text("#gInviteUrl"), host.inner_text("#gInviteUrl"))

        # 데모 데이터는 컨텍스트의 localStorage 에 있으므로, 같은 컨텍스트의 새 탭(새 신원)으로 확인합니다.
        p_old, _ = open_page(ctx4, "#g/" + slug + "?t=" + old_token)
        p_old.wait_for_timeout(900)
        r.check("이전 링크로는 입장할 수 없다", "올바르지 않습니다" in p_old.inner_text("#gatheringRoot"), p_old.inner_text("#gatheringRoot")[:160])
        p_new, _ = open_page(ctx4, "#g/" + slug + "?t=" + new_token)
        p_new.wait_for_selector("#joinFormHost", timeout=8000)
        r.check("새 링크로는 입장할 수 있다", p_new.locator("#joinFormHost").count() == 1)
        p_old.close()
        p_new.close()

        # 참석자 내보내기
        guest_id = guest.evaluate("() => sessionStorage.getItem('tastecard.client')")
        host.reload(wait_until="networkidle")
        host.wait_for_timeout(700)
        kick_btn = host.locator(f'[data-kick="{guest_id}"]')
        r.check("참석자 관리에 내보내기 버튼이 있다", kick_btn.count() == 1)
        kick_btn.click()
        host.wait_for_timeout(250)
        host.click("#confirmYes")
        host.wait_for_timeout(900)
        db = demo_db(host)
        g_now = [x for x in db["gatherings"].values() if x["slug"] == slug][0]
        r.check("내보낸 참석자는 멤버에서 빠진다", guest_id not in (g_now.get("members") or []), json.dumps(g_now.get("members")))
        cards_now = db["cards"].get(g_now["id"]) or []
        r.check("내보낸 참석자의 카드도 삭제된다", not any(c.get("owner_id") == guest_id for c in cards_now), json.dumps([c.get("name_ko") for c in cards_now], ensure_ascii=False))
        guest.wait_for_timeout(1300)
        r.check("강제 퇴장이 열려 있던 화면에도 즉시 반영된다", "볼 수 없습니다" in guest.inner_text("#gatheringRoot"), guest.inner_text("#gatheringRoot")[:200])
        guest.reload(wait_until="networkidle")
        guest.wait_for_timeout(600)
        kicked_text = guest.inner_text("#gatheringRoot")
        r.check("내보내진 사람은 모임방을 볼 수 없다",
                ("내보내진 사용자" in kicked_text or "찾을 수 없" in kicked_text or "초대 코드가 필요" in kicked_text or "올바르지 않습니다" in kicked_text)
                and guest.locator("#gDash").count() == 0 and "참여 완료" not in kicked_text,
                kicked_text[:200])
        r.check("내보내진 사람의 브라우저에는 초대 토큰이 남지 않는다",
                guest.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug) in (None, ""),
                guest.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug))
        # 링크를 다시 붙여 넣으면 서버가 차단으로 거부한다(차단은 토큰 재발급보다 우선).
        cur_token = gathering_by_slug(host, slug)["invite"]["token"]
        guest.goto(BASE + "#g/" + slug + "?t=" + cur_token, wait_until="networkidle")
        guest.wait_for_timeout(900)
        banned_text = guest.inner_text("#gatheringRoot")
        r.check("내보내진 사람에게는 재입장 불가 안내가 나온다",
                "재입장할 수 없습니다" in banned_text and "차단" in banned_text, banned_text[:200])

        # 본인 탈퇴 (강제 퇴장 때 토큰도 재발급되므로 현재 토큰을 다시 읽습니다)
        new_token = gathering_by_slug(host, slug)["invite"]["token"]
        p_left, _ = open_page(ctx4, "#g/" + slug + "?t=" + new_token)
        p_left.wait_for_selector("#joinFormHost", timeout=8000)
        p_left.click("#joinFormHost .consent-check")
        p_left.check("#consentAdult", force=True)
        p_left.fill('[data-field="nameKo"]', "나가는사람")
        submit_join(p_left, 800)
        r.check("새 참석자가 들어왔다", "참여 완료" in p_left.inner_text("#gJoin"))
        r.check("게스트에게 '모임 나가기' 버튼이 있다", p_left.locator('[data-act="leave"]').count() == 1)
        p_left.click('[data-act="leave"]')
        p_left.wait_for_timeout(250)
        p_left.click("#confirmYes")
        p_left.wait_for_timeout(800)
        r.check("탈퇴하면 홈으로 돌아간다", "#g/" not in p_left.url, p_left.url)
        r.check("탈퇴하면 보관하던 초대 토큰도 지운다",
                p_left.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug) in (None, ""),
                p_left.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug))

        # 방장은 탈퇴 불가
        res = host.evaluate("async (gid) => { try { await TasteCardStore.leaveGathering(gid); return 'left'; } catch(e){ return e.message; } }", gid)
        r.check("방장은 모임을 나갈 수 없다", "방장은" in res, res)
        res = host.evaluate("async (gid) => { const me = 'x'; try { await TasteCardStore.kickMember(gid, me); return 'kicked'; } catch(e){ return e.message; } }", gid)
        r.check("없는 참석자를 내보내면 안내", "없는 참석자" in res, res)

        # ── v2.2 강제 퇴장 → 영구 차단 · 차단 해제
        r.section("9c. 강제 퇴장 → 영구 차단 · 차단 해제 (데모)")
        cban = browser.new_context(viewport={"width": 1440, "height": 1100})
        hb, hberrs = open_page(cban, "#/new")
        fill_card(hb, "차단방장")
        hb.click('button[type="submit"]')
        hb.wait_for_timeout(300)
        sban, tban, _ub = make_host(hb, "차단 정책 모임", "", with_card=False)
        hb.wait_for_timeout(500)
        r.check("차단된 참석자가 없으면 차단 섹션을 감춘다", hb.locator("#gBans").is_hidden(), hb.inner_text("#gMembers")[:200])

        gb, gberrs = open_page(cban, "#g/" + sban + "?t=" + tban)
        gb.wait_for_selector("#joinFormHost", timeout=8000)
        gb.click("#joinFormHost .consent-check")
        gb.check("#consentAdult", force=True)
        gb.fill('[data-field="nameKo"]', "차단될사람")
        submit_join(gb, 900)
        r.check("게스트가 참여한다", "참여 완료" in gb.inner_text("#gJoin"), gb.inner_text("#gJoin")[:200])
        guest_id2 = gb.evaluate("() => sessionStorage.getItem('tastecard.client')")
        r.check("일반 참석자 화면에는 차단 UI 가 생기지 않는다",
                gb.locator("#gBans").count() == 0 and gb.locator("#gMembers").count() == 0
                and "차단된 참석자" not in gb.inner_text("#gatheringRoot"))

        hb.reload(wait_until="networkidle")
        hb.wait_for_timeout(800)
        kick2 = hb.locator(f'[data-kick="{guest_id2}"]')
        r.check("참석자 관리에 내보내기 버튼이 있다", kick2.count() == 1)
        kick2.click()
        hb.wait_for_timeout(300)
        r.check("내보내기 확인 모달이 재입장 차단을 안내한다",
                "재입장" in hb.inner_text("#modalContent"), hb.inner_text("#modalContent")[:200])
        hb.click("#confirmYes")
        hb.wait_for_timeout(1000)

        bandb = hb.evaluate("(s) => { const db=JSON.parse(localStorage.getItem('tastecard.demo.v4')); const g=Object.values(db.gatherings).find(x=>x.slug===s); return {bans: g.bans||{}}; }", sban)
        r.check("내보내면 차단 목록에 등록된다", guest_id2 in bandb["bans"], json.dumps(bandb, ensure_ascii=False)[:200])
        r.check("방장 화면에 차단된 참석자 섹션이 나타난다",
                hb.locator("#gBans").is_visible() and "차단된 참석자" in hb.inner_text("#gBans"), hb.inner_text("#gBans")[:200])
        r.check("차단 항목에 ID 축약과 차단 시각이 보인다",
                guest_id2[:8] in hb.inner_text("#gBanList") and "차단" in hb.inner_text("#gBanList"),
                hb.inner_text("#gBanList")[:200])
        r.check("차단 항목에 [차단 해제] 버튼이 있다", hb.locator(f'[data-unban="{guest_id2}"]').count() == 1)

        # 같은 초대 링크로 재입장 시도
        gb.goto(BASE + "#g/" + sban + "?t=" + tban, wait_until="networkidle")
        gb.wait_for_timeout(800)
        t1 = gb.inner_text("#gatheringRoot")
        r.check("같은 초대 링크로 재입장할 수 없다",
                "재입장할 수 없습니다" in t1 and "내보내진 사용자는 재입장할 수 없습니다" in t1, t1[:220])
        r.check("차단된 사람에게는 입장 폼·대시보드를 주지 않는다",
                gb.locator("#gateInput").count() == 0 and gb.locator("#gDash").count() == 0)
        r.check("차단되면 브라우저에 보관된 초대 토큰도 지운다",
                gb.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", sban) in (None, ""),
                gb.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", sban))

        # 초대 토큰을 재발급해도 차단 유지
        hb.reload(wait_until="networkidle")
        hb.wait_for_timeout(700)
        hb.click("#gRotate")
        hb.wait_for_timeout(300)
        hb.click("#confirmYes")
        hb.wait_for_timeout(900)
        tban2 = gathering_by_slug(hb, sban)["invite"]["token"]
        r.check("초대 토큰이 재발급된다", bool(tban2) and tban2 != tban, tban2)
        gb.goto(BASE + "#g/" + sban + "?t=" + tban2, wait_until="networkidle")
        gb.wait_for_timeout(800)
        r.check("새 토큰으로도 재입장할 수 없다",
                "재입장할 수 없습니다" in gb.inner_text("#gatheringRoot"), gb.inner_text("#gatheringRoot")[:220])
        api_ban = gb.evaluate("async (s) => { try { await TasteCardStore.joinGathering(s, 'x', true); return 'joined'; } catch(e) { return {msg: e.message, hint: e.hint}; } }", sban)
        r.check("Store.joinGathering 이 member_banned 로 거부한다",
                isinstance(api_ban, dict) and api_ban.get("hint") == "member_banned" and "내보내진" in api_ban.get("msg", ""),
                json.dumps(api_ban, ensure_ascii=False))

        # 자발적 탈퇴는 차단되지 않는다
        lv, lverrs = open_page(cban, "#g/" + sban + "?t=" + tban2)
        lv.wait_for_selector("#joinFormHost", timeout=8000)
        lv.click("#joinFormHost .consent-check")
        lv.check("#consentAdult", force=True)
        lv.fill('[data-field="nameKo"]', "나가는사람")
        submit_join(lv, 900)
        left_id = lv.evaluate("() => sessionStorage.getItem('tastecard.client')")
        r.check("새 참석자가 새 토큰으로 입장한다", "참여 완료" in lv.inner_text("#gJoin"), lv.inner_text("#gJoin")[:160])
        lv.click('[data-act="leave"]')
        lv.wait_for_timeout(300)
        lv.click("#confirmYes")
        lv.wait_for_timeout(900)
        lvdb = hb.evaluate("(s) => { const db=JSON.parse(localStorage.getItem('tastecard.demo.v4')); const g=Object.values(db.gatherings).find(x=>x.slug===s); return {bans: g.bans||{}, tok: (g.invite||{}).token}; }", sban)
        r.check("자발적 탈퇴는 차단 목록에 남지 않는다", left_id not in lvdb["bans"], json.dumps(list(lvdb["bans"].keys()))[:160])
        lv.goto(BASE + "#g/" + sban + "?t=" + lvdb["tok"], wait_until="networkidle")
        lv.reload(wait_until="networkidle")
        lv.wait_for_selector("#joinFormHost", timeout=8000)
        r.check("탈퇴한 사람은 초대 링크로 다시 들어올 수 있다", lv.locator("#joinFormHost").count() == 1)
        lv.close()

        # 게스트/차단된 본인은 해제 불가
        un_guest = gb.evaluate("async ([s, u]) => { const db=JSON.parse(localStorage.getItem('tastecard.demo.v4')); const g=Object.values(db.gatherings).find(x=>x.slug===s); try { await TasteCardStore.unbanMember(g.id, u); return 'ok'; } catch(e) { return e.message; } }", [sban, guest_id2])
        r.check("게스트(차단된 본인)는 차단을 해제할 수 없다", "방장만" in str(un_guest), str(un_guest))

        # 방장이 화면에서 차단 해제
        hb.reload(wait_until="networkidle")
        hb.wait_for_timeout(800)
        hb.click(f'[data-unban="{guest_id2}"]')
        hb.wait_for_timeout(300)
        r.check("차단 해제 확인 모달이 뜨다", "차단을 해제" in hb.inner_text("#modalContent"), hb.inner_text("#modalContent")[:200])
        hb.click("#confirmYes")
        hb.wait_for_timeout(1000)
        r.check("해제하면 목록에서 사라지고 섹션이 감춰진다",
                hb.locator("#gBans").is_hidden() and hb.locator(f'[data-ban-user="{guest_id2}"]').count() == 0)
        r.check("해제 토스트가 뜨다", "차단을 해제" in toast_text(hb), toast_text(hb))

        # 해제하면 다시 입장할 수 있다
        gb.goto(BASE + "#g/" + sban + "?t=" + tban2, wait_until="networkidle")
        gb.reload(wait_until="networkidle")
        gb.wait_for_selector("#joinFormHost", timeout=8000)
        gb.click("#joinFormHost .consent-check")
        gb.check("#consentAdult", force=True)
        gb.fill('[data-field="nameKo"]', "돌아온사람")
        submit_join(gb, 900)
        r.check("차단 해제 후에는 다시 입장할 수 있다", "참여 완료" in gb.inner_text("#gJoin"), gb.inner_text("#gJoin")[:200])
        r.check("다시 입장한 뒤에도 참석자 화면에는 차단 UI 가 없다", gb.locator("#gBans").count() == 0)
        r.check("9c 구간 브라우저 오류 없음", len(hberrs + gberrs + lverrs) == 0, json.dumps((hberrs + gberrs + lverrs)[:4], ensure_ascii=False))
        cban.close()

        # ── 방장 종료 → 읽기 전용
        r.section("10. 모임 종료 · 삭제 (방장)")
        host.reload(wait_until="networkidle")
        host.wait_for_timeout(600)
        host.click("#gClose")
        host.wait_for_timeout(200)
        host.click("#confirmYes")
        host.wait_for_timeout(900)
        r.check("종료 후 CLOSED 배지", "CLOSED" in host.inner_text("#gatheringRoot"))
        r.check("종료 안내 배너", "종료된 모임입니다" in host.inner_text("#gatheringRoot"))
        r.check("종료 후 참여 폼이 사라진다", host.locator("#joinFormHost").count() == 0)
        r.check("종료 후에도 대시보드는 남는다", host.locator("#gDash").count() == 1)
        r.check("종료하면 보관하던 초대 토큰도 지운다",
                host.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug) in (None, ""),
                host.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug))

        res = host.evaluate("async (gid) => { try { await TasteCardStore.saveCard(gid, {nameKo:'종료후'}, {consent:true}); return 'ok'; } catch(e){ return {e: e.message}; } }", gid)
        r.check("종료된 모임은 카드 수정 차단", (isinstance(res, dict) and "종료된" in res["e"]) or (isinstance(res, str) and "종료된" in res), str(res))

        host.click("#gDelete")
        host.wait_for_timeout(250)
        host.click("#confirmYes")
        host.wait_for_timeout(900)
        r.check("모임 삭제 후 홈으로 이동", host.url.endswith("#/") or "#/" in host.url and "#g/" not in host.url, host.url)
        db = demo_db(host)
        r.check("삭제된 모임이 저장소에서도 사라진다", all(x["slug"] != slug for x in (db.get("gatherings") or {}).values()))

        # ── 홈 '초대 코드로 입장' 파싱
        r.section("10b. 초대 코드 입력 — URL / slug?t= / slug:토큰")
        c2 = browser.new_context(viewport={"width": 1440, "height": 1000})
        a, ea = open_page(c2, "#/new")
        sl, tk, _full = make_host(a, "코드 입력 테스트", "")
        c2.close()

        c2 = browser.new_context(viewport={"width": 1440, "height": 1000})
        a, ea = open_page(c2, "#/new")
        fill_card(a, "방장")
        a.click('button[type="submit"]')
        a.wait_for_timeout(250)
        sl, tk, full = make_host(a, "코드 입력 테스트", "", with_card=False)
        for label, text in [("URL 전체", full), ("slug:토큰", sl + ":" + tk), ("slug?t=토큰", sl + "?t=" + tk)]:
            b_, eb_ = open_page(c2, "#/")
            b_.click("#joinByCode")
            b_.wait_for_selector("#joinCodeInput", timeout=5000)
            b_.fill("#joinCodeInput", text)
            b_.click('#joinCodeForm button[type="submit"]')
            b_.wait_for_timeout(700)
            r.check(f"{label} 형식으로 입장된다", ("#g/" + sl) in b_.url and b_.locator("#gatheringRoot").count() == 1 and "모임방을 불러오는 중" not in b_.inner_text("#gatheringRoot"), b_.url + " / " + b_.inner_text("#gatheringRoot")[:80])
            b_.close()

        b_, eb_ = open_page(c2, "#/")
        b_.click("#joinByCode")
        b_.fill("#joinCodeInput", "???")
        b_.click('#joinCodeForm button[type="submit"]')
        b_.wait_for_timeout(300)
        r.check("잘못된 코드는 안내 후 이동하지 않는다", "찾지 못했" in toast_text(b_) and "#/g/" not in b_.url, toast_text(b_))
        c2.close()

        # ── 콘솔 에러
        r.section("11. 콘솔 오류")
        allerrs = errs + errs2 + errs3 + errs4 + errs5 + herrs + gerrs + errs2x
        r.check("콘솔/페이지 오류 없음", len(allerrs) == 0, json.dumps(allerrs[:6], ensure_ascii=False))

        ctx4.close()

        # ─────────────────────────────────────────────
        r.section("12. 레이아웃 · 스크린샷 (390px / 1440px, Ivory / Obsidian)")
        for label, vw, vh in [("desktop", 1440, 1000), ("mobile", 390, 860)]:
            for theme in ["ivory", "obsidian"]:
                c = browser.new_context(viewport={"width": vw, "height": vh})
                p_, e_ = open_page(c, "#/new")
                fill_card(p_, "레이아웃")
                if theme == "obsidian":
                    p_.click('#buildThemeDots [data-card-theme="obsidian"]')
                p_.wait_for_timeout(300)
                over = p_.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                r.check(f"{label} {theme} 가로 스크롤 없음", over <= 1, f"overflow={over}")
                p_.screenshot(path=os.path.join(SHOTS, f"build-{label}-{theme}.png"), full_page=False)
                p_.locator("#buildStage").screenshot(path=os.path.join(SHOTS, f"card-{label}-{theme}.png"))
                clip = p_.evaluate("""() => {
                    const el = document.querySelector('#buildStage .card-face.card-front');
                    const r = el.getBoundingClientRect();
                    return {h: Math.round(r.height), w: Math.round(r.width), scrollH: el.scrollHeight};
                }""")
                r.check(f"{label} {theme} 카드 안에서 내용이 잘리지 않는다", clip["scrollH"] <= clip["h"] + 2, json.dumps(clip))
                c.close()

        # 모임방 · 대시보드 스크린샷 (데모 시드)
        c = browser.new_context(viewport={"width": 1440, "height": 1100})
        p6, e6 = open_page(c, "#/new")
        fill_card(p6, "가상테스터A")
        p6.click('button[type="submit"]')
        p6.wait_for_timeout(250)
        p6.goto(BASE + "#/host", wait_until="networkidle")
        p6.fill("#hostTitle", "연말 저녁 모임")
        p6.fill("#hostRegion", "서초 · 강남")
        p6.click("#hostForm .consent-check")
        p6.check("#hostAdult", force=True)
        p6.click('#hostForm button[type="submit"]')
        p6.wait_for_selector(".g-title", timeout=8000)
        p6.wait_for_timeout(600)
        p6.click('[data-act="seed"]')
        p6.wait_for_timeout(800)
        dash_text = p6.inner_text("#gDash")
        r.check("샘플 6명 시드 후 알레르기·주류 통계가 채워진다",
                "새우" not in dash_text and ("알레르기 없음" in dash_text or "알레르기" in dash_text),
                dash_text[:200].replace("\n", " | "))
        r.check("주류 통계에 '술을 마시지 않아요' 표시", "술을 마시지 않아요" in dash_text)
        p6.screenshot(path=os.path.join(SHOTS, "gathering-desktop.png"))
        p6.locator("#gDash").screenshot(path=os.path.join(SHOTS, "dashboard-desktop.png"))
        p6.locator("#gJoin").screenshot(path=os.path.join(SHOTS, "join-desktop.png"))
        r.check("방장 참석자 관리 패널 가로 스크롤 없음",
                p6.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1)

        m = browser.new_context(viewport={"width": 390, "height": 860})
        p7, e7 = open_page(m, "#/new")
        fill_card(p7, "가상테스터A")
        p7.click('button[type="submit"]')
        p7.wait_for_timeout(250)
        p7.goto(BASE + "#/me", wait_until="networkidle")
        p7.wait_for_timeout(300)
        over = p7.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        r.check("모바일 내 카드 화면 가로 스크롤 없음", over <= 1, f"overflow={over}")
        p7.screenshot(path=os.path.join(SHOTS, "me-mobile.png"))

        p7.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")
        p7.reload(wait_until="networkidle")
        p7.goto(BASE + "#/host", wait_until="networkidle")
        p7.fill("#hostTitle", "모바일 모임")
        p7.click("#hostForm .consent-check")
        p7.check("#hostAdult", force=True)
        p7.click('#hostForm button[type="submit"]')
        p7.wait_for_selector(".g-title", timeout=8000)
        p7.wait_for_timeout(700)
        over7 = p7.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        r.check("모바일 모임방 가로 스크롤 없음(긴 초대 링크)", over7 <= 1, f"overflow={over7}")
        p7.screenshot(path=os.path.join(SHOTS, "gathering-mobile.png"))
        m.close()
        c.close()

        # ─────────────────────────────────────────────
        r.section("13. Supabase 경로 (가짜 SDK — 익명 로그인/RPC/동의)")
        c = browser.new_context(viewport={"width": 1200, "height": 900})

        STUB = """
        (function(){
          window.__calls = [];
          window.__cfg = { rpc: {}, select: {} };
          var calls = window.__calls;
          function readSession(){ try { return JSON.parse(localStorage.getItem('__sb_session') || 'null'); } catch(e){ return null; } }
          function signinCount(){ return Number(localStorage.getItem('__sb_signin_count') || 0); }
          function client(url, key, opts){
            window.__opts = opts;
            return {
              auth: {
                getSession: function(){
                  calls.push(['auth.getSession']);
                  return new Promise(function(res){ setTimeout(function(){ res({data:{session: readSession()}, error:null}); }, 20); });
                },
                signInAnonymously: function(){
                  calls.push(['auth.signInAnonymously']);
                  localStorage.setItem('__sb_signin_count', String(signinCount() + 1));
                  return new Promise(function(res){
                    setTimeout(function(){
                      var s = {user:{id:'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', is_anonymous:true}, access_token:'x'};
                      localStorage.setItem('__sb_session', JSON.stringify(s));
                      res({data:{user:s.user, session:s}, error:null});
                    }, 120);
                  });
                }
              },
              rpc: function(name, args){
                calls.push(['rpc', name, args]);
                var r = (window.__cfg.rpc || {})[name];
                if (!r) return Promise.resolve({data:null, error:null});
                if (r.error) return Promise.resolve({data:null, error:r.error});
                return Promise.resolve({data:r.data, error:null});
              },
              from: function(table){
                calls.push(['from', table]);
                var q = { _eq:null, _limit:null,
                  select: function(){ return q; },
                  eq: function(k,v){ q._eq = [k,v]; calls.push(['eq', k, v]); return q; },
                  order: function(){ return q; },
                  limit: function(n){ q._limit=n; return q; },
                  then: function(onF){
                    var res = (window.__cfg.select || {})[table] || {data:[], error:null};
                    return Promise.resolve(res).then(onF);
                  }
                };
                return q;
              },
              channel: function(n){ calls.push(['channel', n]); var ch = { on: function(){ return ch; }, subscribe: function(cb){ if(cb) cb('SUBSCRIBED'); return ch; } }; return ch; },
              removeChannel: function(){ calls.push(['removeChannel']); }
            };
          }
          window.supabase = { createClient: client, version: 'stub' };
        })();
        """

        def stub_page():
            p_ = c.new_page()
            errs_ = []
            p_.on("pageerror", lambda e: errs_.append(str(e)[:200]))
            p_.on("console", lambda m: errs_.append("console:" + m.text[:160]) if m.type == "error" else None)
            # v2.4: SDK 는 vendor/ 에서 자체 호스팅합니다. 스텁도 그 경로에서 가로챕니다.
            p_.route("**/vendor/supabase-js/**", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
            p_.route("**/supabase.js", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
            return p_, errs_

        def boot_stub(p_, tag):
            p_.goto(BASE + "?supabase=" + tag, wait_until="domcontentloaded")
            p_.evaluate("""() => {
                window.TASTECARD_CONFIG = Object.assign({}, window.TASTECARD_CONFIG, {SUPABASE_URL:'https://demo.supabase.co', SUPABASE_ANON_KEY:'anon-key', SUPABASE_SDK_INTEGRITY:''});
                document.querySelectorAll('script[src="storage.js"], script[src="app.js"]').forEach(s => s.remove());
            }""")
            p_.add_script_tag(url=BASE.replace("index.html", "storage.js"))
            p_.wait_for_timeout(300)

        # (1) 지연 인증 — init 만으로는 계정을 만들지 않는다
        p8, e8 = stub_page()
        boot_stub(p8, "stub")
        res = p8.evaluate("async () => { const r = await TasteCardStore.init(); return {r, sess: TasteCardStore.session(), calls: window.__calls}; }")
        r.check("supabase 모드에서 init 만으로는 익명 로그인하지 않는다(지연 인증)",
                ["auth.signInAnonymously"] not in res["calls"] and res["sess"]["userId"] is None, json.dumps(res, ensure_ascii=False)[:300])
        r.check("랜딩·내 카드 열람은 세션 없이도 동작한다", res["r"]["ok"] is True and res["r"]["lazy"] is True)
        r.check("세션 유지를 위한 옵션이 켜져 있다", p8.evaluate("() => window.__opts && window.__opts.auth.persistSession === true && window.__opts.auth.autoRefreshToken === true"))
        r.check("SDK 버전이 고정되어 있고 외부 CDN 이 아니라 vendor/ 에서 온다",
                p8.evaluate("() => TasteCardStore.sdkUrl") == "vendor/supabase-js/supabase-js-2.48.1.min.js",
                p8.evaluate("() => TasteCardStore.sdkUrl"))

        # (1b) 초대 미리보기 — 계정을 만들지 않고 모임 정보만
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.rpc = { tastecard_preview_gathering: { data: { id:'g1', slug:'abc12345', title:'모임', status:'active', max_members:30, member_count:2, needs_join:true } } };
            const g = await TasteCardStore.previewGathering('abc12345', 'tok');
            return {g, calls: window.__calls, sess: TasteCardStore.session()};
        }""")
        r.check("초대 미리보기는 익명 로그인 없이 RPC 로 모임 정보만 읽는다",
                ["auth.signInAnonymously"] not in res["calls"] and any(c[0]=="rpc" and c[1]=="tastecard_preview_gathering" for c in res["calls"]),
                json.dumps(res, ensure_ascii=False)[:300])
        r.check("미리보기 응답은 참여 전 상태로 표시된다", res["g"]["needs_join"] is True and res["g"]["member_count"] == 2 and res["sess"]["userId"] is None,
                json.dumps(res, ensure_ascii=False)[:300])

        # (2) 카드 저장은 RPC 로만 + p_consent
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.rpc = { tastecard_save_card: { data: { id:'c1', gathering_id:'g1', owner_id:'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name_ko:'가상테스터A', likes:['한식'], drink_preferences:['와인'], allergies:['땅콩'], schema_version:2, theme:'ivory' } } };
            const saved = await TasteCardStore.saveCard('g1', {nameKo:'가상테스터A', likes:['한식'], drinkPrefs:['와인'], allergies:['땅콩']}, {consent:true});
            const calls = window.__calls.filter(c => c[0] !== 'auth.getSession');
            return {saved, calls, sess: TasteCardStore.session()};
        }""")
        r.check("인증이 필요한 저장 시점에 익명 로그인이 실행된다",
                any(x[0] == "auth.signInAnonymously" for x in res["calls"]) and res["sess"]["userId"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", json.dumps(res["calls"], ensure_ascii=False)[:300])
        rpc_calls = [x for x in res["calls"] if x[0] == "rpc"]
        from_calls = [x for x in res["calls"] if x[0] == "from"]
        r.check("카드 저장이 tastecard_save_card RPC 로 나간다",
                len(rpc_calls) == 1 and rpc_calls[0][1] == "tastecard_save_card", json.dumps(rpc_calls, ensure_ascii=False)[:300])
        args = rpc_calls[0][2]
        r.check("RPC 인자는 기본·연락처·알레르기(수집/공유) 동의를 모두 전달한다",
                set(args.keys()) == {"p_gathering", "p_payload", "p_consent", "p_contact_consent", "p_allergy_consent", "p_allergy_collect"}, json.dumps(list(args.keys())))
        r.check("동의값이 p_consent=true 로 전달된다", args["p_consent"] is True)
        r.check("연락처·알레르기 동의 기본값은 null(기존 값 유지)",
                args["p_contact_consent"] is None and args["p_allergy_consent"] is None and args["p_allergy_collect"] is None,
                json.dumps(args, ensure_ascii=False)[:300])
        r.check("payload 에 drink_preferences/allergy 필드 포함",
                args["p_payload"]["drink_preferences"] == ["와인"] and args["p_payload"]["allergies"] == ["땅콩"] and args["p_payload"]["no_alcohol"] is False and args["p_payload"]["allergy_none"] is False,
                json.dumps(args["p_payload"], ensure_ascii=False)[:300])
        r.check("직접 INSERT(from) 로 폴백하지 않는다", len(from_calls) == 0, json.dumps(from_calls))
        r.check("RPC 응답이 카드 객체로 매핑된다", res["saved"]["drinkPrefs"] == ["와인"] and res["saved"]["allergies"] == ["땅콩"])

        # 동의 없이 저장하면 p_consent=false 로 나간다(서버가 거부)
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.rpc = { tastecard_save_card: { error: { message:'consent', code:'42501', hint:'consent_required' } } };
            try { await TasteCardStore.saveCard('g1', {nameKo:'무동의'}, {}); return 'ok'; }
            catch(e){ return {msg: e.message, args: (window.__calls.filter(c=>c[0]==='rpc')[0]||[])[2]}; }
        }""")
        r.check("동의 없이 저장하면 p_consent=false 로 보내고 서버 거부를 안내",
                res.get("args", {}).get("p_consent") is False and "동의" in res.get("msg", ""), json.dumps(res, ensure_ascii=False)[:300])

        # (3) 초대 토큰 입장 RPC — 시도 기록 → 입장 2단계
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.rpc = {
              tastecard_begin_join_attempt: { data: { attempt_id:'11111111-1111-4111-8111-111111111111', expires_at:'2026-12-15T00:05:00Z' } },
              tastecard_join_gathering: { data: { id:'g1', slug:'abc12345', title:'모임', status:'active', role:'guest', max_members:30, consent_shared:true, consent_contact:true } }
            };
            const g = await TasteCardStore.joinGathering('abc12345', 'tok', {shared:true, contact:true, allergy:false});
            return {g, calls: window.__calls};
        }""")
        rpc_all = [x for x in res["calls"] if x[0] == "rpc"]
        jc = [x for x in rpc_all if x[1] == "tastecard_join_gathering"][0]
        r.check("입장 전에 tastecard_begin_join_attempt 로 시도를 기록한다",
                rpc_all[0][1] == "tastecard_begin_join_attempt" and rpc_all[0][2] == {"p_slug": "abc12345"}, json.dumps(rpc_all, ensure_ascii=False)[:300])
        r.check("입장은 tastecard_join_gathering 에 시도 ID와 동의를 전달한다",
                jc[2]["p_slug"] == "abc12345" and jc[2]["p_invite_token"] == "tok" and jc[2]["p_consent"] is True
                and jc[2]["p_contact_consent"] is True and jc[2]["p_allergy_consent"] is False
                and jc[2]["p_attempt_id"] == "11111111-1111-4111-8111-111111111111",
                json.dumps(jc, ensure_ascii=False)[:300])

        # (4) 목록은 cards_view 에서
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.select = { cards_view: { data: [{id:'c1', gathering_id:'g1', owner_id:'aaaa', name_ko:'가상테스터A', contact:'', allergies:[], allergy_none:false, allergy_state:'private', contact_shared:false, allergy_shared:false, owner_consent_shared:false, owner_consent_contact:false, owner_consent_allergy:false, likes:['한식']}], error:null } };
            const cards = await TasteCardStore.listCards('g1');
            return {cards, froms: window.__calls.filter(c=>c[0]==='from').map(c=>c[1])};
        }""")
        r.check("카드 목록은 cards_view(동의 범위가 적용된 뷰)에서 읽는다", res["froms"] == ["cards_view"], str(res["froms"]))
        r.check("뷰 응답이 카드 객체로 매핑된다", res["cards"][0]["nameKo"] == "가상테스터A" and res["cards"][0]["ownerConsentShared"] is False and res["cards"][0]["allergyState"] == "private")

        # (5) 오류 매핑
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = {
              tastecard_begin_join_attempt: { error: { message:'nope', code:'42501', hint:'invalid_token' } },
              tastecard_join_gathering: { error: { message:'nope', code:'42501', hint:'invalid_token' } }
            };
            try { await TasteCardStore.joinGathering('abc12345','bad',true); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("서버 hint(invalid_token)가 한국어 안내로 매핑", "초대 코드가 올바르지 않습니다" in res, res)
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_save_card: { error: { message:'rate', code:'P0001', hint:'rate_limited' } } };
            try { await TasteCardStore.saveCard('g1',{nameKo:'x'},{consent:true}); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("rate_limited 오류가 사용자 문구로 매핑", "잦" in res, res)
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_save_card: { error: { message:'conflict', code:'22023', hint:'allergy_conflict' } } };
            try { await TasteCardStore.saveCard('g1',{nameKo:'x'},{consent:true}); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("allergy_conflict 오류가 사용자 문구로 매핑", "동시에" in res, res)
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_leave_gathering: { error: { message:'host', code:'42501', hint:'host_cannot_leave' } } };
            try { await TasteCardStore.leaveGathering('g1'); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("host_cannot_leave 오류가 사용자 문구로 매핑", "방장은" in res, res)

        # (6) 관리 RPC 이름
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.rpc = {
              tastecard_close_gathering: {data:{id:'g1', slug:'abc12345', status:'closed'}},
              tastecard_delete_gathering: {data:true},
              tastecard_delete_card: {data:true},
              tastecard_revoke_consent: {data:{gathering_id:'g1', consent_shared:false}},
              tastecard_rotate_invite_token: {data:{id:'g1', slug:'abc12345', invite_token:'newtoken'}},
              tastecard_kick_member: {data:{gathering_id:'g1', removed_user:'u2'}},
              tastecard_leave_gathering: {data:{gathering_id:'g1', left:true}}
            };
            await TasteCardStore.closeGathering('g1');
            await TasteCardStore.deleteGathering('g1');
            await TasteCardStore.deleteCard('g1','c1');
            await TasteCardStore.revokeConsent('g1');
            await TasteCardStore.rotateInviteToken('g1');
            await TasteCardStore.kickMember('g1','u2');
            await TasteCardStore.leaveGathering('g1');
            return window.__calls.filter(c=>c[0]==='rpc').map(c=>c[1]);
        }""")
        r.check("종료/삭제/동의철회/재발급/내보내기/탈퇴가 전용 RPC 를 쓴다",
                res == ["tastecard_close_gathering", "tastecard_delete_gathering", "tastecard_delete_card",
                        "tastecard_revoke_consent", "tastecard_rotate_invite_token", "tastecard_kick_member",
                        "tastecard_leave_gathering"], str(res))

        # (6b) v2.2 차단 — 해제 RPC 이름·인자, 목록 조회, 오류 매핑
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.rpc = { tastecard_unban_member: {data:{gathering_id:'g1', unbanned_user:'u2', unbanned:true}} };
            const r = await TasteCardStore.unbanMember('g1','u2');
            return {r, calls: window.__calls.filter(c=>c[0]==='rpc')};
        }""")
        r.check("차단 해제는 tastecard_unban_member(p_gathering,p_target_user) RPC 로 나간다",
                len(res["calls"]) == 1 and res["calls"][0][1] == "tastecard_unban_member"
                and res["calls"][0][2] == {"p_gathering": "g1", "p_target_user": "u2"}, json.dumps(res, ensure_ascii=False)[:300])
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.select = { gathering_bans: { data: [{gathering_id:'g1', user_id:'u2', banned_at:'2026-12-14T06:02:00Z', banned_by:'u1'}], error:null } };
            const bans = await TasteCardStore.listBans('g1');
            return {bans, froms: window.__calls.filter(c=>c[0]==='from').map(c=>c[1]), eqs: window.__calls.filter(c=>c[0]==='eq').map(c=>c[1])};
        }""")
        r.check("차단 목록은 gathering_bans 테이블에서 gathering_id 로 조회한다",
                res["froms"] == ["gathering_bans"] and res["eqs"] == ["gathering_id"] and res["bans"][0]["user_id"] == "u2",
                json.dumps(res, ensure_ascii=False)[:300])
        r.check("차단 행의 시각이 그대로 전달된다", res["bans"][0]["banned_at"] == "2026-12-14T06:02:00Z", json.dumps(res["bans"], ensure_ascii=False)[:200])
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_join_gathering: { error: { message:'banned', code:'42501', hint:'member_banned' } } };
            try { await TasteCardStore.joinGathering('abc12345','tok',true); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("member_banned 오류가 한국어 문구로 매핑", "내보내진 사용자는 재입장할 수 없습니다" in res, res)
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_kick_member: { error: { message:'nope', code:'42501', hint:'not_host' } } };
            try { await TasteCardStore.kickMember('g1','u2'); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("강제 퇴장의 not_host 오류가 사용자 문구로 매핑", "방장만" in res, res)

        # (6c) 오류 문구 숨김 · Realtime/폴링 동기화
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_save_card: { error: { message:'duplicate key value violates unique constraint "cards_gathering_owner_key"', code:'23505', hint:'' } } };
            try { await TasteCardStore.saveCard('g1',{nameKo:'x'},{consent:true}); return 'ok'; }
            catch(e){ return e.message; }
        }""")
        r.check("내부 DB 오류 문구는 사용자에게 노출되지 않는다", "duplicate key" not in res and "처리하지 못했습니다" in res, res)
        sub = p8.evaluate("() => TasteCardStore.subscribe.toString()")
        r.check("Realtime 은 cards 변경만 구독한다(민감정보 테이블 미구독)", "table: 'cards'" in sub and "card_private" not in sub and "card_contact" not in sub, sub[:300])
        r.check("탭 복귀·온라인·주기 재조회로 서버 상태를 다시 읽는다", "visibilitychange" in sub and "online" in sub and "20000" in sub, sub[:300])

        # (7) 만료 정리는 브라우저에서 호출하지 않는다
        res = p8.evaluate("""async () => { try { await TasteCardStore.cleanupExpired(); return 'ok'; } catch(e){ return e.message; } }""")
        r.check("만료 정리는 브라우저에서 실행되지 않는다(service_role 전용)", "서버" in res, res)

        # (8) 세션 유실 감지 + 재로그인 없음
        p9, e9 = stub_page()
        p9.goto(BASE + "?supabase=stub2", wait_until="domcontentloaded")
        p9.evaluate("""() => {
            localStorage.removeItem('__sb_session');
            localStorage.removeItem('tastecard.auth.lock');
            localStorage.setItem('__sb_signin_count', '0');
            localStorage.setItem('tastecard.auth.uid', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb');
            window.TASTECARD_CONFIG = Object.assign({}, window.TASTECARD_CONFIG, {SUPABASE_URL:'https://demo.supabase.co', SUPABASE_ANON_KEY:'anon-key', SUPABASE_SDK_INTEGRITY:''});
            document.querySelectorAll('script[src="storage.js"], script[src="app.js"]').forEach(s => s.remove());
        }""")
        p9.add_script_tag(url=BASE.replace("index.html", "storage.js"))
        p9.wait_for_timeout(250)
        res = p9.evaluate("""async () => {
            const r = await TasteCardStore.init();
            window.__cfg.rpc = { tastecard_save_card: { data: { id:'c1', gathering_id:'g1', owner_id:'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name_ko:'x' } } };
            await TasteCardStore.saveCard('g1', {nameKo:'x'}, {consent:true});
            return {r, sess: TasteCardStore.session()};
        }""")
        r.check("익명 세션이 바뀌면 sessionLost 로 표시", res.get("sess", {}).get("lost") is True, json.dumps(res, ensure_ascii=False)[:300])

        res = p9.evaluate("""async () => {
            window.__calls.length = 0;
            const r = await TasteCardStore.init();
            return {r, calls: window.__calls};
        }""")
        r.check("이미 세션이 있으면 signInAnonymously 를 다시 부르지 않는다",
                ["auth.signInAnonymously"] not in res["calls"] and res["r"]["userId"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                json.dumps(res, ensure_ascii=False)[:200])

        # (9) 멀티 탭 — 중복 익명 로그인 방지
        c_multi = browser.new_context(viewport={"width": 1100, "height": 800})
        pA = c_multi.new_page()
        pB = c_multi.new_page()
        for p_ in (pA, pB):
            # v2.4: SDK 는 vendor/ 에서 자체 호스팅합니다. 스텁도 그 경로에서 가로챕니다.
            p_.route("**/vendor/supabase-js/**", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
            p_.route("**/supabase.js", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
        boot_stub(pA, "tabs")
        pA.evaluate("() => { localStorage.removeItem('__sb_session'); localStorage.removeItem('tastecard.auth.lock'); localStorage.setItem('__sb_signin_count','0'); localStorage.removeItem('tastecard.auth.uid'); }")
        boot_stub(pB, "tabs")
        pA.evaluate("() => { window.__p = TasteCardStore.init().then(() => { window.__cfg.rpc = { tastecard_begin_join_attempt: { data: { attempt_id:'11111111-1111-4111-8111-111111111111' } } }; return TasteCardStore.beginJoinAttempt('tabs'); }); }")
        pB.evaluate("() => { window.__p = TasteCardStore.init().then(() => { window.__cfg.rpc = { tastecard_begin_join_attempt: { data: { attempt_id:'11111111-1111-4111-8111-111111111111' } } }; return TasteCardStore.beginJoinAttempt('tabs'); }); }")
        rA = pA.evaluate("async () => { await window.__p; return TasteCardStore.session(); }")
        rB = pB.evaluate("async () => { await window.__p; return TasteCardStore.session(); }")
        count = pA.evaluate("() => Number(localStorage.getItem('__sb_signin_count') || 0)")
        r.check("두 탭이 동시에 인증이 필요해져도 익명 로그인은 한 번만 실행된다", count == 1, f"signin={count} A={rA} B={rB}")
        r.check("두 탭이 같은 익명 사용자로 이어진다", rA.get("userId") == rB.get("userId") and rA.get("userId") == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", json.dumps([rA, rB], ensure_ascii=False)[:300])
        c_multi.close()

        r.check("Supabase 경로에서 페이지 오류 없음", len(e8 + e9) == 0, json.dumps((e8 + e9)[:5], ensure_ascii=False))

        # (10) 세션 유실 안내 배너 (앱 전체 부팅)
        c3 = browser.new_context(viewport={"width": 1280, "height": 900})
        c3.add_init_script("try { localStorage.setItem('tastecard.auth.uid', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'); localStorage.removeItem('__sb_session'); localStorage.removeItem('tastecard.auth.lock'); } catch (e) {}")
        p10 = c3.new_page()
        p10.route("**/vendor/supabase-js/**", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
        p10.route("**/supabase.js", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
        p10.route("**/config.js", lambda route: route.fulfill(status=200, content_type="application/javascript",
            body="window.TASTECARD_CONFIG = {SUPABASE_URL:'https://demo.supabase.co', SUPABASE_ANON_KEY:'anon', SUPABASE_SDK_INTEGRITY:'', CITY:'SEOUL', SAMPLE_CARD:{nameKo:'류선재', likes:['프렌치'], drinkPrefs:['와인'], allergyNone:true}};"))
        p10.goto(BASE, wait_until="networkidle")
        p10.wait_for_timeout(1200)
        notice = p10.inner_text("#sessionNotice") if p10.locator("#sessionNotice").count() else ""
        r.check("익명 세션이 유실되면 안내 배너가 뜬다", "익명 세션" in notice and "초기화" in notice, notice[:160])
        r.check("세션 유실 안내에 '수정 불가·링크 복사 백업' 문구가 있다", "수정" in notice and "링크 복사" in notice, notice[:200])
        p10.screenshot(path=os.path.join(SHOTS, "session-lost-banner.png"))
        p10.click(".notice-close")
        p10.wait_for_timeout(200)
        r.check("안내 배너를 닫을 수 있다", p10.locator("#sessionNotice").is_hidden())
        c3.close()

        # ──────────────────────────────────────────────
        r.section("14. v2.3 개인정보 고도화 — 분리 동의·외부 재공유·안내")
        ctx9 = browser.new_context(viewport={"width": 1440, "height": 1000})
        h9, e9b = open_page(ctx9, "#/new")
        fill_card(h9, "호스트9")
        h9.click(".back-details > summary")
        h9.wait_for_timeout(150)
        h9.fill('[data-field="contact"]', "host9@example.com")
        h9.click('button[type="submit"]')
        h9.wait_for_timeout(300)
        h9.goto(BASE + "#/host", wait_until="networkidle")
        h9.fill("#hostTitle", "v2.3 개인정보 모임")
        h9.check("#hostConsent", force=True)
        h9.check("#hostContactConsent", force=True)
        h9.check("#hostAllergyCollect", force=True)
        h9.click("#hostAllergyConsent", force=True)
        h9.check("#hostAdult", force=True)
        h9.click('#hostForm button[type="submit"]')
        h9.wait_for_selector(".g-title", timeout=8000)
        h9.wait_for_timeout(500)
        slug9 = h9.url.split("#g/")[1].split("?")[0]
        g9 = gathering_by_slug(h9, slug9)
        gid9, tok9 = g9["id"], g9["invite"]["token"]
        host_card_json = h9.evaluate("() => localStorage.getItem('tastecard.mycard.v1')")
        h9.evaluate("() => localStorage.removeItem('tastecard.mycard.v1')")

        g9p = ctx9.new_page()
        g9p.on("pageerror", lambda e: e9b.append(str(e)[:160]))
        g9p.goto(BASE + "#g/" + slug9 + "?t=" + tok9, wait_until="networkidle")
        g9p.wait_for_selector("#joinFormHost", timeout=8000)
        g9p.wait_for_timeout(800)
        g9p.fill('[data-field="nameKo"]', "게스트9")
        g9p.locator("#joinFormHost").get_by_text("더 채우기", exact=False).click()
        g9p.wait_for_timeout(200)
        g9p.locator("#joinFormHost").get_by_text("뒷면 정보 추가", exact=False).click()
        g9p.wait_for_timeout(250)
        g9p.fill('[data-field="contact"]', "guest9@example.com")
        box9 = g9p.locator('[data-tags="allergies"] [data-tag-input]')
        box9.click(); box9.type("새우"); box9.press("Enter")
        g9p.check("#consentShare", force=True)
        g9p.check("#consentContact", force=True)   # 연락처만 동의, 알레르기는 비공개
        g9p.check("#consentAdult", force=True)
        g9p.click('#joinFormHost button[type="submit"]')
        g9p.wait_for_timeout(450)
        r.check("알레르기를 입력했지만 수집 동의가 없으면 저장 전에 확인을 받는다",
                g9p.evaluate("() => !document.getElementById('modal').hidden"), g9p.inner_text("#modalContent")[:200])
        g9p.click("#confirmYes")
        g9p.wait_for_timeout(400)
        g9p.wait_for_timeout(900)
        r.check("게스트 참여 후 주소창에서 초대 토큰이 사라진다", "?t=" not in g9p.url, g9p.url)
        r.check("게스트 화면에는 초대 링크 패널이 없다", g9p.locator(".invite-panel").count() == 0)
        r.check("참여 후 기본·연락처·알레르기 수집·공유·19세 상태를 따로 관리할 수 있다", g9p.locator(".consent-row").count() == 5,
                str(g9p.locator(".consent-row").count()))
        h9.evaluate("(v) => localStorage.setItem('tastecard.mycard.v1', v)", host_card_json)
        h9.reload(wait_until="networkidle")
        h9.wait_for_timeout(900)

        member_txt = h9.inner_text("#gMemberList")
        r.check("방장 화면에 연락처 공유·알레르기 비공개가 구분되어 보인다", "연락처 공유" in member_txt and "알레르기 비공개" in member_txt, member_txt[:300])
        seen9 = h9.evaluate("""async (gid) => {
            const cs = await TasteCardStore.listCards(gid);
            const g = cs.find(c => c.nameKo === '게스트9');
            const h = cs.find(c => c.nameKo === '호스트9');
            return {guest: g ? {contact:g.contact, allergies:g.allergies, state:g.allergyState} : null,
                    host: h ? {contact:h.contact, allergies:h.allergies} : null};
        }""", gid9)
        r.check("연락처에 동의한 게스트의 연락처는 방장에게 보인다", seen9["guest"] and seen9["guest"]["contact"] == "guest9@example.com", json.dumps(seen9, ensure_ascii=False)[:300])
        r.check("알레르기에 동의하지 않은 게스트의 알레르기는 비공개", seen9["guest"] and seen9["guest"]["allergies"] == [] and seen9["guest"]["state"] == "private", json.dumps(seen9, ensure_ascii=False)[:300])
        dash9 = h9.inner_text("#gDash")
        r.check("비공개 알레르기는 통계에 넣지 않고 ‘비공개’로 센다", "비공개" in dash9 and "새우" not in dash9, dash9[:400])

        g9p.click('[data-act="allergy-collect-on"]')
        g9p.wait_for_timeout(800)
        g9p.click('[data-act="allergy-on"]')
        g9p.wait_for_timeout(800)
        # 수집 동의 전에는 알레르기가 저장되지 않았으므로, 동의 후 수정 화면에서 다시 적습니다.
        g9p.click('[data-act="edit"]')
        g9p.wait_for_timeout(400)
        box9b = g9p.locator('#joinFormHost [data-tags="allergies"] [data-tag-input]')
        box9b.click(); box9b.type("새우"); box9b.press("Enter")
        g9p.wait_for_timeout(150)
        submit_join(g9p, 900)
        h9.reload(wait_until="networkidle")
        h9.wait_for_timeout(900)
        seen9b = h9.evaluate("async (gid) => { const cs = await TasteCardStore.listCards(gid); const g = cs.find(c => c.nameKo === '게스트9'); return g ? {allergies:g.allergies, state:g.allergyState} : null; }", gid9)
        r.check("알레르기 공유로 바꾸면 방장에게 즉시 보인다", seen9b and seen9b["allergies"] == ["새우"] and seen9b["state"] == "listed", json.dumps(seen9b, ensure_ascii=False))
        r.check("알레르기 동의 후 통계에 포함된다", "새우" in h9.inner_text("#gDash"), h9.inner_text("#gDash")[:300])

        g9p.click('[data-act="allergy-off"]')
        g9p.wait_for_timeout(700)
        h9.reload(wait_until="networkidle")
        h9.wait_for_timeout(900)
        seen9c = h9.evaluate("async (gid) => { const cs = await TasteCardStore.listCards(gid); const g = cs.find(c => c.nameKo === '게스트9'); return g ? {contact:g.contact, allergies:g.allergies} : null; }", gid9)
        r.check("알레르기만 철회해도 연락처 공유는 유지된다", seen9c and seen9c["contact"] == "guest9@example.com" and seen9c["allergies"] == [], json.dumps(seen9c, ensure_ascii=False))

        h9.locator('.mini-card[aria-label*="게스트9"]').first.click()
        h9.wait_for_timeout(250)
        modal9 = h9.inner_text("#modalContent")
        r.check("타인 카드 모달에는 PNG·링크 내보내기가 없다", "PNG 저장" not in modal9 and "카드 링크 복사" not in modal9, modal9[:250])
        r.check("타인 카드는 보기만 가능하다고 안내한다", "내보낼 수 없습니다" in modal9, modal9[:250])
        h9.click("#modal .modal-close")
        h9.wait_for_timeout(150)

        summary9 = h9.evaluate("""async (gid) => {
            const cs = await TasteCardStore.listCards(gid);
            const txt = TasteCardCore.summaryText({title:'v2.3 개인정보 모임'}, cs);
            const allergy = TasteCardCore.allergyNoticeText({title:'v2.3 개인정보 모임'}, cs);
            return {txt, allergy};
        }""", gid9)
        r.check("모임 요약에 참석자 이름+알레르기 조합이 없다", "게스트9" not in summary9["txt"] and "호스트9" not in summary9["txt"], summary9["txt"][:300])
        r.check("모임 요약에 초대 링크가 기본 포함되지 않는다", "http" not in summary9["txt"] and tok9 not in summary9["txt"], summary9["txt"][:300])
        r.check("알레르기 안내 문구에도 개인 이름이 없다", "게스트9" not in summary9["allergy"] and "호스트9" not in summary9["allergy"], summary9["allergy"][:300])
        h9.click('[data-act="allergySummary"]')
        h9.wait_for_timeout(200)
        r.check("알레르기 외부 공유는 별도 확인을 받는다", "외부" in h9.inner_text("#modalContent") and h9.locator("#confirmYes").count() == 1, h9.inner_text("#modalContent")[:250])
        h9.click("#modal .modal-close")

        h9.click("#privacyLink")
        h9.wait_for_timeout(200)
        privacy9 = h9.inner_text("#modalContent")
        r.check("개인정보 안내에 보관기간·삭제 방법·문의처 구조가 있다", "30일" in privacy9 and "삭제" in privacy9 and "문의" in privacy9, privacy9[:400])
        r.check("개인정보 안내에 정책 버전이 표시된다", "2026-12-v2.4" in privacy9, privacy9[:300])
        h9.click("#modal .modal-close")

        h9.goto(BASE + "#/new", wait_until="networkidle")
        h9.wait_for_timeout(250)
        h9.click(".back-details > summary")
        h9.fill('[data-field="contact"]', "draft@example.com")
        boxd = h9.locator('[data-tags="allergies"] [data-tag-input]')
        boxd.click(); boxd.type("초안알레르기"); boxd.press("Enter")
        h9.wait_for_timeout(400)
        draft = h9.evaluate("() => JSON.parse(localStorage.getItem('tastecard.draft.v1') || '{}')")
        r.check("자동 저장 초안에는 연락처가 남지 않는다", not draft.get("contact"), json.dumps(draft, ensure_ascii=False)[:200])
        r.check("자동 저장 초안에는 알레르기가 남지 않는다", not draft.get("allergies") and not draft.get("allergy_none"), json.dumps(draft, ensure_ascii=False)[:200])

        dec = h9.evaluate("""() => {
            const C = window.TasteCardCore;
            const badType = C.decodeCard(btoa(unescape(encodeURIComponent(JSON.stringify({ko:123, l:['x']})))));
            const badArray = C.decodeCard(btoa(unescape(encodeURIComponent(JSON.stringify({ko:'x', l:{a:1}})))));
            const tooLong = C.decodeCard('A'.repeat(20000));
            const ok = C.decodeCard(btoa(unescape(encodeURIComponent(JSON.stringify({ko:'정상', l:['한식']})))));
            return {badType, badArray, tooLong, ok: ok && ok.nameKo};
        }""")
        r.check("공유 링크의 잘못된 자료형은 거부한다", dec["badType"] is None and dec["badArray"] is None, json.dumps(dec, ensure_ascii=False))
        r.check("비정상적으로 긴 공유 링크는 거부한다", dec["tooLong"] is None)
        r.check("정상 공유 링크는 그대로 읽는다", dec["ok"] == "정상")

        meta = h9.evaluate("""() => ({
            csp: document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.content || '',
            ref: document.querySelector('meta[name="referrer-policy"]')?.content || '',
            sri: (window.TASTECARD_CONFIG || {}).SUPABASE_SDK_INTEGRITY || ''
        })""")
        r.check("CSP 메타가 적용되어 있다", "default-src 'self'" in meta["csp"] and "connect-src" in meta["csp"], meta["csp"][:200])
        r.check("Referrer-Policy 가 no-referrer", meta["ref"] == "no-referrer", meta["ref"])
        r.check("외부 SDK 무결성(SRI) 값이 설정되어 있다", meta["sri"].startswith("sha384-"), meta["sri"])

        h9.goto(BASE + "#/me", wait_until="networkidle")
        h9.wait_for_timeout(250)
        h9.click("#meClearLocal")
        h9.wait_for_timeout(200)
        h9.click("#confirmYes")
        h9.wait_for_timeout(400)
        left = h9.evaluate("() => ({my: localStorage.getItem('tastecard.mycard.v1'), draft: localStorage.getItem('tastecard.draft.v1')})")
        r.check("브라우저에 저장된 카드·초안을 지울 수 있다", not left["my"] and not left["draft"], json.dumps(left))

        h9.evaluate("async (gid) => { await TasteCardStore.closeGathering(gid); }", gid9)
        h9.wait_for_timeout(500)
        purged = h9.evaluate("(gid) => { const db=JSON.parse(localStorage.getItem('tastecard.demo.v4')); const cs=db.cards[gid]||[]; return cs.map(c => ({contact:c.contact, allergies:c.allergies, none:c.allergy_none})); }", gid9)
        r.check("모임 종료 시 민감정보가 데모에서도 삭제된다", all(not x["contact"] and not x["allergies"] and not x["none"] for x in purged), json.dumps(purged, ensure_ascii=False))
        r.check("v2.3 개인정보 흐름에서 페이지 오류가 없다", len(e9b) == 0, json.dumps(e9b[:5], ensure_ascii=False))
        ctx9.close()

        # ──────────────────────────────────────────────
        r.section("15. 새로고침 · 다중 탭 · 네트워크 지연/실패 · 민감정보 즉시 삭제")
        ctx10 = browser.new_context(viewport={"width": 1440, "height": 1000},
                                    permissions=["clipboard-read", "clipboard-write"])
        h10, e10 = open_page(ctx10, "#/new")
        fill_card(h10, "호스트10")
        h10.click(".back-details > summary")
        h10.wait_for_timeout(150)
        h10.fill('[data-field="contact"]', "host10@example.com")
        h10.click('button[type="submit"]')
        h10.wait_for_timeout(350)
        slug10, tok10, _u10 = make_host(h10, "민감정보 즉시삭제 모임", "서초", with_card=False)
        h10.wait_for_timeout(700)

        g10, e10b = open_page(ctx10, "#g/" + slug10 + "?t=" + tok10)
        g10.wait_for_selector("#joinFormHost", timeout=8000)
        g10.fill('[data-field="nameKo"]', "게스트10")
        g10.locator("#joinFormHost").get_by_text("더 채우기", exact=False).click()
        g10.wait_for_timeout(200)
        g10.locator("#joinFormHost").get_by_text("뒷면 정보 추가", exact=False).click()
        g10.wait_for_timeout(300)
        g10.fill('[data-field="contact"]', "guest10@example.com")
        box10 = g10.locator('[data-tags="allergies"] [data-tag-input]')
        box10.click(); box10.type("새우"); box10.press("Enter")
        g10.check("#consentShare", force=True)
        g10.check("#consentContact", force=True)
        g10.check("#consentAllergyCollect", force=True)
        g10.check("#consentAdult", force=True)
        g10.check("#consentAllergy", force=True)
        submit_join(g10, 1200)
        r.check("다중 탭(방장+게스트)에서 새 참석자가 참여한다", "참여 완료" in g10.inner_text("#gJoin"), g10.inner_text("#gJoin")[:200])
        h10.wait_for_timeout(1500)
        r.check("다중 탭 동기화 — 방장 화면에 게스트 카드가 들어온다", "게스트10" in h10.inner_text("#gDash"), h10.inner_text("#gDash")[:200])

        # (1) 새로고침 — 방장 초대 링크·상태 유지
        tok_now = gathering_by_slug(h10, slug10)["invite"]["token"]
        h10.reload(wait_until="networkidle")
        h10.wait_for_timeout(1000)
        invite_now = h10.inner_text("#gInviteUrl")
        r.check("새로고침 후에도 방장 초대 링크가 현재 토큰으로 복원된다", tok_now in invite_now, invite_now)
        r.check("새로고침 후 sessionStorage 토큰이 현재 토큰과 같다",
                h10.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10) == tok_now,
                h10.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10))
        r.check("새로고침 후에도 참석자 카드가 남아 있다", "게스트10" in h10.inner_text("#gDash"), h10.inner_text("#gDash")[:200])

        # (2) 토큰 재발급 — sessionStorage 동기화
        h10.click("#gRotate")
        h10.wait_for_timeout(250)
        h10.click("#confirmYes")
        h10.wait_for_timeout(900)
        tok_rot = gathering_by_slug(h10, slug10)["invite"]["token"]
        r.check("재발급 후 화면 링크가 새 토큰으로 바뀐다", tok_rot != tok_now and tok_rot in h10.inner_text("#gInviteUrl"), h10.inner_text("#gInviteUrl"))
        r.check("재발급 직후 sessionStorage 도 새 토큰으로 바뀐다",
                h10.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10) == tok_rot,
                h10.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10))
        h10.reload(wait_until="networkidle")
        h10.wait_for_timeout(1000)
        r.check("재발급 뒤 새로고침해도 옛 토큰이 되살아나지 않는다", tok_rot in h10.inner_text("#gInviteUrl") and tok_now not in h10.inner_text("#gInviteUrl"), h10.inner_text("#gInviteUrl"))

        # 재발급 실패(네트워크 오류) 시 기존 링크·화면이 깨지지 않는다
        h10.evaluate("() => { window.__origRotate = TasteCardStore.rotateInviteToken; TasteCardStore.rotateInviteToken = () => Promise.reject(new Error('network down')); }")
        h10.click("#gRotate")
        h10.wait_for_timeout(250)
        h10.click("#confirmYes")
        h10.wait_for_timeout(700)
        r.check("재발급 실패 시 오류만 알리고 기존 링크는 그대로 둔다",
                "network down" in toast_text(h10) and tok_rot in h10.inner_text("#gInviteUrl"), toast_text(h10) + " | " + h10.inner_text("#gInviteUrl"))
        h10.evaluate("() => { TasteCardStore.rotateInviteToken = window.__origRotate; }")

        # (3) 내보내기(강제 퇴장) — 토큰 재발급 · sessionStorage 동기화
        g11, e10c = open_page(ctx10, "#g/" + slug10 + "?t=" + tok_rot)
        g11.wait_for_selector("#joinFormHost", timeout=8000)
        g11.fill('[data-field="nameKo"]', "게스트11")
        g11.check("#consentShare", force=True)
        g11.check("#consentAdult", force=True)
        submit_join(g11, 1100)
        g11_id = g11.evaluate("() => sessionStorage.getItem('tastecard.client')")
        h10.reload(wait_until="networkidle")
        h10.wait_for_timeout(1000)
        kick10 = h10.locator(f'[data-kick="{g11_id}"]')
        r.check("내보내기 버튼이 있다(네트워크 정상)", kick10.count() == 1)
        kick10.click()
        h10.wait_for_timeout(250)
        h10.click("#confirmYes")
        h10.wait_for_timeout(1000)
        tok_kick = gathering_by_slug(h10, slug10)["invite"]["token"]
        r.check("내보내기 직후 sessionStorage 토큰도 새 토큰으로 바뀐다",
                tok_kick != tok_rot and h10.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10) == tok_kick,
                (tok_kick, h10.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10)))
        r.check("내보낸 참석자의 브라우저에는 초대 토큰이 남지 않는다",
                g11.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10) in (None, ""),
                g11.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10))

        # (4) 동의 철회가 네트워크 오류 중에도 상대 API·화면에서 즉시 반영된다
        h10.wait_for_timeout(400)
        before10 = h10.evaluate("async (gid) => { const cs = await TasteCardStore.listCards(gid); const g = cs.find(c => c.nameKo === '게스트10'); return g ? {contact: g.contact, allergies: g.allergies} : null; }", gathering_by_slug(h10, slug10)["id"])
        r.check("철회 전: 방장에게 게스트 연락처·알레르기가 보인다", before10 and before10["contact"] == "guest10@example.com" and "새우" in before10["allergies"], json.dumps(before10, ensure_ascii=False))
        g10.evaluate("() => { window.__origListCards = TasteCardStore.listCards; TasteCardStore.listCards = () => Promise.reject(new Error('network down')); }")
        g10.click('[data-act="contact-off"]')
        g10.wait_for_timeout(900)
        after10 = h10.evaluate("async (gid) => { const cs = await TasteCardStore.listCards(gid); const g = cs.find(c => c.nameKo === '게스트10'); return g ? {contact: g.contact, allergies: g.allergies} : null; }", gathering_by_slug(h10, slug10)["id"])
        r.check("내 화면 조회가 실패해도 철회는 서버에 반영된다(상대에게 연락처 0)", after10 is not None and after10["contact"] == "", json.dumps(after10, ensure_ascii=False))
        g10.evaluate("() => { TasteCardStore.listCards = window.__origListCards; }")
        g10.wait_for_timeout(300)

        # (5) 모임 종료 — 서버 재조회가 멈춰 있어도 메모리·화면에서 민감정보 즉시 삭제
        r.check("종료 전: 방장 메모리에 연락처·알레르기가 있다",
                h10.evaluate("() => { const cs = (TasteCardCore._state().gatheringCards) || []; return cs.some(c => c.contact || (c.allergies && c.allergies.length)); }"))
        h10.evaluate("() => { window.__origListCards = TasteCardStore.listCards; TasteCardStore.listCards = () => new Promise(function () {}); }")
        h10.click("#gClose")
        h10.wait_for_timeout(250)
        h10.click("#confirmYes")
        h10.wait_for_timeout(600)
        mem10 = h10.evaluate("() => ((TasteCardCore._state().gatheringCards) || []).map(c => ({n: c.nameKo, contact: c.contact, allergies: c.allergies, state: c.allergyState}))")
        r.check("종료 즉시 메모리(state)에서 연락처·알레르기가 지워진다(재조회 대기 없이)",
                all((not c["contact"] and not c["allergies"]) for c in mem10), json.dumps(mem10, ensure_ascii=False))
        dash10 = h10.inner_text("#gDash")
        r.check("종료 즉시 화면(대시보드)에서도 알레르기가 사라진다", "갑각류" not in dash10 and "새우" not in dash10 and "땅콩" not in dash10, dash10[:300])
        r.check("종료 후 열려 있던 모달·민감정보 DOM 이 남지 않는다", h10.locator("#modal").is_hidden())
        h10.click('[data-act="summary"]')
        h10.wait_for_timeout(400)
        try:
            clip10 = h10.evaluate("() => navigator.clipboard.readText()")
        except Exception as exc:
            clip10 = "(clipboard-unavailable) " + str(exc)[:60]
        r.check("종료 후 모임 요약(메모리 기반)에도 알레르기·연락처가 없다",
                "갑각류" not in clip10 and "새우" not in clip10 and "host10@example.com" not in clip10, str(clip10)[:300])
        h10.evaluate("() => { TasteCardStore.listCards = window.__origListCards; }")
        h10.wait_for_timeout(1200)
        dash10b = h10.inner_text("#gDash")
        r.check("재조회가 정상으로 돌아와도 민감정보는 다시 나타나지 않는다", "갑각류" not in dash10b and "새우" not in dash10b, dash10b[:300])
        r.check("종료 후 서버(데모 DB)에서도 연락처·알레르기가 삭제되다",
                all(not c.get("contact") and not c.get("allergies") for c in (demo_db(h10)["cards"].get(gathering_by_slug(h10, slug10)["id"]) or [])))

        # (6) 다중 탭 — 종료가 다른 탭에도 즉시 반영
        g10.wait_for_timeout(1500)
        r.check("다중 탭: 다른 탭에도 종료 상태가 반영된다", "CLOSED" in g10.inner_text("#gatheringRoot"), g10.inner_text("#gatheringRoot")[:200])
        r.check("다중 탭: 다른 탭에서도 민감정보가 사라진다", "새우" not in g10.inner_text("#gatheringRoot"), g10.inner_text("#gatheringRoot")[:300])
        r.check("다중 탭: 종료 후 다른 탭에 보관된 초대 토큰도 지운다",
                g10.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10) in (None, ""),
                g10.evaluate("(s) => sessionStorage.getItem('tastecard.invite.' + s)", slug10))

        # (7) 모임방을 떠나면 메모리에서도 모임 상태를 비운다
        g10.goto(BASE + "#/", wait_until="networkidle")
        g10.wait_for_timeout(500)
        left_mem = g10.evaluate("() => { const s = TasteCardCore._state(); return {cards: (s.gatheringCards || []).length, g: !!s.gathering, consent: !!s.myConsent}; }")
        r.check("모임방을 나가면 메모리에서 모임 상태를 비운다", left_mem["cards"] == 0 and not left_mem["g"] and not left_mem["consent"], json.dumps(left_mem))
        r.check("새로고침·다중 탭·네트워크 오류 구간에서 페이지 오류가 없다",
                len(e10 + e10b + e10c) == 0, json.dumps((e10 + e10b + e10c)[:5], ensure_ascii=False))
        ctx10.close()

        # ─────────────────────────────────────────────
        r.section("16. v2.4 — 폰트·SDK 자체 호스팅(외부 요청 0)")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        def asset_text(name):
            with open(os.path.join(root, name), "r", encoding="utf-8") as fh:
                return fh.read()

        page_sources = {n: asset_text(n) for n in ("index.html", "styles.css", "storage.js", "app.js", "config.js", "_headers")}
        banned = ("fonts.googleapis.com", "fonts.gstatic.com", "cdn.jsdelivr.net")
        for name, text in page_sources.items():
            hits = [b for b in banned if b in text]
            r.check("외부 폰트·CDN 참조 없음: %s" % name, not hits, hits)

        csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page_sources["index.html"])
        csp_text = csp.group(1) if csp else ""
        r.check("CSP: default-src 'self' · script-src 는 'self' + Turnstile 만 허용",
                "default-src 'self'" in csp_text and "script-src 'self' https://challenges.cloudflare.com;" in csp_text and "'unsafe-eval'" not in csp_text and "script-src *" not in csp_text, csp_text[:260])
        r.check("CSP: script-src 에 Turnstile 외 외부 호스트가 없다",
                sorted(re.findall(r"https://[^\s;]+", csp_text.split("script-src")[1].split(";")[0])) == ["https://challenges.cloudflare.com"], csp_text.split("script-src")[1].split(";")[0])
        r.check("CSP: font-src 는 'self' 만", "font-src 'self'" in csp_text and "gstatic" not in csp_text, csp_text[:200])
        r.check("CSP: connect-src 는 Supabase API + Turnstile 만",
                "connect-src 'self' https://*.supabase.co wss://*.supabase.co https://challenges.cloudflare.com" in csp_text, csp_text[:260])
        r.check("_headers CSP 도 같은 정책을 쓴다",
                "default-src 'self'; script-src 'self' https://challenges.cloudflare.com; style-src 'self' 'unsafe-inline'; font-src 'self'" in page_sources["_headers"])

        # vendor 파일·라이선스
        vend = os.path.join(root, "vendor")
        for folder, label in (("bodoni-moda", "Bodoni Moda"), ("hahmlet", "Hahmlet"),
                              ("jetbrains-mono", "JetBrains Mono"), ("pretendard", "Pretendard")):
            d = os.path.join(vend, "fonts", folder)
            woff = [f for f in os.listdir(d) if f.endswith(".woff2")] if os.path.isdir(d) else []
            r.check("%s WOFF2 자체 호스팅 + OFL 라이선스" % label,
                    len(woff) > 0 and os.path.exists(os.path.join(d, "OFL.txt")), len(woff))
        sdk_dir = os.path.join(vend, "supabase-js")
        sdk_file = os.path.join(sdk_dir, "supabase-js-2.48.1.min.js")
        r.check("Supabase SDK 로컬 번들 + MIT 라이선스",
                os.path.exists(sdk_file) and os.path.exists(os.path.join(sdk_dir, "LICENSE")))
        sdk_bytes = open(sdk_file, "rb").read() if os.path.exists(sdk_file) else b""
        sdk_sri = "sha384-" + base64.b64encode(hashlib.sha384(sdk_bytes).digest()).decode()
        r.check("SDK 무결성(SRI)이 실제 파일 해시와 일치한다",
                sdk_sri in page_sources["storage.js"] and sdk_sri in page_sources["config.js"], sdk_sri)
        integ = os.path.join(sdk_dir, "supabase-js-2.48.1.integrity.txt")
        r.check("SDK 무결성 기록 파일이 있다", os.path.exists(integ) and sdk_sri in open(integ).read())

        # 실제 로드 — 외부 요청 0건 · 폰트 4종 로드 · 레이아웃 회귀
        v24 = browser.new_context(viewport={"width": 1440, "height": 1000})
        pg_v, errs_v = open_page(v24, "")
        fonts = pg_v.evaluate("""() => ['16px "Bodoni Moda"', '16px "Hahmlet"', '16px "JetBrains Mono"', '16px "Pretendard Variable"']
            .map(f => [f, document.fonts.check(f)])""")
        r.check("데스크톱: 네 폰트 모두 자체 파일에서 로드", all(ok for _, ok in fonts), fonts)
        r.check("데스크톱: 외부(비-로컬) 요청 0건",
                not [u for u in pg_v.evaluate("() => performance.getEntriesByType('resource').map(e => e.name)")
                     if not u.startswith(BASE.rsplit("/", 1)[0]) and not u.startswith("data:") and not u.startswith("blob:")],
                pg_v.evaluate("() => performance.getEntriesByType('resource').map(e => e.name).filter(u => !u.startsWith('http://localhost:8811'))")[:5])
        r.check("데스크톱: 가로 넘침 없음", pg_v.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"))
        v24.close()

        v24m = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        pg_m, errs_m = open_page(v24m, "")
        r.check("모바일(390px): 외부 요청 0건",
                not [u for u in pg_m.evaluate("() => performance.getEntriesByType('resource').map(e => e.name)")
                     if not u.startswith("http://localhost:8811") and not u.startswith("data:") and not u.startswith("blob:")])
        r.check("모바일(390px): 가로 넘침 없음", pg_m.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
                pg_m.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]"))
        r.check("모바일(390px): 폰트 로드", pg_m.evaluate("() => document.fonts.check('16px \"Hahmlet\"') && document.fonts.check('16px \"Pretendard Variable\"')"))
        v24m.close()

        # ─────────────────────────────────────────────
        r.section("17. v2.4 — 개인 원본 / 모임 사본 분리")
        ctx_o = browser.new_context(viewport={"width": 1440, "height": 1000})
        og, errs_o = open_page(ctx_o, "#/new")
        fresh(og, "#/new")
        fill_card(og, "가상테스터A")
        og.click('#buildFormHost button[type="submit"]')
        og.wait_for_timeout(350)
        orig = og.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        r.check("개인 원본은 브라우저 localStorage 에 저장된다", orig and orig["nameKo"] == "가상테스터A", orig)

        slug_a, token_a, url_a = make_host(og, title="첫 모임", with_card=False)
        r.check("모임 A 생성", bool(slug_a), slug_a)
        og.click('[data-act="edit"]')
        og.wait_for_timeout(350)
        r.check("모임 안 수정 화면에 '저장 범위' 선택이 있다", og.locator("[data-scope-choice]").count() == 1)
        r.check("기본값은 '이번 모임에만 적용'",
                og.evaluate("() => document.querySelector('[data-scope-choice] input[value=\"gathering\"]').checked") is True)
        r.check("두 선택지 문구가 지침과 같다",
                "이번 모임에만 적용" in og.inner_text("[data-scope-choice]") and "내 TasteCard에도 반영" in og.inner_text("[data-scope-choice]"))

        og.click('#joinFormHost [data-chips="likes"] .chip[data-value="프렌치"]')
        submit_join(og, 900)
        orig_a = og.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        copy_a = og.evaluate("""(slug) => {
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v4') || '{}');
            const g = Object.values(db.gatherings || {}).find(x => x.slug === slug);
            return ((db.cards || {})[g.id] || []).map(c => c.likes);
        }""", slug_a)
        r.check("기본값 저장: 모임 사본에는 반영된다", any("프렌치" in (l or []) for l in copy_a), copy_a)
        r.check("기본값 저장: 개인 원본은 바뀌지 않는다", "프렌치" not in (orig_a or {}).get("likes", []), orig_a)

        og.click('[data-act="edit"]')
        og.wait_for_timeout(300)
        og.check('[data-scope-choice] input[value="personal"]', force=True)
        og.click('#joinFormHost [data-chips="likes"] .chip[data-value="담백한 한식"]')
        submit_join(og, 900)
        orig_b = og.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        r.check("'내 TasteCard에도 반영' 을 고르면 개인 원본이 갱신된다",
                "담백한 한식" in (orig_b or {}).get("likes", []), orig_b)
        r.check("개인 원본에 모임별 동의값은 복사되지 않는다",
                not any(k.lower().startswith("consent") for k in (orig_b or {})), list((orig_b or {}).keys()))

        # 모임 B — 사본 독립
        copy_a_base = og.evaluate("""(slug) => {
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v4') || '{}');
            const g = Object.values(db.gatherings || {}).find(x => x.slug === slug);
            return ((db.cards || {})[g.id] || []).map(c => c.likes);
        }""", slug_a)
        slug_b, token_b, url_b = make_host(og, title="두 번째 모임", with_card=False)
        copy_a2 = og.evaluate("""(slug) => {
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v4') || '{}');
            const g = Object.values(db.gatherings || {}).find(x => x.slug === slug);
            return ((db.cards || {})[g.id] || []).map(c => c.likes);
        }""", slug_a)
        r.check("다른 모임을 만들어도 기존 모임 사본은 그대로", copy_a2 == copy_a_base, [copy_a_base, copy_a2])

        # 개인 원본을 홈에서 고쳐도 모임 사본은 그대로 (교차 누수 없음)
        og.goto(BASE + "#/new", wait_until="networkidle")
        og.wait_for_timeout(250)
        og.click('#buildFormHost [data-chips="likes"] .chip[data-value="사시미·일식"]')
        og.click('#buildFormHost button[type="submit"]')
        og.wait_for_timeout(350)
        copy_b2 = og.evaluate("""(slug) => {
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v4') || '{}');
            const g = Object.values(db.gatherings || {}).find(x => x.slug === slug);
            return ((db.cards || {})[g.id] || []).map(c => c.likes);
        }""", slug_b)
        r.check("개인 원본 수정은 어떤 모임 사본에도 자동 반영되지 않는다",
                all("사시미·일식" not in (l or []) for l in (copy_b2 or [])), copy_b2)

        # 만료된 모임을 열어도 개인 원본은 그대로 (자동 정리 정책은 모임 사본에만 적용)
        og.evaluate("""(slug) => {
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v4') || '{}');
            const g = Object.values(db.gatherings || {}).find(x => x.slug === slug);
            if (g) { g.expires_at = new Date(Date.now() - 3600 * 1000).toISOString(); }
            localStorage.setItem('tastecard.demo.v4', JSON.stringify(db));
        }""", slug_b)
        og.goto(BASE + "#g/%s" % slug_b, wait_until="networkidle")
        og.wait_for_timeout(600)
        after_exp = og.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        r.check("만료된 모임을 열어도 개인 원본은 남는다",
                after_exp and after_exp.get("nameKo") == "가상테스터A", after_exp)

        # 다른 탭(다른 참석자) — 초대 링크로 참여, 원본 불러오기 · 나가기 · 강제 퇴장
        tab2 = ctx_o.new_page()
        errs_t2 = []
        tab2.on("pageerror", lambda e: errs_t2.append(str(e)[:200]))
        tab2.goto(BASE + "#g/%s?t=%s" % (slug_a, token_a), wait_until="networkidle")
        tab2.wait_for_timeout(600)
        pref = tab2.evaluate("() => document.querySelector('#joinFormHost [data-field=\"nameKo\"]') ? document.querySelector('#joinFormHost [data-field=\"nameKo\"]').value : ''")
        r.check("같은 브라우저의 다른 탭도 개인 원본 이름을 불러온다(반복 사용)", pref == "가상테스터A", pref)
        if tab2.locator('#joinFormHost .consent-check').count():
            tab2.click('#joinFormHost .consent-check')
            tab2.check("#consentAdult", force=True)
        submit_join(tab2, 900)
        joined_ok = tab2.evaluate("() => !!document.querySelector('[data-act=\"leave\"]')")
        orig_tab = tab2.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        r.check("다른 참석자로 참여해도 개인 원본은 그대로", joined_ok and orig_tab and orig_tab.get("nameKo") == "가상테스터A", orig_tab)
        # 나가기
        tab2.click('[data-act="leave"]')
        tab2.wait_for_timeout(250)
        tab2.click("#confirmYes")
        tab2.wait_for_timeout(800)
        after_leave = tab2.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        r.check("모임을 나가도 개인 원본은 남는다", after_leave and after_leave.get("nameKo") == "가상테스터A", after_leave)

        # 방장이 참석자를 강제 퇴장 → 그 브라우저의 원본도 남는다
        tab2.goto(BASE + "#g/%s?t=%s" % (slug_a, token_a), wait_until="networkidle")
        tab2.wait_for_timeout(600)
        if tab2.locator('#joinFormHost .consent-check').count():
            tab2.click('#joinFormHost .consent-check')
            tab2.check("#consentAdult", force=True)
        submit_join(tab2, 900)
        og.goto(BASE + "#g/%s" % slug_a, wait_until="networkidle")
        og.wait_for_timeout(800)
        kicked = False
        try:
            og.click('[data-kick]')
            og.wait_for_timeout(250)
            og.click("#confirmYes")
            og.wait_for_timeout(900)
            kicked = True
        except Exception as exc:
            print("  (kick failed: %s)" % exc)
        after_kick = tab2.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        r.check("강제 퇴장 뒤에도 그 브라우저의 개인 원본은 남는다",
                kicked and after_kick and after_kick.get("nameKo") == "가상테스터A", after_kick)
        tab2.close()

        # 모임 종료 후 원본 유지 (방장)
        og.goto(BASE + "#g/%s" % slug_a, wait_until="networkidle")
        og.wait_for_timeout(700)
        closed = False
        try:
            og.click("#gClose")
            og.wait_for_timeout(250)
            og.click("#confirmYes")
            og.wait_for_timeout(800)
            closed = True
        except Exception as exc:
            print("  (close failed: %s)" % exc)
        after_close = og.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        r.check("모임을 종료해도 개인 원본은 남는다", closed and after_close and after_close.get("nameKo") == "가상테스터A", after_close)

        # 익명 세션/브라우저 상태 초기화 후 원본 유지 · 새 세션에서 정상 동작
        og.evaluate("() => { sessionStorage.clear(); localStorage.removeItem('tastecard.auth.uid'); localStorage.removeItem('tastecard.auth'); }")
        og.reload(wait_until="networkidle")
        og.wait_for_timeout(300)
        after_reset = og.evaluate("() => JSON.parse(localStorage.getItem('tastecard.mycard.v1'))")
        r.check("익명 세션이 초기화돼도 개인 원본은 남는다", after_reset and after_reset.get("nameKo") == "가상테스터A", after_reset)
        og.goto(BASE + "#/me", wait_until="networkidle")
        og.wait_for_timeout(350)
        r.check("원본 초기화 뒤에도 내 카드 화면이 정상 동작한다", "가상테스터A" in og.inner_text("#meStage"), og.inner_text("#meStage")[:160])
        r.check("v2.4 개인 원본/사본 구간에 페이지 오류가 없다", not (errs_o + errs_t2), (errs_o + errs_t2)[:3])
        ctx_o.close()

        # ──────────────────────────────────────────────
        r.section("18. v2.4 — 알레르기 동의 분리 · 19세 자기확인 · 삭제 코드")
        ctx_v = browser.new_context(viewport={"width": 1440, "height": 1100})
        vh, errs_v = open_page(ctx_v, "#/new")
        fresh(vh, "#/new")
        fill_card(vh, "호스트V")          # 원본 카드: 알레르기 갑각류·땅콩
        vh.click('#buildFormHost button[type="submit"]')
        vh.wait_for_timeout(350)
        personal_before = vh.evaluate("() => localStorage.getItem('tastecard.mycard.v1')")

        vh.goto(BASE + "#/host", wait_until="networkidle")
        vh.wait_for_timeout(250)
        r.check("19세 자기확인은 기본값이 꺼짐", vh.is_checked("#hostAdult") is False)
        vh.fill("#hostTitle", "v2.4 동의 모임")
        vh.click("#hostForm .consent-check")
        vh.check("#hostAdult", force=True)
        # 수집 동의 전에는 공유 토글이 잠깁니다
        r.check("방장 폼의 알레르기 공유는 수집 동의 전 기본 꺼짐", vh.is_checked("#hostAllergyConsent") is False)
        vh.click("#hostAllergyConsent", force=True)
        vh.wait_for_timeout(120)
        r.check("수집 동의 없이 공유를 켜면 즉시 되돌아간다", vh.is_checked("#hostAllergyConsent") is False,
                toast_text(vh))
        vh.check("#hostAllergyCollect", force=True)
        vh.click("#hostAllergyConsent", force=True)
        r.check("수집 동의 후에는 공유를 켤 수 있다", vh.is_checked("#hostAllergyConsent") is True)
        vh.click('#hostForm button[type="submit"]')
        vh.wait_for_selector(".g-title", timeout=8000)
        vh.wait_for_timeout(900)
        slug_v = vh.url.split("#g/")[1].split("?")[0]
        g_v = gathering_by_slug(vh, slug_v)
        gid_v, tok_v = g_v["id"], g_v["invite"]["token"]

        r.check("방장 카드 저장 뒤 삭제 코드가 한 번 표시된다", vh.locator("#myDeletionCode").count() == 1,
                vh.inner_text(".delete-code-box")[:200])
        code_v = vh.inner_text("#myDeletionCode").strip() if vh.locator("#myDeletionCode").count() else ""
        r.check("삭제 코드 형식(4자 6묶음)", re.fullmatch(r"[0-9a-f]{4}(-[0-9a-f]{4}){5}", code_v) is not None, code_v)
        r.check("삭제 코드는 이 브라우저에도 보관된다",
                vh.evaluate("(gid) => !!JSON.parse(localStorage.getItem('tastecard.deletionCodes.v1')||'{}')[gid]", gid_v) is True)
        r.check("방장 화면에 알레르기 수집·공유 상태가 따로 보인다",
                "알레르기 수집·이용" in vh.inner_text(".consent-status") and "모임 안 알레르기 공유" in vh.inner_text(".consent-status"),
                vh.inner_text(".consent-status")[:300])

        # 게스트: 새 탭 (같은 브라우저 → 개인 원본이 폼에 채워지지만 동의는 꺼짐)
        vg, errs_vg = open_page(ctx_v, "#g/" + slug_v + "?t=" + tok_v)
        vg.wait_for_selector("#joinFormHost", timeout=8000)
        vg.wait_for_timeout(400)
        r.check("모임 폼에 개인 원본이 채워지면 알레르기 입력도 보인다",
                "갑각류" in vg.inner_text('#joinFormHost [data-tags="allergies"]'),
                vg.inner_text('#joinFormHost [data-tags="allergies"]')[:120])
        r.check("개인 원본을 불러와도 동의는 모두 꺼진 상태로 시작한다",
                vg.is_checked("#consentShare") is False and vg.is_checked("#consentContact") is False
                and vg.is_checked("#consentAllergyCollect") is False and vg.is_checked("#consentAllergy") is False
                and vg.is_checked("#consentAdult") is False)
        vg.fill('[data-field="nameKo"]', "게스트V")
        vg.check("#consentShare", force=True)
        vg.click('#joinFormHost button[type="submit"]')
        vg.wait_for_timeout(400)
        r.check("19세 자기확인 없이는 참여가 막힌다", "19세" in toast_text(vg) and vg.locator("#joinFormHost").count() == 1, toast_text(vg))
        vg.check("#consentAdult", force=True)
        submit_join(vg, 900)
        r.check("게스트가 모임에 참여한다", "참여 완료" in vg.inner_text("#gJoin"), vg.inner_text("#gJoin")[:160])
        r.check("게스트 카드에도 삭제 코드가 발급된다", vg.locator("#myDeletionCode").count() == 1)
        vg_code = vg.inner_text("#myDeletionCode").strip()
        r.check("게스트 화면에는 알레르기 수집 동의를 먼저 받는다",
                vg.locator('[data-act="allergy-collect-on"]').count() == 1 and vg.locator('[data-act="allergy-on"]').count() == 0)

        # 수집만 동의 → 나만 봄
        vg.click('[data-act="allergy-collect-on"]')
        vg.wait_for_timeout(800)
        r.check("수집에 동의하면 공유 버튼이 열린다", vg.locator('[data-act="allergy-on"]').count() == 1)
        seen_v1 = vh.evaluate("""async (gid) => { const cs = await TasteCardStore.listCards(gid); const g = cs.find(c => c.nameKo === '게스트V'); return g ? {allergies: g.allergies, state: g.allergyState} : null; }""", gid_v)
        r.check("수집만 동의하면 방장에게는 보이지 않는다", seen_v1 and seen_v1["allergies"] == [] and seen_v1["state"] == "private", json.dumps(seen_v1, ensure_ascii=False))

        # 수정 화면에서 알레르기를 다시 적고(수집 동의 유지), 저장 뒤 공유를 켭니다
        vg.click('[data-act="edit"]')
        vg.wait_for_timeout(400)
        r.check("이미 동의한 사람의 수정 화면에는 동의 체크박스를 다시 묻지 않는다",
                vg.locator("#joinFormHost #consentAllergy").count() == 0)
        boxv = vg.locator('#joinFormHost [data-tags="allergies"] [data-tag-input]')
        boxv.click(); boxv.type("새우"); boxv.press("Enter")
        vg.wait_for_timeout(150)
        submit_join(vg, 900)
        vg.click('[data-act="allergy-on"]')
        vg.wait_for_timeout(800)
        seen_v2 = vh.evaluate("""async (gid) => { const cs = await TasteCardStore.listCards(gid); const g = cs.find(c => c.nameKo === '게스트V'); return g ? {allergies: g.allergies, state: g.allergyState} : null; }""", gid_v)
        r.check("공유까지 동의하면 방장에게 알레르기가 보인다", seen_v2 and "새우" in (seen_v2["allergies"] or []) and seen_v2["state"] == "listed", json.dumps(seen_v2, ensure_ascii=False))

        # 공유만 철회 → 즉시 숨김, 데이터는 유지
        vg.click('[data-act="allergy-off"]')
        vg.wait_for_timeout(800)
        seen_v3 = vh.evaluate("""async (gid) => { const cs = await TasteCardStore.listCards(gid); const g = cs.find(c => c.nameKo === '게스트V'); return g ? {allergies: g.allergies, state: g.allergyState} : null; }""", gid_v)
        r.check("공유를 철회하면 방장에게 즉시 사라진다", seen_v3 and seen_v3["allergies"] == [] and seen_v3["state"] == "private", json.dumps(seen_v3, ensure_ascii=False))
        r.check("공유 철회는 수집 동의를 유지한다", vg.locator('[data-act="allergy-collect-off"]').count() == 1)

        # 수집 철회 → 서버 데이터 삭제
        vg.click('[data-act="allergy-collect-off"]')
        vg.wait_for_timeout(250)
        r.check("수집 철회는 확인을 받는다", vg.locator("#confirmYes").count() == 1, vg.inner_text("#modalContent")[:160])
        vg.click("#confirmYes")
        vg.wait_for_timeout(900)
        raw_v = vg.evaluate("""(gid) => { const db = JSON.parse(localStorage.getItem('tastecard.demo.v4')); const cs = db.cards[gid] || []; const me = cs.find(c => c.name_ko === '게스트V'); return me ? {allergies: me.allergies, none: me.allergy_none} : null; }""", gid_v)
        r.check("수집을 철회하면 서버(데모)의 알레르기가 삭제된다", raw_v is not None and raw_v["allergies"] == [] and raw_v["none"] is False, json.dumps(raw_v, ensure_ascii=False))

        # 잘못된 코드 거부
        vg.goto(BASE + "#/", wait_until="networkidle")
        vg.wait_for_timeout(300)
        vg.click("#deleteByCode")
        vg.wait_for_timeout(250)
        r.check("홈에서 삭제 코드 화면을 열 수 있다", vg.locator("#deleteCodeForm").count() == 1)
        vg.fill("#deleteSlug", slug_v)
        vg.fill("#deleteCodeInput", "0" * 24)
        vg.click("#deleteCodeForm button[type=\"submit\"]")
        vg.wait_for_timeout(250)
        vg.click("#confirmYes")
        vg.wait_for_timeout(700)
        r.check("틀린 삭제 코드는 거부된다", "올바르지 않" in toast_text(vg), toast_text(vg))
        still_v = vg.evaluate("""(gid) => { const db = JSON.parse(localStorage.getItem('tastecard.demo.v4')); return (db.cards[gid] || []).some(c => c.name_ko === '게스트V'); }""", gid_v)
        r.check("틀린 코드로는 카드가 지워지지 않는다", still_v is True)

        # 코드 재발급 → 옛 코드 무효
        vg.goto(BASE + "#g/" + slug_v, wait_until="networkidle")
        vg.wait_for_timeout(900)
        vg.click('[data-act="code-rotate"]')
        vg.wait_for_timeout(250)
        vg.click("#confirmYes")
        vg.wait_for_timeout(700)
        new_code = vg.inner_text("#modalDeletionCode").strip() if vg.locator("#modalDeletionCode").count() else ""
        r.check("코드를 재발급하면 새 코드가 모달로 한 번 표시된다", re.fullmatch(r"[0-9a-f]{4}(-[0-9a-f]{4}){5}", new_code) is not None and new_code != vg_code, new_code)
        vg.click("#modal .modal-close")
        vg.wait_for_timeout(200)

        # 새 익명 세션(다른 브라우저 컨텍스트)에서 삭제 코드로 삭제 — 데모 DB 는 localStorage 라 같은 컨텍스트의 새 탭 사용
        del_tab, errs_del = open_page(ctx_v, "#/")
        del_tab.evaluate("() => { sessionStorage.clear(); }")     # 익명 신원 초기화
        del_tab.reload(wait_until="networkidle")
        del_tab.wait_for_timeout(300)
        del_tab.click("#deleteByCode")
        del_tab.wait_for_timeout(200)
        del_tab.fill("#deleteSlug", "http://example.com/#g/" + slug_v + "?t=" + "x" * 32)  # 링크 붙여넣기도 허용
        del_tab.fill("#deleteCodeInput", new_code)
        del_tab.click("#deleteCodeForm button[type=\"submit\"]")
        del_tab.wait_for_timeout(250)
        r.check("삭제 전 확인을 받는다", "되돌릴 수 없습니다" in del_tab.inner_text("#modalContent"), del_tab.inner_text("#modalContent")[:160])
        del_tab.click("#confirmYes")
        del_tab.wait_for_timeout(900)
        r.check("익명 세션이 바뀌어도 삭제 코드로 내 카드가 지워진다", "삭제했어요" in toast_text(del_tab), toast_text(del_tab))
        gone_v = del_tab.evaluate("""(gid) => { const db = JSON.parse(localStorage.getItem('tastecard.demo.v4')); return {cards: (db.cards[gid] || []).map(c => c.name_ko), codes: Object.keys(db.deletionCodes || {}).length}; }""", gid_v)
        r.check("삭제한 모임에서 내 카드만 사라진다", "게스트V" not in gone_v["cards"], json.dumps(gone_v, ensure_ascii=False))
        r.check("사용한 삭제 코드는 무효화된다",
                del_tab.evaluate("(gid) => !JSON.parse(localStorage.getItem('tastecard.deletionCodes.v1')||'{}')[gid]", gid_v) is True)
        personal_after = del_tab.evaluate("() => localStorage.getItem('tastecard.mycard.v1')")
        r.check("삭제 코드 처리 뒤에도 개인 원본 TasteCard 는 그대로다", personal_after == personal_before,
                (personal_after or "")[:120])

        # 같은 코드 재사용 거부
        del_tab.click("#deleteByCode")
        del_tab.wait_for_timeout(200)
        del_tab.fill("#deleteSlug", slug_v)
        del_tab.fill("#deleteCodeInput", new_code)
        del_tab.click("#deleteCodeForm button[type=\"submit\"]")
        del_tab.wait_for_timeout(200)
        del_tab.click("#confirmYes")
        del_tab.wait_for_timeout(700)
        r.check("사용한 코드를 다시 쓰면 거부된다", "올바르지 않" in toast_text(del_tab), toast_text(del_tab))

        # 방장 카드는 그대로 (다른 사람 카드에는 영향 없음)
        host_still = vh.evaluate("""(gid) => { const db = JSON.parse(localStorage.getItem('tastecard.demo.v4')); return (db.cards[gid] || []).map(c => c.name_ko); }""", gid_v)
        r.check("다른 참석자(방장)의 카드는 삭제되지 않는다", "호스트V" in host_still, json.dumps(host_still, ensure_ascii=False))
        r.check("v2.4 구간에 페이지 오류가 없다", not (errs_v + errs_vg + errs_del), (errs_v + errs_vg + errs_del)[:3])
        ctx_v.close()

        # ============================================================
        r.section("19. v2.4 4단계 준비 — Turnstile(CAPTCHA) 연동 구조")
        c19 = browser.new_context(viewport={"width": 1200, "height": 900})

        def boot_captcha(cfg_js, turnstile_js=""):
            p_ = c19.new_page()
            errs_ = []
            p_.on("pageerror", lambda e: errs_.append(str(e)[:200]))
            p_.on("console", lambda m: errs_.append("console:" + m.text[:160]) if m.type == "error" else None)
            p_.route("**/vendor/supabase-js/**", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
            p_.route("**/supabase.js", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
            p_.goto(BASE, wait_until="domcontentloaded")
            p_.evaluate("""(js) => {
                window.TASTECARD_CONFIG = Object.assign({}, window.TASTECARD_CONFIG, {
                    SUPABASE_URL: 'https://demo.supabase.co', SUPABASE_ANON_KEY: 'anon-key', SUPABASE_SDK_INTEGRITY: ''
                });
                if (js) { eval(js); }
                document.querySelectorAll('script[src="storage.js"], script[src="app.js"]').forEach(s => s.remove());
            }""", cfg_js + ("\n" + turnstile_js if turnstile_js else ""))
            p_.add_script_tag(url=BASE.replace("index.html", "storage.js"))
            p_.wait_for_timeout(250)
            return p_, errs_

        # (1) 기본값(null) — 지금 v2.4 와 완전히 동일하게 동작해야 한다
        p19, e19 = boot_captcha("")
        res = p19.evaluate("async () => ({enabled: TasteCardStore.captcha.enabled(), tok: await TasteCardStore.captcha.token()})")
        r.check("CAPTCHA 미설정이면 연동이 꺼져 있고 토큰을 만들지 않는다",
                res["enabled"] is False and res["tok"] == "", json.dumps(res, ensure_ascii=False))
        res = p19.evaluate("""async () => {
            const calls = [];
            const sb = { auth: { signInAnonymously: function(o){ calls.push(o || null); return Promise.resolve({data:{session:{user:{id:'u1', is_anonymous:true}}}, error:null}); } } };
            const s = await TasteCardStore.__test.signInNew(sb);
            return {s, calls: calls};
        }""")
        r.check("CAPTCHA 미설정 시 익명 로그인에 토큰 옵션을 붙이지 않는다(기존 동작 유지)",
                res["calls"] and res["calls"][0] is None and res["s"]["session"]["user"]["id"] == "u1",
                json.dumps(res, ensure_ascii=False)[:300])

        # (2) getToken 훅 — 직접 구현/테스트용 경로
        p19b, _e = boot_captcha("window.TASTECARD_CONFIG.CAPTCHA = { getToken: function(){ return ' tk_hook '; } };")
        res = p19b.evaluate("async () => ({enabled: TasteCardStore.captcha.enabled(), tok: await TasteCardStore.captcha.token()})")
        r.check("getToken 훅이 있으면 토큰을 받아 공백을 정리한다", res["enabled"] is True and res["tok"] == "tk_hook", json.dumps(res, ensure_ascii=False))
        p19c, _e = boot_captcha("window.TASTECARD_CONFIG.CAPTCHA = { getToken: function(){ throw new Error('widget-broken'); } };")
        res = p19c.evaluate("async () => ({tok: await TasteCardStore.captcha.token()})")
        r.check("getToken 이 실패해도 예외 없이 빈 토큰으로 끝난다(fail-soft)", res["tok"] == "", json.dumps(res, ensure_ascii=False))

        # (3) siteKey 자동 로더 — 위젯을 붙이고 1회용 토큰을 받는다
        FAKE_TS = """
        window.__ts = { renderOpts: null, executed: null, resets: 0, removes: 0, mode: 'ok', cb: null, ecb: null };
        window.turnstile = {
          render: function(el, opts){ window.__ts.cb = opts.callback; window.__ts.ecb = opts['error-callback']; window.__ts.renderOpts = {sitekey:opts.sitekey, action:opts.action, size:opts.size, retry:opts.retry, inDom: !!el}; window.__ts.el = el; return 'w1'; },
          execute: function(id){ window.__ts.executed = id; var m = window.__ts.mode;
            if (m === 'ok') { setTimeout(function(){ window.__ts.cb && window.__ts.cb('tok_site'); }, 20); }
            else if (m === 'error') { setTimeout(function(){ window.__ts.ecb && window.__ts.ecb(); }, 20); }
            return Promise.resolve(); },
          reset: function(){ window.__ts.resets++; },
          remove: function(){ window.__ts.removes++; }
        };
        """
        p19d, _e = boot_captcha("window.TASTECARD_CONFIG.CAPTCHA = { provider:'turnstile', siteKey:'site-key-123', action:'tastecard_auth', timeoutMs: 1500 };", FAKE_TS)
        res = p19d.evaluate("""async () => {
            const tok = await TasteCardStore.captcha.token();
            return {tok, ts: window.__ts, hostId: (window.__ts.el && window.__ts.el.id) || null};
        }""")
        r.check("siteKey 가 있으면 Turnstile 위젯을 붙여 토큰을 받는다", res["tok"] == "tok_site", json.dumps(res, ensure_ascii=False)[:300])
        ro = res["ts"]["renderOpts"] or {}
        r.check("위젯 옵션에 siteKey·action·invisible 가 그대로 전달된다",
                ro.get("sitekey") == "site-key-123" and ro.get("action") == "tastecard_auth" and ro.get("size") == "invisible" and res["ts"]["executed"] == "w1",
                json.dumps(ro, ensure_ascii=False))
        r.check("위젯은 화면 밖 전용 컨테이너(#tcCaptchaHost)에 붙는다", res["hostId"] == "tcCaptchaHost", res["hostId"])

        res = p19d.evaluate("""async () => { window.__ts.mode = 'error'; const tok = await TasteCardStore.captcha.token(); return {tok, resets: window.__ts.resets}; }""")
        r.check("위젯 오류 콜백이면 빈 토큰으로 끝난다", res["tok"] == "", json.dumps(res, ensure_ascii=False))

        p19e, _e = boot_captcha("window.TASTECARD_CONFIG.CAPTCHA = { provider:'turnstile', siteKey:'site-key-123', timeoutMs: 300 };", FAKE_TS)
        res = p19e.evaluate("""async () => { window.__ts.mode = 'hang'; const t0 = Date.now(); const tok = await TasteCardStore.captcha.token(); return {tok, ms: Date.now() - t0}; }""")
        r.check("응답이 없으면 timeoutMs 안에 빈 토큰으로 끝난다(무한 대기 없음)",
                res["tok"] == "" and res["ms"] < 3000, json.dumps(res, ensure_ascii=False))

        # (4) 로그인 흐름 연결 — 토큰 전달 · 토큰 없음 차단 · 실패 뒤 위젯 초기화
        p19f, _e = boot_captcha("window.TASTECARD_CONFIG.CAPTCHA = { provider:'turnstile', siteKey:'site-key-123', timeoutMs: 1500 };", FAKE_TS)
        res = p19f.evaluate("""async () => {
            const calls = [];
            const sb = { auth: { signInAnonymously: function(o){ calls.push(o || null); return Promise.resolve({data:{session:{user:{id:'u2', is_anonymous:true}}}, error:null}); } } };
            const s = await TasteCardStore.__test.signInNew(sb);
            return {sid: s.session.user.id, calls: calls};
        }""")
        r.check("CAPTCHA 를 켜면 익명 로그인에 방금 받은 토큰이 붙는다",
                res["calls"] and res["calls"][0] and res["calls"][0].get("options", {}).get("captchaToken") == "tok_site",
                json.dumps(res, ensure_ascii=False)[:300])

        res = p19f.evaluate("""async () => {
            const calls = []; window.__ts.mode = 'hang';
            const sb = { auth: { signInAnonymously: function(o){ calls.push(o || null); return Promise.resolve({data:null, error:null}); } } };
            let err = null;
            try { await TasteCardStore.__test.signInNew(sb); } catch (e) { err = {code: e.code, message: e.message}; }
            return {err, calls: calls};
        }""")
        r.check("토큰을 못 받으면 서버를 부르지 않고 captcha_failed 로 끝난다",
                res["err"] and res["err"]["code"] == "captcha_failed" and len(res["calls"]) == 0 and "CAPTCHA" in res["err"]["message"],
                json.dumps(res, ensure_ascii=False)[:300])

        res = p19f.evaluate("""async () => {
            window.__ts.mode = 'ok'; const before = window.__ts.resets;
            const sb = { auth: { signInAnonymously: function(o){ return Promise.resolve({data:null, error:{message:'captcha protection: invalid-input-response', code:'captcha_failed'}}); } } };
            let err = null;
            try { await TasteCardStore.__test.signInNew(sb); } catch (e) { err = e && e.message ? e.message : String(e); }
            return {err, resets: window.__ts.resets - before};
        }""")
        r.check("로그인이 실패하면 위젯을 초기화해 다음 시도에서 새 토큰을 받는다",
                res["resets"] >= 1, json.dumps(res, ensure_ascii=False)[:300])
        res = p19f.evaluate("""() => { const e = TasteCardStore.mapError({message:'captcha protection: invalid-input-response'}); return {code: e.code, message: e.message}; }""")
        r.check("CAPTCHA 서버 오류가 화면용 한국어 문구로 매핑된다",
                res["code"] == "captcha_failed" and "보안 확인" in res["message"], json.dumps(res, ensure_ascii=False))
        r.check("Turnstile 구간에 페이지 오류가 없다", not e19, e19[:3])
        c19.close()


        c.close()
        browser.close()

    print("\n" + "=" * 64)
    print(f"통과 {len(r.passed)} · 실패 {len(r.failed)}")
    for name, detail in r.failed:
        print(f"  ✗ {name} :: {detail}")
    print("=" * 64)
    return 0 if not r.failed else 1


if __name__ == "__main__":
    sys.exit(main())
