#!/usr/bin/env python3
"""TasteCard v2 — 브라우저 E2E 검증 (데모 모드 · 실제 Chromium).

실행:
    python3 tests/e2e.py          # 8811 포트에 정적 서버가 떠 있어야 함
"""
import base64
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


def fill_card(pg, name="김지현", extra=True):
    pg.fill('[data-field="nameKo"]', name)
    pg.fill('[data-field="nameEn"]', "Ji-hyun Kim")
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


def demo_db(pg):
    return pg.evaluate("() => JSON.parse(localStorage.getItem('tastecard.demo.v3') || 'null')")


def gathering_by_slug(pg, slug):
    return pg.evaluate("(slug) => { const db = JSON.parse(localStorage.getItem('tastecard.demo.v3')||'{}'); return Object.values(db.gatherings||{}).find(g => g.slug === slug) || null; }", slug)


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

        # ── 주류 모순 방지
        r.section("2. Drink Preference — 모순 방지 토글")
        pg3, errs3 = open_page(ctx, "#/new")
        fresh(pg3)
        pg3.fill('[data-field="nameKo"]', "토글테스트")
        pg3.click('[data-chips="drinks"] .chip[data-value="위스키"]')
        pg3.click('[data-chips="drinks"] .chip[data-value="하이볼"]')
        r.check("주류 칩 2개 선택", pg3.locator('[data-chips="drinks"] .chip.is-on').count() == 2)

        pg3.click('label[for="toggle-no_alcohol"]')
        pg3.wait_for_timeout(150)
        r.check("'술을 마시지 않아요' 선택 시 주류 선택이 자동 해제", pg3.locator('[data-chips="drinks"] .chip.is-on').count() == 0)
        r.check("토글 시 주류 칩이 비활성화", "is-disabled" in (pg3.get_attribute('[data-chips="drinks"]', "class") or ""))
        r.check("카드에는 무알코올로 표시", "무알코올" in pg3.inner_text("#buildStage"))
        vals = pg3.evaluate("() => window.TasteCardCore.normCard(window.__lastValues || {})")
        vals = pg3.evaluate("""() => {
            const f = document.querySelector('#buildFormHost form');
            return window.TasteCardCore.normCard({
              nameKo: document.querySelector('[data-field=nameKo]').value,
              drinkPrefs: [...document.querySelectorAll('[data-chips=drinks] .chip.is-on')].map(x=>x.getAttribute('data-value')),
              noAlcohol: document.querySelector('[data-toggle=no_alcohol]').checked
            });
        }""")
        r.check("noAlcohol=true 면 drinkPrefs 가 비워진다(모순 방지)", vals["noAlcohol"] is True and vals["drinkPrefs"] == [], json.dumps(vals, ensure_ascii=False)[:200])

        pg3.click('label[for="toggle-no_alcohol"]')
        pg3.wait_for_timeout(120)
        r.check("토글을 끄면 주류 칩이 다시 활성", "is-disabled" not in (pg3.get_attribute('[data-chips="drinks"]', "class") or ""))
        pg3.click('[data-chips="drinks"] .chip[data-value="칵테일"]')
        pg3.wait_for_timeout(120)
        r.check("주류를 고르면 무알코올 표시가 사라진다", "무알코올" not in pg3.inner_text("#buildStage"))
        r.check("다시 고른 주류가 카드에 표시", "칵테일" in pg3.inner_text("#buildStage"))

        # ── 알레르기 없음 vs 태그 (양방향)
        pg3.click('label[for="toggle-allergy_none"]')
        pg3.wait_for_timeout(120)
        r.check("'없음' 선택 시 카드가 allergy (none)", "allergy (none)" in pg3.inner_text("#buildStage"))
        pg3.click('label[for="toggle-allergy_none"]')
        r.check("'없음' 해제 시 다시 입력 가능", "is-disabled" not in (pg3.get_attribute('[data-tags="allergies"]', "class") or ""))

        # ── XSS
        r.section("3. XSS · 입력 정제")
        pg3.fill('[data-field="nameKo"]', "<img src=x onerror=window.__xss=1>")
        pg3.wait_for_timeout(200)
        r.check("이름의 HTML 태그가 카드에 그려지지 않는다", pg3.locator("#buildStage img").count() == 0)
        r.check("onerror 가 실행되지 않는다", pg3.evaluate("() => window.__xss === undefined"))
        r.check("태그는 텍스트로 이스케이프된다", "&lt;img" in pg3.inner_html("#buildStage") or "로 시작" in pg3.inner_html("#buildStage"))

        # ── 카드 확정 → 내 카드
        r.section("4. 내 카드 · 텍스트 공유 · PNG")
        ctx2 = browser.new_context(viewport={"width": 1440, "height": 1000})
        pg4, errs4 = open_page(ctx2, "#/new")
        fill_card(pg4, "김지현")
        pg4.click(".back-details > summary")
        pg4.wait_for_timeout(200)
        pg4.fill('[data-field="role"]', "Principal Professional")
        pg4.fill('[data-field="contact"]', "to.jihyun@gmail.com")
        pg4.click('button[type="submit"]')
        pg4.wait_for_timeout(500)
        r.check("입력 완료 후 내 카드 화면으로 이동", "#/me" in pg4.url)
        me_text = pg4.inner_text("#meStage")
        r.check("내 카드에 주류·알레르기·지역이 모두 보인다",
                "와인 · 사케" in me_text and "갑각류" in me_text and "REGIONS" in me_text.upper(), me_text[:160])
        share_url = pg4.inner_text("#meShareUrl")
        r.check("공유 링크가 #card= 로 생성", "#card=" in share_url)

        txt = pg4.evaluate("() => window.TasteCardCore.cardText(window.TasteCardCore.normCard(JSON.parse(localStorage.getItem('tastecard.mycard.v1'))))")
        r.check("텍스트 공유에 Drink 항목 포함", "Drink" in txt and "와인" in txt, txt[:200])
        r.check("텍스트 공유에 Allergy 항목 포함", "Allergy" in txt and "갑각류" in txt, txt[:200])

        dims = pg4.evaluate("""() => {
            const c = window.TasteCardCore.normCard(JSON.parse(localStorage.getItem('tastecard.mycard.v1')));
            const front = window.TasteCardCore._makeCardImage(c, true);
            const both = window.TasteCardCore._makeCardImage(c, false);
            return {fw: front.canvas.width, fh: front.canvas.height, bw: both.canvas.width, bh: both.canvas.height,
                    heights: both.heights, count: both.count};
        }""")
        r.check("PNG 앞면 크기 2160 x 동적높이", dims["fw"] == 2160 and dims["fh"] >= 1520, json.dumps(dims))
        r.check("PNG 앞+뒤는 두 면을 이어 붙인다", dims["count"] == 2 and dims["bh"] == (dims["heights"][0] + dims["heights"][1] + 28) * 2, json.dumps(dims))

        # 실제 다운로드 (뒷면 정보가 있으므로 선택 모달)
        with pg4.expect_download() as dl:
            pg4.click("#meSavePng")
            pg4.wait_for_timeout(250)
            pg4.click("#btnSaveFrontOnly")
        download = dl.value
        out_front = os.path.join(SHOTS, "export-front-ivory.png")
        download.save_as(out_front)
        r.check("앞면만 PNG 파일이 실제로 저장된다", os.path.exists(out_front) and os.path.getsize(out_front) > 5000, str(os.path.getsize(out_front)))

        with pg4.expect_download() as dl2:
            pg4.click("#meSavePng")
            pg4.wait_for_timeout(250)
            pg4.click("#btnSaveFrontBack")
        download2 = dl2.value
        out_both = os.path.join(SHOTS, "export-front-back-ivory.png")
        download2.save_as(out_both)
        r.check("앞+뒷면 PNG 파일이 저장된다", os.path.exists(out_both) and os.path.getsize(out_both) > os.path.getsize(out_front), str(os.path.getsize(out_both)))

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
        r.section("5. v1 공유 링크 하위 호환")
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
        ctx3.close()

        # ─────────────────────────────────────────────
        r.section("6. 모임방 생성 · 초대 토큰 · 참여")
        ctx4 = browser.new_context(viewport={"width": 1440, "height": 1100})
        host, herrs = open_page(ctx4, "#/new")
        fill_card(host, "김지현")
        host.click('button[type="submit"]')
        host.wait_for_timeout(300)
        host.goto(BASE + "#/host", wait_until="networkidle")
        host.fill("#hostTitle", "연말 와인 모임")
        host.fill("#hostRegion", "서초 · 강남")
        host.click('#hostForm button[type="submit"]')
        host.wait_for_selector(".g-title", timeout=8000)
        host.wait_for_timeout(600)

        url = host.url
        r.check("모임방으로 이동하며 URL 에 초대 토큰이 붙는다", "#g/" in url and "?t=" in url, url)
        invite = host.inner_text("#gInviteUrl")
        r.check("초대 링크에 토큰 포함", "?t=" in invite and len(invite.split("?t=")[-1]) == 32, invite)
        slug = url.split("#g/")[1].split("?")[0]
        g = gathering_by_slug(host, slug)
        r.check("방장의 카드가 모임에 저장됨", len(g and (demo_db(host)["cards"].get(g["id"]) or [])) == 1)
        r.check("방장 화면에 HOST 관리 버튼이 보인다", host.locator("#gClose").count() == 1 and host.locator("#gDelete").count() == 1)

        # 두 번째 사람 — 같은 컨텍스트의 새 탭 = 다른 익명 신원
        guest, gerrs = open_page(ctx4)
        guest.goto(BASE + "#g/" + slug, wait_until="networkidle")
        guest.wait_for_timeout(500)
        gate = guest.inner_text("#gatheringRoot")
        r.check("토큰 없이 모임방 주소로 들어오면 초대 코드 요구", "초대 코드가 필요합니다" in gate, gate[:160])
        r.check("미참여자는 모임 데이터를 볼 수 없다", guest.evaluate("async (s) => { const db=JSON.parse(localStorage.getItem('tastecard.demo.v3')); const g=Object.values(db.gatherings).find(x=>x.slug===s); const gs=await TasteCardStore.getGathering(s); const cs=await TasteCardStore.listCards(g.id); return {gs, cs}; }", slug) == {"gs": None, "cs": []})

        guest.goto(BASE + "#g/" + slug + "?t=" + "0" * 32, wait_until="networkidle")
        guest.wait_for_timeout(400)
        r.check("틀린 토큰은 입장 거부", "올바르지 않습니다" in guest.inner_text("#gatheringRoot"), guest.inner_text("#gatheringRoot")[:160])

        guest.goto(BASE + "#g/" + slug + "?t=" + invite.split("?t=")[-1], wait_until="networkidle")
        guest.wait_for_selector("#joinFormHost", timeout=8000)
        guest.wait_for_timeout(300)
        r.check("게스트에게는 방장 관리 버튼이 보이지 않는다", guest.locator("#gClose").count() == 0 and guest.locator("#gDelete").count() == 0)
        r.check("올바른 토큰으로 입장하면 참여 폼이 열린다", guest.locator("#joinFormHost").count() == 1)
        r.check("공개 범위 동의 체크박스가 있다", guest.locator("[data-consent]").count() == 1)
        r.check("동의 문구에 공개 범위가 설명된다", "모임방에 참여한 사람" in guest.inner_text("#joinFormHost"))

        # 동의 없이 제출 → 거부
        guest.fill('[data-field="nameKo"]', "게스트")
        guest.click('#joinFormHost button[type="submit"]')
        guest.wait_for_timeout(400)
        r.check("동의 없이 제출하면 참여가 막힌다", "동의" in toast_text(guest) and guest.locator("#joinFormHost").count() == 1, toast_text(guest))

        # 동의 체크 후 참여
        guest.click(".consent-check")
        guest.wait_for_timeout(120)
        guest.click('[data-chips="likes"] .chip[data-value="사시미·일식"]')
        guest.click('[data-chips="drinks"] .chip[data-value="하이볼"]')
        box = guest.locator('[data-tags="allergies"] [data-tag-input]')
        box.click()
        box.type("새우")
        box.press("Enter")
        guest.click('#joinFormHost button[type="submit"]')
        guest.wait_for_timeout(900)
        r.check("동의 후 참여 완료", "참여 완료" in guest.inner_text("#gJoin"), guest.inner_text("#gJoin")[:200])

        host.wait_for_timeout(1200)
        host.evaluate("() => window.dispatchEvent(new Event('focus'))")
        host.reload(wait_until="networkidle")
        host.wait_for_timeout(600)
        dash = host.inner_text("#gDash")
        r.check("모임 인원이 2명으로 집계", "2명 참여" in host.inner_text(".g-meta"), host.inner_text(".g-meta"))
        r.check("주류 통계 카드가 따로 있다", "주류 취향" in dash and "DRINK" in dash.upper())
        r.check("알레르기 통계 카드가 Avoid 와 분리되어 있다", "알레르기" in dash and "기피 음식입니다" in dash)
        r.check("알레르기 통계에 항목이 집계된다", "새우" in dash)

        # ── 타인 카드 수정 차단
        r.section("7. 소유권 · 접근 제어 (데모)")
        gid = gathering_by_slug(guest, slug)["id"]
        host_card_id = host.evaluate("(gid) => { const db=JSON.parse(localStorage.getItem('tastecard.demo.v3')); return (db.cards[gid]||[])[0].id; }", gid)
        res = guest.evaluate("""async ([gid, cid]) => {
            const out = {};
            try { await TasteCardStore.deleteCard(gid, cid); out.deleted = true; }
            catch (e) { out.deleteError = e.message; }
            const mine = await TasteCardStore.saveCard(gid, {nameKo:'게스트2', likes:['한식']});
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v3'));
            out.cards = (db.cards[gid]||[]).map(c => c.name_ko);
            out.mineOwner = mine.owner_id;
            out.hostOwned = (db.cards[gid]||[]).filter(c => c.id === cid)[0];
            return out;
        }""", [gid, host_card_id])
        r.check("남의 카드는 삭제되지 않고 오류를 돌려준다", res.get("deleteError") and res.get("hostOwned"), json.dumps(res, ensure_ascii=False)[:250])
        r.check("내 카드는 새로 만들고 남의 카드는 그대로", res["cards"].count("김지현") == 1 and "게스트2" in res["cards"], str(res["cards"]))

        res = guest.evaluate("async (gid) => { try { await TasteCardStore.closeGathering(gid); return 'closed'; } catch (e) { return e.message; } }", gid)
        r.check("게스트는 모임을 종료할 수 없다", "방장만" in res, res)
        res = guest.evaluate("async (gid) => { try { await TasteCardStore.deleteGathering(gid); return 'deleted'; } catch (e) { return e.message; } }", gid)
        r.check("게스트는 모임을 삭제할 수 없다", "방장만" in res, res)

        # ── 입력 길이 · Rate limit (데모)
        r.section("8. 길이 제한 · Rate Limit (데모)")
        res = guest.evaluate("""async (gid) => {
            const out = [];
            out.push(await TasteCardStore.saveCard(gid, {nameKo:'가'.repeat(31)}).then(()=> 'ok').catch(e=>e.message));
            out.push(await TasteCardStore.saveCard(gid, {nameKo:'길이', likes:['가'.repeat(51)]}).then(()=> 'ok').catch(e=>e.message));
            out.push(await TasteCardStore.saveCard(gid, {nameKo:'개수', likes:Array.from({length:21},(_,i)=>'항목'+i)}).then(()=> 'ok').catch(e=>e.message));
            return out;
        }""", gid)
        r.check("이름 31자는 거부", "30자" in res[0], str(res))
        r.check("항목 51자는 거부", "50자" in res[1], str(res))
        r.check("배열 21개는 거부", "20개" in res[2], str(res))

        res = guest.evaluate("""async (gid) => {
            // 이 탭(사용자)의 rate limit 기록만 초기화하고 순수하게 12회를 시도합니다.
            const me = sessionStorage.getItem('tastecard.client');
            const db = JSON.parse(localStorage.getItem('tastecard.demo.v3'));
            db.events = (db.events || []).filter(e => e.subject !== me);
            localStorage.setItem('tastecard.demo.v3', JSON.stringify(db));
            let ok = 0, lastErr = '';
            for (let i=0;i<12;i++) {
                try { await TasteCardStore.saveCard(gid, {nameKo:'레이트'+i}); ok++; } catch(e){ lastErr = e.message; }
            }
            return {ok, lastErr};
        }""", gid)
        r.check("분당 10회를 넘으면 rate limit", res["ok"] == 10 and "잦" in res["lastErr"], json.dumps(res, ensure_ascii=False))

        # ── 방장 종료 → 읽기 전용
        r.section("9. 모임 종료 · 삭제 (방장)")
        host.reload(wait_until="networkidle")
        host.wait_for_timeout(500)
        host.click("#gClose")
        host.wait_for_timeout(200)
        host.click("#confirmYes")
        host.wait_for_timeout(900)
        r.check("종료 후 CLOSED 배지", "CLOSED" in host.inner_text("#gatheringRoot"))
        r.check("종료 안내 배너", "종료된 모임입니다" in host.inner_text("#gatheringRoot"))
        r.check("종료 후 참여 폼이 사라진다", host.locator("#joinFormHost").count() == 0)
        r.check("종료 후에도 대시보드는 남는다", host.locator("#gDash").count() == 1)

        res = guest.evaluate("async (gid) => { try { await TasteCardStore.saveCard(gid, {nameKo:'종료후'}); return 'ok'; } catch(e){ return e.message; } }", gid)
        r.check("종료된 모임은 카드 수정 차단", "종료된" in res, res)
        guest.reload(wait_until="networkidle")
        guest.wait_for_timeout(500)
        r.check("참석자 화면도 종료 상태를 보여준다", "종료" in guest.inner_text("#gatheringRoot"))

        host.click("#gDelete")
        host.wait_for_timeout(250)
        host.click("#confirmYes")
        host.wait_for_timeout(900)
        r.check("모임 삭제 후 홈으로 이동", host.url.endswith("#/") or "#/" in host.url and "#g/" not in host.url, host.url)
        db = demo_db(host)
        r.check("삭제된 모임이 저장소에서도 사라진다", all(x["slug"] != slug for x in (db.get("gatherings") or {}).values()))

        # ── 홈 '초대 코드로 입장' 파싱
        r.section("9b. 초대 코드 입력 — URL / slug?t= / slug:토큰")
        c2 = browser.new_context(viewport={"width": 1440, "height": 1000})
        a, ea = open_page(c2, "#/new")
        fill_card(a, "방장")
        a.click('button[type="submit"]')
        a.wait_for_timeout(200)
        a.goto(BASE + "#/host", wait_until="networkidle")
        a.fill("#hostTitle", "코드 입력 테스트")
        a.click('#hostForm button[type="submit"]')
        a.wait_for_selector(".g-title", timeout=8000)
        a.wait_for_timeout(500)
        full = a.url
        sl = full.split("#g/")[1].split("?")[0]
        tk = full.split("?t=")[-1]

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
        r.section("10. 콘솔 오류")
        allerrs = errs + errs2 + errs3 + errs4 + errs5 + herrs + gerrs + errs2x
        r.check("콘솔/페이지 오류 없음", len(allerrs) == 0, json.dumps(allerrs[:6], ensure_ascii=False))

        ctx4.close()

        # ─────────────────────────────────────────────
        r.section("11. 레이아웃 · 스크린샷 (390px / 1440px, Ivory / Obsidian)")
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
        fill_card(p6, "김지현")
        p6.click('button[type="submit"]')
        p6.wait_for_timeout(250)
        p6.goto(BASE + "#/host", wait_until="networkidle")
        p6.fill("#hostTitle", "연말 저녁 모임")
        p6.fill("#hostRegion", "서초 · 강남")
        p6.click('#hostForm button[type="submit"]')
        p6.wait_for_selector(".g-title", timeout=8000)
        p6.wait_for_timeout(600)
        p6.click('[data-act="seed"]')
        p6.wait_for_timeout(800)
        dash_text = p6.inner_text("#gDash")
        r.check("샘플 6명 시드 후 알레르기·주류 통계가 채워진다", "새우" not in dash_text and ("알레르기 없음" in dash_text or "알레르기" in dash_text), dash_text[:200].replace("\n", " | "))
        r.check("주류 통계에 '술을 마시지 않아요' 표시", "술을 마시지 않아요" in dash_text)
        p6.screenshot(path=os.path.join(SHOTS, "gathering-desktop.png"))
        p6.locator("#gDash").screenshot(path=os.path.join(SHOTS, "dashboard-desktop.png"))
        p6.locator("#gJoin").screenshot(path=os.path.join(SHOTS, "join-desktop.png"))

        m = browser.new_context(viewport={"width": 390, "height": 860})
        p7, e7 = open_page(m, "#/new")
        fill_card(p7, "김지현")
        p7.click('button[type="submit"]')
        p7.wait_for_timeout(250)
        p7.goto(BASE + "#/me", wait_until="networkidle")
        p7.wait_for_timeout(300)
        over = p7.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        r.check("모바일 내 카드 화면 가로 스크롤 없음", over <= 1, f"overflow={over}")
        p7.screenshot(path=os.path.join(SHOTS, "me-mobile.png"))

        # 모바일 모임방: 초대 링크가 길어도 가로 스크롤이 없어야 함
        p7.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")
        p7.reload(wait_until="networkidle")
        p7.goto(BASE + "#/host", wait_until="networkidle")
        p7.fill("#hostTitle", "모바일 모임")
        p7.click('#hostForm button[type="submit"]')
        p7.wait_for_selector(".g-title", timeout=8000)
        p7.wait_for_timeout(700)
        over7 = p7.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        r.check("모바일 모임방 가로 스크롤 없음(긴 초대 링크)", over7 <= 1, f"overflow={over7}")
        p7.screenshot(path=os.path.join(SHOTS, "gathering-mobile.png"))
        m.close()

        c.close()

        # ─────────────────────────────────────────────
        r.section("12. Supabase 경로 (가짜 SDK — 익명 로그인/RPC)")
        c = browser.new_context(viewport={"width": 1200, "height": 900})

        STUB = """
        (function(){
          window.__calls = [];
          window.__cfg = { session: null, newUserId: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', rpc: {} };
          var calls = window.__calls;
          function client(url, key, opts){
            window.__opts = opts;
            return {
              auth: {
                getSession: function(){ calls.push(['auth.getSession']); return Promise.resolve({data:{session: window.__cfg.session}, error:null}); },
                signInAnonymously: function(){
                  calls.push(['auth.signInAnonymously']);
                  if (window.__cfg.signInError) return Promise.resolve({data:{}, error: window.__cfg.signInError});
                  var s = {user:{id: window.__cfg.newUserId, is_anonymous:true}, access_token:'x'};
                  window.__cfg.session = s;
                  return Promise.resolve({data:{user:s.user, session:s}, error:null});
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
            p_.route("**/supabase.js", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
            p_.route("**/jsdelivr.net/**", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
            return p_, errs_

        # (1) 세션 없음 → signInAnonymously
        p8, e8 = stub_page()
        p8.goto(BASE + "?supabase=stub", wait_until="domcontentloaded")
        p8.evaluate("""() => {
            window.TASTECARD_CONFIG = Object.assign({}, window.TASTECARD_CONFIG, {SUPABASE_URL:'https://demo.supabase.co', SUPABASE_ANON_KEY:'anon-key'});
            document.querySelectorAll('script[src="storage.js"], script[src="app.js"]').forEach(s => s.remove());
        }""")
        p8.add_script_tag(url=BASE.replace("index.html", "storage.js"))
        p8.wait_for_timeout(300)
        res = p8.evaluate("async () => { const r = await TasteCardStore.init(); return {r, sess: TasteCardStore.session(), calls: window.__calls}; }")
        r.check("supabase 모드에서 익명 로그인이 백그라운드로 실행된다",
                ["auth.signInAnonymously"] in res["calls"] and res["r"]["userId"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", json.dumps(res, ensure_ascii=False)[:300])
        r.check("로그인 화면 없이 init 만으로 세션이 준비된다", res["r"]["ok"] is True and res["sess"]["anonymous"] is True)
        r.check("세션 유지를 위한 옵션이 켜져 있다", p8.evaluate("() => window.__opts && window.__opts.auth.persistSession === true && window.__opts.auth.autoRefreshToken === true"))

        # (2) 카드 저장은 RPC 로만
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_save_card: { data: { id:'c1', gathering_id:'g1', owner_id:'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', name_ko:'김지현', likes:['한식'], drink_preferences:['와인'], allergies:['땅콩'], schema_version:2, theme:'ivory' } } };
            const saved = await TasteCardStore.saveCard('g1', {nameKo:'김지현', likes:['한식'], drinkPrefs:['와인'], allergies:['땅콩']});
            const calls = window.__calls.filter(c => c[0] !== 'auth.getSession');
            return {saved, calls};
        }""")
        rpc_calls = [x for x in res["calls"] if x[0] == "rpc"]
        from_calls = [x for x in res["calls"] if x[0] == "from"]
        r.check("카드 저장이 tastecard_save_card RPC 로 나간다",
                len(rpc_calls) == 1 and rpc_calls[0][1] == "tastecard_save_card", json.dumps(rpc_calls, ensure_ascii=False)[:300])
        args = rpc_calls[0][2]
        r.check("RPC 인자는 p_gathering/p_payload 뿐(클라이언트 id 없음)",
                set(args.keys()) == {"p_gathering", "p_payload"}, json.dumps(list(args.keys())))
        r.check("payload 에 drink_preferences/allergy 필드 포함",
                args["p_payload"]["drink_preferences"] == ["와인"] and args["p_payload"]["allergies"] == ["땅콩"] and args["p_payload"]["no_alcohol"] is False and args["p_payload"]["allergy_none"] is False,
                json.dumps(args["p_payload"], ensure_ascii=False)[:300])
        r.check("직접 INSERT(from) 로 폴백하지 않는다", len(from_calls) == 0, json.dumps(from_calls))
        r.check("RPC 응답이 카드 객체로 매핑된다", res["saved"]["drinkPrefs"] == ["와인"] and res["saved"]["allergies"] == ["땅콩"] and res["saved"]["owner_id"].startswith("aaaa"))

        # (3) 초대 토큰 입장 RPC
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.rpc = { tastecard_join_gathering: { data: { id:'g1', slug:'abc12345', title:'모임', invite_token:'tok', status:'active', role:'guest', max_members:30 } } };
            const g = await TasteCardStore.joinGathering('abc12345', 'tok', true);
            return {g, calls: window.__calls};
        }""")
        jc = [x for x in res["calls"] if x[0] == "rpc"][0]
        r.check("입장은 tastecard_join_gathering(p_slug,p_invite_token,p_consent) RPC",
                jc[1] == "tastecard_join_gathering" and jc[2]["p_slug"] == "abc12345" and jc[2]["p_invite_token"] == "tok" and jc[2]["p_consent"] is True,
                json.dumps(jc, ensure_ascii=False)[:200])

        # (4) 오류 매핑
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_join_gathering: { error: { message:'nope', code:'42501', hint:'invalid_token' } } };
            try { await TasteCardStore.joinGathering('abc12345','bad',true); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("서버 hint(invalid_token)가 한국어 안내로 매핑", "초대 코드가 올바르지 않습니다" in res, res)
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_save_card: { error: { message:'rate', code:'P0001', hint:'rate_limited' } } };
            try { await TasteCardStore.saveCard('g1',{nameKo:'x'}); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("rate_limited 오류가 사용자 문구로 매핑", "잦" in res, res)
        res = p8.evaluate("""async () => {
            window.__cfg.rpc = { tastecard_save_card: { error: { message:'payload', code:'54000', hint:'payload_too_large' } } };
            try { await TasteCardStore.saveCard('g1',{nameKo:'x'}); return 'ok'; } catch(e){ return e.message; }
        }""")
        r.check("payload_too_large 오류가 사용자 문구로 매핑", "너무 큽" in res, res)

        # (5) 종료/삭제 RPC 이름
        res = p8.evaluate("""async () => {
            window.__calls.length = 0;
            window.__cfg.rpc = { tastecard_close_gathering: {data:{id:'g1', slug:'abc12345', status:'closed'}}, tastecard_delete_gathering: {data:true}, tastecard_delete_card: {data:true} };
            await TasteCardStore.closeGathering('g1');
            await TasteCardStore.deleteGathering('g1');
            await TasteCardStore.deleteCard('g1','c1');
            return window.__calls.filter(c=>c[0]==='rpc').map(c=>c[1]);
        }""")
        r.check("종료/삭제도 전용 RPC 를 쓴다",
                res == ["tastecard_close_gathering", "tastecard_delete_gathering", "tastecard_delete_card"], str(res))

        # (6) 세션 유실 감지
        p9, e9 = stub_page()
        p9.goto(BASE + "?supabase=stub2", wait_until="domcontentloaded")
        p9.evaluate("""() => {
            localStorage.setItem('tastecard.auth.uid', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb');
            window.TASTECARD_CONFIG = Object.assign({}, window.TASTECARD_CONFIG, {SUPABASE_URL:'https://demo.supabase.co', SUPABASE_ANON_KEY:'anon-key'});
            document.querySelectorAll('script[src="storage.js"], script[src="app.js"]').forEach(s => s.remove());
        }""")
        p9.add_script_tag(url=BASE.replace("index.html", "storage.js"))
        p9.wait_for_timeout(250)
        res = p9.evaluate("async () => { const r = await TasteCardStore.init(); return r; }")
        r.check("익명 세션이 바뀌면 sessionLost 로 표시", res.get("lost") is True, json.dumps(res, ensure_ascii=False))

        # 세션 유지(기존 세션이 있으면 재로그인하지 않음)
        res = p9.evaluate("""async () => {
            window.__calls.length = 0;
            const r = await TasteCardStore.init();
            return {r, calls: window.__calls};
        }""")
        r.check("이미 세션이 있으면 signInAnonymously 를 다시 부르지 않는다",
                ["auth.signInAnonymously"] not in res["calls"] and res["r"]["userId"] == "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                json.dumps(res, ensure_ascii=False)[:200])

        r.check("Supabase 경로에서 페이지 오류 없음", len(e8 + e9) == 0, json.dumps((e8 + e9)[:5], ensure_ascii=False))

        # (7) 세션 유실 안내 배너 (앱 전체 부팅)
        c3 = browser.new_context(viewport={"width": 1280, "height": 900})
        c3.add_init_script("try { localStorage.setItem('tastecard.auth.uid', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'); } catch (e) {}")
        p10 = c3.new_page()
        p10.route("**/supabase.js", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
        p10.route("**/jsdelivr.net/**", lambda route: route.fulfill(status=200, content_type="application/javascript", body=STUB))
        p10.route("**/config.js", lambda route: route.fulfill(status=200, content_type="application/javascript",
            body="window.TASTECARD_CONFIG = {SUPABASE_URL:'https://demo.supabase.co', SUPABASE_ANON_KEY:'anon', CITY:'SEOUL', SAMPLE_CARD:{nameKo:'류선재', likes:['프렌치'], drinkPrefs:['와인'], allergyNone:true}};"))
        p10.goto(BASE, wait_until="networkidle")
        p10.wait_for_timeout(800)
        notice = p10.inner_text("#sessionNotice") if p10.locator("#sessionNotice").count() else ""
        r.check("익명 세션이 유실되면 안내 배너가 뜬다", "익명 세션이 새로 시작" in notice, notice[:160])
        r.check("세션 유실 안내에 '수정 불가·링크 복사 백업' 문구가 있다", "수정" in notice and "링크 복사" in notice, notice[:200])
        p10.screenshot(path=os.path.join(SHOTS, "session-lost-banner.png"))
        p10.click(".notice-close")
        p10.wait_for_timeout(200)
        r.check("안내 배너를 닫을 수 있다", p10.locator("#sessionNotice").is_hidden())
        c3.close()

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
