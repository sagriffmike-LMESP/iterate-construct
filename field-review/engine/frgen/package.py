"""Write the project package (.frpkg), the static web bundle and the offline single-file HTML."""
import base64
import html
import json
import os
import re
import shutil
import zipfile

from . import __version__
from .util import now_ms, write_json

RES = os.path.join(os.path.dirname(__file__), "resources")


def viewer_html(key, name, short=None):
    with open(os.path.join(RES, "viewer_template.html"), encoding="utf-8") as f:
        t = f.read()
    title = f"{short or name} Field Review"
    t = re.sub(r'<meta name="project-key" content="[^"]*">', f'<meta name="project-key" content="{html.escape(key)}">', t, count=1)
    t = re.sub(r'<meta name="project-name" content="[^"]*">', f'<meta name="project-name" content="{html.escape(name)}">', t, count=1)
    t = re.sub(r"<title>[^<]*</title>", f"<title>{html.escape(title)}</title>", t, count=1)
    return t


def write_bundle(data, pngs, render_dir, out_dir, short=None):
    """Static bundle: index.html + data.json + sheets/*.png (publishable as-is, e.g. to claude.ai)."""
    pj = data["project"]
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "sheets"))
    for n, s in enumerate(data["sheets"]):
        shutil.copyfile(os.path.join(render_dir, f"p{pngs[n]}.png"), os.path.join(out_dir, s["img"]))
    write_json(os.path.join(out_dir, "data.json"), data)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(viewer_html(pj["key"], pj["name"], short))
    return out_dir


def write_frpkg(bundle_dir, path, data):
    pj = data["project"]
    manifest = {"format": "frpkg", "v": 1, "key": pj["key"], "name": pj["name"], "made": now_ms(),
                "sheets": len(data["sheets"]), "rooms": len(data["rooms"]), "doors": len(data["doors"]),
                "engine": __version__}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest), compress_type=zipfile.ZIP_DEFLATED)
        for root, _, files in os.walk(bundle_dir):
            for fn in sorted(files):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, bundle_dir).replace(os.sep, "/")
                ct = zipfile.ZIP_STORED if fn.endswith(".png") else zipfile.ZIP_DEFLATED
                z.write(full, rel, compress_type=ct)
    return manifest


def write_offline_html(bundle_dir, path, data, items=None, photos=None, which="plans"):
    """Single HTML file that works with no connection (the EMBED marker is replaced)."""
    with open(os.path.join(bundle_dir, "index.html"), encoding="utf-8") as f:
        t = f.read()
    img = {}
    nprim = next((i for i, s in enumerate(data["sheets"]) if not s["floor"]), len(data["sheets"]))
    for i, s in enumerate(data["sheets"]):
        if which == "all" or i < nprim or s["rooms"]:
            with open(os.path.join(bundle_dir, s["img"]), "rb") as f:
                img[s["num"]] = base64.b64encode(f.read()).decode()
    emb = {"data": data, "img": img, "items": items or [], "photos": photos or [], "made": now_ms()}
    tag = "<script>window.__EMBED=" + json.dumps(emb, ensure_ascii=False).replace("<", "\\u003c") + "</script>"
    marker = "<!--EMBED-->"
    if marker not in t:
        raise ValueError("viewer template has no EMBED marker")
    with open(path, "w", encoding="utf-8") as f:
        f.write(t.replace(marker, tag, 1))
    return path
