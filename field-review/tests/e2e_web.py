"""End-to-end check of the web build against a real engine (fixture specs, no API calls).

Needs: engine on 127.0.0.1:8765 (token dev), `vite preview` on 127.0.0.1:4173, the fixture at /tmp/fx.
python tests/e2e_web.py <screenshot_dir>
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/shots"
os.makedirs(OUT, exist_ok=True)
BASE = "http://127.0.0.1:4173"
errors = []


def shot(page, name):
    page.screenshot(path=os.path.join(OUT, name + ".png"), full_page=False)


with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    ctx = b.new_context(viewport={"width": 1500, "height": 950}, permissions=["camera"])
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: m.type == "error" and errors.append("console: " + m.text))
    page.goto(BASE + "/index.html")
    page.evaluate("""() => { localStorage.setItem('fr-dev-engine','http://127.0.0.1:8765|dev');
        localStorage.setItem('fr-settings', JSON.stringify({name:'Test Reviewer', apiKey:'fixture'})); }""")
    page.goto(BASE + "/index.html")
    page.wait_for_selector("#newP")
    shot(page, "01_home_empty")

    page.click("#newP")
    page.wait_for_selector("#pName, #nj", timeout=20000)
    if page.locator("#nj").count():
        shot(page, "01b_recent_builds")
        page.click("#nj")
    page.wait_for_selector("#pName", timeout=20000)
    page.fill("#pName", "Sample Health Centre")
    page.fill("#pShort", "Sample")
    page.fill("#pKey", "shc")
    page.fill("#pJob", "9999A")
    page.dispatch_event("#pJob", "change")
    with page.expect_file_chooser() as fc:
        page.click('[data-add="drawings"]')
    fc.value.set_files("/tmp/fx/drawings.pdf")
    page.wait_for_selector('[data-slot="drawings"] li', timeout=20000)
    shot(page, "02_files")
    page.click("#go")
    page.wait_for_selector("#tabs button", timeout=300000)
    shot(page, "03_review_sheets")
    page.click('[data-t="doors"]')
    page.wait_for_selector("table.grid")
    shot(page, "04_review_doors")
    page.click('[data-t="hw"]')
    page.wait_for_selector("table.grid")
    page.click('[data-t="items"]')
    page.wait_for_selector("table.grid")
    # edit an FSR item text to prove edits flow through
    first = page.locator('table.grid textarea[data-c="text"]').first
    first.fill("Closer not installed (edited in review).")
    shot(page, "05_review_items")
    page.click("#build")
    page.wait_for_selector("#open", timeout=300000)
    shot(page, "06_done")

    page.click("#open")
    page.wait_for_url("**/viewer.html**", timeout=30000)
    page.wait_for_function("() => document.getElementById('loading') && getComputedStyle(document.getElementById('loading')).display==='none' || document.querySelectorAll('.rm').length>0", timeout=30000)
    page.wait_for_timeout(1500)
    shot(page, "07_viewer")
    info = page.evaluate("""() => ({rooms: document.querySelectorAll('.rm').length, rings: document.querySelectorAll('.ring,.pin,.dot').length,
        pins: document.querySelectorAll('.ip').length, tabs: [...document.querySelectorAll('#tabs .tab')].map(t=>t.innerText.replace(/\\n/g,' ')),
        back: !!document.getElementById('frBack'), title: document.title, sync: (document.getElementById('stext')||{}).textContent})""")
    print("viewer:", json.dumps(info))
    # open a room by tapping its tag highlight
    page.locator(".rm").first.click()
    page.wait_for_timeout(600)
    shot(page, "08_room_panel")
    print("panel open:", page.evaluate("() => document.getElementById('panel').classList.contains('open')"))
    # check the edited FSR item made it into the package
    item = page.evaluate("""async () => { const r = indexedDB.open('field-review-library'); await new Promise(x=>r.onsuccess=x);
        const t = r.result.transaction('files').objectStore('files').get('shc/data.json'); await new Promise(x=>t.onsuccess=x);
        return t.result.seeds.map(s=>s.text); }""")
    print("seeds:", item)
    page.click("#frBack")
    page.wait_for_selector("[data-open]")
    shot(page, "09_home_with_project")
    b.close()

print("errors:", errors)
sys.exit(1 if errors else 0)
