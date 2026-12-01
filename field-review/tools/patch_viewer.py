"""Make app/viewer.html from the Neepawa Field Review template (engine/frgen/resources/viewer_template.html).

The template stays the single source of truth. This script adds small, guarded hooks so the same page can
run inside the Field Review app (data from the device's project library, sync through SharePoint, native
file saving). Every hook is inert when window.__FR_HOST is absent, so the patched page still behaves exactly
like the template on claude.ai or as an offline copy.

python tools/patch_viewer.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "engine", "frgen", "resources", "viewer_template.html")
DST = os.path.join(ROOT, "app", "viewer.html")

HOST_BOOT = """<!--EMBED-->
<script>/* FR-HOST boot: only inside the Field Review app (never in an offline copy) */
(function(){ if(window.__EMBED) return; var q=new URLSearchParams(location.search); if(!q.get('p')) return;
  function m(n,v){ var e=document.querySelector('meta[name="'+n+'"]'); if(e&&v) e.setAttribute('content',v); }
  m('project-key',q.get('p')); m('project-name',q.get('n')); if(q.get('n')) document.title=q.get('n')+' Field Review';
  var r; window.__FR_HOST={ready:new Promise(function(x){r=x}),_resolve:function(v){r(v)}};
})();</script>
<script type="module" src="/src/viewer-host.js"></script>"""

PATCHES = [
    ("<!--EMBED-->", HOST_BOOT),
    ("function photoSrc(p){",
     "const HOSTA=p=>!!(p&&p.a&&window.__FR_HOST&&window.__FR_HOST.fetchAsset);\nfunction photoSrc(p){"),
    ("async function localUrl(k){ if(URLS.has(k)) return URLS.get(k); const b=await bget(k);",
     "async function localUrl(k){ if(URLS.has(k)) return URLS.get(k); let b=await bget(k); "
     "if(!b&&/^A:/.test(k)&&window.__FR_HOST&&window.__FR_HOST.fetchAsset){ try{ b=await window.__FR_HOST.fetchAsset(k.slice(2)); if(b) bput(k,b); }catch(e){} }"),
    ("${p.k?`<img data-k=\"${esc(p.k)}\" alt=\"\">`",
     "${(p.k||HOSTA(p))?`<img data-k=\"${esc(p.k||'A:'+p.a)}\" alt=\"\">`"),
    ("$('lbImg').src=p.k?await localUrl(p.k):photoSrc(p);",
     "$('lbImg').src=(p.k||HOSTA(p))?await localUrl(p.k||'A:'+p.a):photoSrc(p);"),
    ("const b=p.k?await bget(p.k):await (await fetch(photoSrc(p))).blob();",
     "const b=p.k?await bget(p.k):HOSTA(p)?(await bget('A:'+p.a)||await window.__FR_HOST.fetchAsset(p.a)):await (await fetch(photoSrc(p))).blob();"),
    ("const html=await (await fetch('index.html')).text();",
     "const html=window.__FR_HOST?await window.__FR_HOST.template():await (await fetch('index.html')).text();"),
    ("async function saveFile(name,data){",
     "async function saveFile(name,data){\n  if(window.__FR_HOST&&window.__FR_HOST.save){ try{ const ok=await window.__FR_HOST.save(name,data); if(ok) toast('Saved '+name); return !!ok; }catch(e){ toast('Could not save '+name); return false; } }"),
    ("(EMBED?Promise.resolve(EMBED.data):fetch('data.json').then(r=>r.json()))",
     "(EMBED?Promise.resolve(EMBED.data):window.__FR_HOST?window.__FR_HOST.ready.then(h=>h.data):fetch('data.json').then(r=>r.json()))"),
    ("async function sheetCacheCount(){", "async function sheetCacheCount(){ if(window.__FR_HOST) return SHEETS.length;"),
    ("Then open the live ${esc(PNAME)} Field Review page on claude.ai →",
     "Then open the live ${esc(PNAME)} Field Review (the claude.ai page or the Field Review app) →"),
    ("<p style=\"font-size:15.5px;line-height:1.45\">Share this page from claude.ai (Share button) so the team sees the same items. Contributors can add and close items; photo uploads need Editor access.</p>",
     "<p style=\"font-size:15.5px;line-height:1.45\">${window.__FR_HOST?'Items and photos sync through the project folder on SharePoint for everyone who has access to it.':'Share this page from claude.ai (Share button) so the team sees the same items. Contributors can add and close items; photo uploads need Editor access.'}</p>"),
]


def main():
    with open(SRC, encoding="utf-8") as f:
        t = f.read()
    for old, new in PATCHES:
        n = t.count(old)
        if n != 1:
            sys.exit(f"patch_viewer: expected 1 match, found {n}: {old[:70]!r}\n"
                     "The template changed - update tools/patch_viewer.py.")
        t = t.replace(old, new)
    with open(DST, "w", encoding="utf-8") as f:
        f.write(t)
    print("wrote", os.path.relpath(DST, ROOT))


if __name__ == "__main__":
    main()
