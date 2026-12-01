"""Two devices sharing a project through a mocked Microsoft Graph drive.

Device A imports a package, publishes it to "SharePoint", logs an item. Device B downloads the project,
sees A's item, adds a photo. Device A then sees B's photo.
python tests/e2e_sharepoint.py <package.frpkg> <photo.jpg> <screenshot_dir>
"""
import json
import os
import re
import sys
import time
from urllib.parse import unquote, urlparse

from playwright.sync_api import sync_playwright

PKG, PHOTO, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
BASE = "http://127.0.0.1:4173"
FILES = {}   # path -> {id, eTag, bytes, n}
IDS = {}
seq = [0]
errors = []
calls = []


def meta(path):
    f = FILES[path]
    return {"id": f["id"], "name": path.split("/")[-1], "eTag": f'"{f["id"]},{f["n"]}"', "size": len(f["bytes"]), "file": {}}


def graph(route, request):
    u = urlparse(request.url)
    p = unquote(u.path)
    m = request.method
    calls.append(f"{m} {p}")
    j = lambda o, s=200: route.fulfill(status=s, body=json.dumps(o), headers={"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"})
    if p.startswith("/v1.0/sites/") and p.endswith("/drives"):
        return j({"value": [{"id": "d1", "name": "Documents", "webUrl": "https://x.sharepoint.com/sites/P/Shared Documents"}]})
    if p.startswith("/v1.0/sites/"):
        return j({"id": "site1"})
    mi = re.match(r"^/v1.0/drives/d1/items/([^/]+)/content$", p)
    if mi:
        path = IDS.get(mi.group(1))
        if not path or path not in FILES:
            return j({"error": {"code": "itemNotFound", "message": "nf"}}, 404)
        return route.fulfill(status=200, body=FILES[path]["bytes"], headers={"Access-Control-Allow-Origin": "*"})
    mr = re.match(r"^/v1.0/drives/d1/root:/(.*?):(/.*)?$", p)
    if not mr:
        return j({"error": {"code": "bad", "message": p}}, 400)
    path, rest = mr.group(1), mr.group(2) or ""
    if rest == "/content" and m == "PUT":
        if path in FILES and request.headers.get("if-match") and request.headers["if-match"] != meta(path)["eTag"]:
            return j({"error": {"code": "preconditionFailed", "message": "etag"}}, 412)
        body = request.post_data_buffer or b""
        if path in FILES:
            FILES[path]["bytes"] = body
            FILES[path]["n"] += 1
        else:
            seq[0] += 1
            FILES[path] = {"id": f"i{seq[0]}", "bytes": body, "n": 1}
            IDS[f"i{seq[0]}"] = path
        return j(meta(path), 201)
    if rest == "/content" and m == "GET":
        if path not in FILES:
            return j({"error": {"code": "itemNotFound", "message": "nf"}}, 404)
        return route.fulfill(status=200, body=FILES[path]["bytes"], headers={"Access-Control-Allow-Origin": "*"})
    if rest == "/children":
        pre = path.rstrip("/") + "/"
        kids, folders = [], set()
        for k in FILES:
            if k.startswith(pre):
                tail = k[len(pre):]
                if "/" in tail:
                    folders.add(tail.split("/")[0])
                else:
                    kids.append(meta(k))
        if not kids and not folders:
            return j({"error": {"code": "itemNotFound", "message": "nf"}}, 404)
        return j({"value": kids + [{"id": "f_" + f, "name": f, "folder": {}} for f in sorted(folders)]})
    if rest == "" and m == "DELETE":
        if path in FILES:
            del FILES[path]
        return route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*"})
    if rest == "" and m == "GET":
        if path not in FILES:
            return j({"error": {"code": "itemNotFound", "message": "nf"}}, 404)
        return j(meta(path))
    return j({"error": {"code": "bad", "message": rest}}, 400)


SETTINGS = {"name": "", "clientId": "test-client", "siteUrl": "https://x.sharepoint.com/sites/P", "library": "Documents", "root": "Field Review"}


