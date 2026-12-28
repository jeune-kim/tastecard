#!/usr/bin/env python3
"""TasteCard — LEX-I03 알레르기 모순 입력 심층 방어 (Chromium DOM 확인, 390×844).

대상: allergy state 가 explicit_none/none 인데 비어 있지 않은 알레르기 항목이 함께 온 모순 입력.
확인: 화면(DOM)에서 B1 보류 · 음식/음료 추천 0 · "알레르기 정보 확인 필요" 안내 · 모순 항목 원문 0 ·
      모순 해소 후 재조회 정상 복귀 · 정상 explicit_none 경로 유지.
실행:
    python3 tests/v3/lex_i03_contradiction_browser.py
(모든 요청은 Playwright route 로 저장소 파일만 응답 — 정적 서버 불필요 · 외부 요청 0)
결과: tests/v3/lex_i03_contradiction_results.json · 스크린샷 LEX_I03_SHOTS(기본 /workspace/tmp/ws-c-lex-i03-2026-12-29/lex-shots)
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import menu_guide_v21_browser as mg  # noqa: E402 — 공용 픽스처/라우트 하네스 재사용 (부작용 0)

SHOTS = os.environ.get("LEX_I03_SHOTS", "/workspace/tmp/ws-c-lex-i03-2026-12-29/lex-shots")
os.makedirs(SHOTS, exist_ok=True)
BASE = mg.BASE
RESULTS = []
_local = {"passed": 0, "failed": 0}


def check(tid, name, ok, detail=""):
    RESULTS.append({"id": tid, "name": name, "ok": bool(ok), "detail": "" if ok else str(detail)[:600]})
    if ok:
        _local["passed"] += 1
    else:
        _local["failed"] += 1
    print(("  PASS  " if ok else "  FAIL  ") + tid + "  " + name + (("  :: " + str(detail)[:300]) if (detail and not ok) else ""))
    return bool(ok)


def u1_obj(allergy):
    return {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": ["와인"], "notes": []}, "allergy": allergy}


def u2_obj():
    return {"userId": "u2", "card": {"nameKo": "가상 B", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": ["사케"], "notes": []}, "allergy": {"state": "explicit_none", "items": []}}


def snap(page):
    return page.evaluate("""() => {
        const txt = (sel) => { const e = document.querySelector(sel); return e ? e.innerText : null; };
        const cnt = (sel) => document.querySelectorAll(sel).length;
        const M = TasteCardV3.MenuGuideModel;
        const dg = document.querySelector('[data-mg-section="drink-guide"]');
        if (dg) { const b = dg.querySelector('.mg-acc'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); }
        return {
            badges: Array.from(document.querySelectorAll('[data-mg-badge]')).map(b => ({ id: b.getAttribute('data-mg-badge'), text: b.textContent })),
            goodCards: cnt('[data-mg-section="good-match"] [data-mg-candidate]'),
            goodEmpty: txt('[data-mg-empty="good-match"]') || '',
            hasChkCand: !!document.querySelector('[data-mg-section="check-needed-candidates"]'),
            chkText: txt('[data-mg-section="check-needed"]') || '',
            drinkText: dg ? dg.innerText : '',
            mustItems: cnt('[data-mg-section="must-avoid"] [data-mg-must-item]'),
            mustText: txt('[data-mg-section="must-avoid"]') || '',
            fixtureText: (document.getElementById('fixture') || {}).innerText || '',
            msg: M.B1_CONTRADICTION_MESSAGE, notice: M.NOTICE_ALLERGY_CONTRADICTION, drinkMsg: M.B1_CONTRADICTION_DRINK_MESSAGE,
            b1Reason: M.B1_REASON_CONTRADICTION
        };
    }""")


def read_preview(page):
    page.locator('[data-mg-action="preview"]').click()
    page.wait_for_timeout(150)
    return page.evaluate("() => { const e = document.querySelector('[data-mg-preview-text]'); return e ? e.textContent : null; }")


def close_preview(page):
    page.keyboard.press("Escape")
    page.wait_for_timeout(100)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = mg.new_context(browser)
        page = context.new_page()
        errs, ext_requests = [], []
        page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
        page.on("console", lambda m: errs.append("console.error: " + m.text) if m.type == "error" else None)
        page.on("request", lambda r: ext_requests.append(r.url) if not r.url.startswith(BASE) and not r.url.startswith("data:") and not r.url.startswith("blob:") else None)
        page.goto(BASE + "/__mg_fixture.html")
        page.wait_for_function("!!window.__mountFixture && !!window.TasteCardV3 && !!window.TasteCardV3.MenuGuideModel", timeout=15000)

        # ---------- 0) 기준선: 정상 explicit_none ----------
        mg.mount_fixture(page, [u1_obj({"state": "explicit_none", "items": []}), u2_obj()])
        b = snap(page)
        check("LEX-I03-B01", "기준선 explicit_none + 빈 항목 → Taste Match 카드 표시 · 배지 0", b["goodCards"] > 0 and len(b["badges"]) == 0, b)
        base_preview = read_preview(page)
        check("LEX-I03-B02", "기준선 미리보기 텍스트 캡처 · 알레르기 원문 0", bool(base_preview) and "새우" not in base_preview, base_preview)
        close_preview(page)

        # ---------- 1) 모순: explicit_none + 등록 알레르기(새우) ----------
        mg.mount_fixture(page, [u1_obj({"state": "explicit_none", "items": ["새우"]}), u2_obj()])
        s = snap(page)
        page.screenshot(path=os.path.join(SHOTS, "lex_i03_contradiction_hold_390x844.png"))
        check("LEX-I03-B03", "모순(explicit_none+새우): 배지 D2-contradiction '알레르기 정보 확인 필요'", any(x["id"] == "D2-contradiction" and x["text"].startswith("알레르기 정보 확인 필요") for x in s["badges"]), s["badges"])
        check("LEX-I03-B04", "모순: 배지 B1 '알레르기 정보 불일치 → 추천 보류'", any(x["id"] == "B1" and "추천 보류" in x["text"] and "알레르기 정보 불일치" in x["text"] for x in s["badges"]), s["badges"])
        check("LEX-I03-B05", "모순: Taste Match 카드 0 · 확인 필요 후보 섹션 없음", s["goodCards"] == 0 and not s["hasChkCand"], (s["goodCards"], s["hasChkCand"]))
        check("LEX-I03-B06", "모순: Taste Match 빈 문구 = 모순 보류 안내", s["goodEmpty"].strip() == s["msg"], (s["goodEmpty"], s["msg"]))
        check("LEX-I03-B07", "모순: 확인 필요 사항에 모순 안내·확인 필요 N명 문구 렌더", s["notice"] in s["chkText"] and "알레르기 정보 확인 필요" in s["chkText"], s["chkText"][:200])
        check("LEX-I03-B08", "모순: Drink Guide 보류 안내 · 추천 주류/논알코올 0", s["drinkMsg"] in s["drinkText"] and "추천 주류" not in s["drinkText"] and "추천 논알코올" not in s["drinkText"], s["drinkText"][:200])
        check("LEX-I03-B09", "모순: Must Avoid 항목 0 (항목 자동 분류 0)", s["mustItems"] == 0 and "분류된 알레르기·엄격 제한 없음" in s["mustText"], (s["mustItems"], s["mustText"][:120]))
        check("LEX-I03-B10", "모순: 화면에 모순 항목 원문 '새우' 0건", "새우" not in s["fixtureText"], s["fixtureText"][:200])
        pv = read_preview(page)
        check("LEX-I03-B11", "모순: 미리보기 텍스트가 기준선과 동일 · 원문 0", pv == base_preview and "새우" not in (pv or ""), pv)
        close_preview(page)

        # ---------- 2) 모순 해소 후 재조회 → 정상 복귀 ----------
        page.evaluate("async () => { window.__cards[0].allergy = { state: 'explicit_none', items: [] }; await window.__view.refresh(); }")
        page.wait_for_timeout(250)
        s2 = snap(page)
        page.screenshot(path=os.path.join(SHOTS, "lex_i03_resolved_390x844.png"))
        check("LEX-I03-B12", "모순 해소(explicit_none+빈 항목) 후 재조회 → Taste Match 카드 복귀 · 배지 0", s2["goodCards"] > 0 and len(s2["badges"]) == 0, (s2["goodCards"], s2["badges"]))

        # ---------- 3) flat none + 미등록(두유) ----------
        flat = {"userId": "u1", "card": {"nameKo": "가상 A", "likes": ["프렌치"], "avoids": ["고수"], "drinkPrefs": ["와인"], "notes": []}, "allergyState": "none", "allergies": ["두유"]}
        mg.mount_fixture(page, [flat, u2_obj()])
        s3 = snap(page)
        check("LEX-I03-B13", "모순(flat none+두유): B1 보류 · 카드 0 · 배지 B1", s3["goodCards"] == 0 and any(x["id"] == "B1" for x in s3["badges"]), s3["badges"])
        check("LEX-I03-B14", "모순(flat none+두유): 화면 원문 '두유' 0건 · 확인 필요 안내", "두유" not in s3["fixtureText"] and s3["notice"] in s3["chkText"], s3["fixtureText"][:200])

        # ---------- 4) 철회(비공개) → 기존 보호 유지 DOM ----------
        mg.mount_fixture(page, [u1_obj({"state": "not_disclosed"}), u2_obj()])
        s4 = snap(page)
        check("LEX-I03-B15", "비공개: Taste Match 0 · 확인 필요 후보만 · D2-private · 원문 0", s4["goodCards"] == 0 and s4["hasChkCand"] and any(x["id"] == "D2-private" for x in s4["badges"]), s4["badges"])

        check("LEX-I03-B16", "페이지 오류·콘솔 오류 0", len(errs) == 0, errs[:3])
        check("LEX-I03-B17", "외부 요청 0 (모든 요청 로컬 route)", len(ext_requests) == 0, ext_requests[:3])
        context.close()
        browser.close()

    passed = _local["passed"]
    failed = _local["failed"]
    print("\n" + "=" * 64)
    print("LEX-I03 브라우저 DOM 테스트: 통과 %d · 실패 %d" % (passed, failed))
    print("=" * 64)
    with open(os.path.join(HERE, "lex_i03_contradiction_results.json"), "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "failed": failed, "results": RESULTS}, f, ensure_ascii=False, indent=2)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
