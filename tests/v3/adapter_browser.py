#!/usr/bin/env python3
"""TasteCard v3 — 실제 어댑터(store-v3.js) 계약 테스트 (Chromium 실행).

같은 케이스 파일(tests/v3/adapter_cases.js)을 node 없이 브라우저에서 돌립니다.
Node 가 있는 환경에서는 `node --test tests/v3/adapter.test.mjs` 로 같은 케이스를 실행합니다.

실행:
    python3 tests/v3/adapter_browser.py      # 8811 포트에 정적 서버가 떠 있어야 함
"""
import json
import os
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>adapter</title>
<body><pre id="out">boot</pre>
<script src="v3/store-v3.js"></script>
<script src="tests/v3/adapter_cases.js"></script>
<script>
window.__A = {
  eq(a, b) { if (a !== b) throw new Error('eq 실패: ' + JSON.stringify(a) + ' !== ' + JSON.stringify(b)); },
  deep(a, b) { const x = JSON.stringify(a), y = JSON.stringify(b); if (x !== y) throw new Error('deep 실패: ' + x + ' !== ' + y); },
  ok(a) { if (!a) throw new Error('ok 실패'); },
  throws(fn, re) { try { fn(); } catch (e) { if (re && !re.test(String(e && e.message || e))) throw new Error('다른 오류: ' + e); return; } throw new Error('throw 되지 않음'); },
  async rejects(p) { try { await p; } catch (e) { return e; } throw new Error('reject 되지 않음'); }
};
window.__runAll = async function () {
  const out = [];
  for (const c of TasteCardV3.AdapterCases.cases) {
    try { await c.run(window.__A, TasteCardV3.StoreV3); out.push({ name: c.name, ok: true }); }
    catch (e) { out.push({ name: c.name, ok: false, detail: String(e && e.message || e) }); }
  }
  return out;
};
window.__ready = true;
</script></body></html>
"""


def main():
    base = os.environ.get("TC_BASE", "http://localhost:8811")
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "adapter.html"), "w", encoding="utf-8") as fh:
            fh.write(PAGE)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:200]))
            # 파일 대신 http 로 열되, 페이지 안의 상대 경로는 서버 루트 기준입니다.
            page.route(base + "/__adapter.html", lambda route: route.fulfill(
                status=200, content_type="text/html; charset=utf-8", body=PAGE))
            page.goto(base + "/__adapter.html")
            page.wait_for_function("window.__ready === true", timeout=30000)
            results = page.evaluate("window.__runAll()")
            browser.close()

    passed = [r for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    for r in passed:
        print(f"  PASS  {r['name']}")
    for r in failed:
        print(f"  FAIL  {r['name']}  :: {r.get('detail')}")
    if errs:
        print("  page errors:", errs[:3])
    print("\n" + "=" * 64)
    print(f"통과 {len(passed)} · 실패 {len(failed)}")
    print("=" * 64)
    return 0 if not failed and not errs else 1


if __name__ == "__main__":
    sys.exit(main())
