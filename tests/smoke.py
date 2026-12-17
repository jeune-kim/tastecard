import sys, json
from playwright.sync_api import sync_playwright

BASE = "http://localhost:8811/index.html"

def main():
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width":1440,"height":1000})
        pg = ctx.new_page()
        errs = []
        pg.on("console", lambda m: errs.append((m.type, m.text[:300])) if m.type in ("error","warning") else None)
        pg.on("pageerror", lambda e: errs.append(("pageerror", str(e)[:300])))
        pg.goto(BASE, wait_until="networkidle")
        pg.wait_for_timeout(800)
        print("TITLE", pg.title())
        print("card present:", pg.locator("#sampleStage .biz-card").count())
        print("text has allergy:", "allergy (none)" in pg.inner_text("#sampleStage"))
        pg.screenshot(path="tests/shots/home-desktop.png", full_page=False)
        print("ERRORS", json.dumps(errs, ensure_ascii=False))
        b.close()

main()