def device(b, name):
    ctx = b.new_context(viewport={"width": 1400, "height": 900})
    ctx.route(re.compile(r"https://graph\.microsoft\.com/.*"), graph)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(f"{name} pageerror: {e}"))
    page.on("console", lambda m: m.type == "error" and "status of 404" not in m.text and errors.append(f"{name} console: {m.text}"))
    page.goto(BASE + "/index.html")
    tok = {"access": "x", "refresh": "r", "exp": int(time.time() * 1000) + 3600_000, "name": name, "user": name.lower() + "@firm.ca"}
    page.evaluate("([s,t]) => { localStorage.setItem('fr-settings', JSON.stringify(s)); localStorage.setItem('fr-ms-token', JSON.stringify(t)); }",
                  [{**SETTINGS, "name": name}, tok])
    page.goto(BASE + "/index.html")
    page.wait_for_selector("#imp")
    return page


def wait_viewer(page):
    page.wait_for_url("**/viewer.html**")
    page.wait_for_selector(".rm", timeout=30000)
    page.wait_for_function("() => /All changes saved/.test(document.getElementById('stext').textContent)", timeout=30000)


with sync_playwright() as p:
    b = p.chromium.launch()
    A = device(b, "Alice")
    with A.expect_file_chooser() as fc:
        A.click("#imp")
    fc.value.set_files(PKG)
    A.wait_for_selector("[data-more]", timeout=30000)
    A.click("[data-more]")
    A.click("#mPub")
    A.wait_for_selector(".badge.sp", timeout=60000)
    print("published files:", len([k for k in FILES if "/package/" in k]))
    A.screenshot(path=os.path.join(OUT, "sp_01_published.png"))
    A.click("[data-open]")
    wait_viewer(A)
    print("A sync:", A.text_content("#stext"))
    # log an item on a room
    A.locator(".rm").first.click()
    A.fill("#ntext", "Paint touch-up needed at door frame.")
    A.locator("#pBody button.primary", has_text="Save").first.click()
    A.wait_for_function("() => /All changes saved/.test(document.getElementById('stext').textContent)", timeout=30000)
    items = [k for k in FILES if "/items/" in k]
    print("items on SharePoint after A:", items)
    A.screenshot(path=os.path.join(OUT, "sp_02_A_item.png"))

    B = device(b, "Bob")
    B.click("#fromSp")
    B.wait_for_selector("[data-dl]", timeout=30000)
    B.click("[data-dl]")
    B.wait_for_selector("[data-open]", timeout=60000)
    B.click("[data-open]")
    wait_viewer(B)
    B.wait_for_timeout(1500)
    n_b = B.evaluate("() => document.querySelectorAll('.rb').length")
    print("B sees room badges with items:", n_b)
    # B adds a photo item on the same room
    B.locator(".rm").first.click()
    B.fill("#ntext", "Photo of the frame.")
    with B.expect_file_chooser() as fc:
        B.locator("#pBody button", has_text="From folder").first.click()
    fc.value.set_files(PHOTO)
    B.wait_for_timeout(800)
    B.locator("#pBody button.primary", has_text="Save").first.click()
    B.wait_for_function("() => /All changes saved/.test(document.getElementById('stext').textContent)", timeout=30000)
    print("photo files:", [k for k in FILES if "/photo-files/" in k], "photo records:", [k for k in FILES if "/photos/" in k])
    B.screenshot(path=os.path.join(OUT, "sp_03_B_photo.png"))

    # A reloads and should see B's item + photo (fetched through the asset hook)
    A.reload()
    wait_viewer(A)
    A.wait_for_timeout(2500)
    A.locator(".rm").first.click()
    A.wait_for_timeout(800)
    texts = A.evaluate("() => document.getElementById('pBody').innerText")
    print("A items tab has both items:", "Paint touch-up" in texts, "Photo of the frame" in texts)
    A.locator("#ptabs button, .ptab", has_text="Photos").first.click() if A.locator("#ptabs button, .ptab", has_text="Photos").count() else None
    A.wait_for_timeout(2000)
    imgs = A.evaluate("() => [...document.querySelectorAll('#pBody img')].map(i => i.src.slice(0, 5) + ':' + i.naturalWidth)")
    print("A photo thumbnails:", imgs)
    A.screenshot(path=os.path.join(OUT, "sp_04_A_sees_photo.png"))
    b.close()

print("errors:", errors)
sys.exit(1 if errors else 0)
