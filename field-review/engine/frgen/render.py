"""Step 2: render drawing sheets and read sheet numbers / titles from the title block."""
import os
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed

import fitz  # PyMuPDF
from PIL import Image

ZOOM = 2.0          # 2x: a 3456 x 2592 pt sheet renders at 6912 x 5184 px
MAX_PX = 9000       # cap for very large sheets

SERIES = {
    "0": "Life safety",
    "1": "Crawlspace, key & roof plans",
    "2": "Floor plans",
    "3": "Reflected ceiling plans",
    "4": "Elevations, sections & window types",
    "5": "Wall sections & plan details",
    "6": "Stairs & elevators",
    "7": "Enlarged floor plans",
    "8": "Interior elevations",
    "9": "Millwork, finishes & furniture",
}

NUM_RE = re.compile(r"^[A-Z]{1,3}-?\d{1,3}(\.\d{1,3}){0,3}[A-Z]?$")


def page_spans(page):
    """All text spans: [text, x0, y0, x1, y1, size, dx, dy] in PDF points."""
    out = []
    d = page.get_text("dict")
    for b in d.get("blocks", []):
        for ln in b.get("lines", []):
            dx, dy = ln.get("dir", (1, 0))
            for sp in ln.get("spans", []):
                t = sp.get("text", "").strip()
                if not t:
                    continue
                x0, y0, x1, y1 = sp["bbox"]
                out.append([t, round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1),
                            round(sp.get("size", 0), 1), round(dx, 3), round(dy, 3)])
    return out


def title_block_lines(spans, W, H):
    """Horizontal lines of text in the bottom-right title block corner."""
    lines = []
    for t, x0, y0, x1, y1, sz, dx, dy in spans:
        if x0 > 0.86 * W and y0 > 0.88 * H and abs(dy) < 0.01:
            lines.append((t, x0, y0, x1, y1, sz))
    return lines


def read_sheet_number(lines):
    cands = [l for l in lines if NUM_RE.match(l[0].replace(" ", ""))]
    if not cands:
        return ""
    cands.sort(key=lambda l: -l[5])
    return cands[0][0].replace(" ", "")


def read_title_candidates(lines, W, H, num):
    """Lines that may form the sheet title (19-26 pt on a 2592 pt high sheet)."""
    k = H / 2592.0
    out = []
    for t, x0, y0, x1, y1, sz in lines:
        if t.replace(" ", "") == num:
            continue
        if 17 * k <= sz <= 27 * k and 0.915 * H < y0 < 0.975 * H:
            out.append((y0, x0, t))
    out.sort()
    return [t for _, _, t in out]


def _render_one(args):
    pdf, i, out_png, colors = args
    doc = fitz.open(pdf)
    page = doc[i]
    W, H = page.rect.width, page.rect.height
    z = min(ZOOM, MAX_PX / max(W, H))
    pix = page.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    im = im.quantize(colors, method=Image.Quantize.FASTOCTREE)
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    im.save(out_png, optimize=True)
    return i, pix.width, pix.height, z


def scan_pdf(pdf):
    """Read every page's text spans, sheet number and title candidates (fast, no rendering)."""
    doc = fitz.open(pdf)
    pages = []
    for i, page in enumerate(doc):
        W, H = page.rect.width, page.rect.height
        spans = page_spans(page)
        lines = title_block_lines(spans, W, H)
        num = read_sheet_number(lines) or f"P{i + 1}"
        z = min(ZOOM, MAX_PX / max(W, H))
        pages.append({"i": i, "W": W, "H": H, "z": z, "w": round(W * z), "h": round(H * z),
                      "num": num, "spans": spans,
                      "_title_lines": read_title_candidates(lines, W, H, num)})
    # Lines repeated on most sheets are the project name / firm name: leave them out of titles.
    n = len(pages)
    freq = Counter(t for p in pages for t in set(p["_title_lines"]))
    common = {t for t, c in freq.items() if n >= 4 and c >= max(3, 0.6 * n)}
    seen = Counter()
    for p in pages:
        title = " ".join(t for t in p.pop("_title_lines") if t not in common).strip()
        p["title"] = re.sub(r"\s+", " ", title).upper()
        seen[p["num"]] += 1
        if seen[p["num"]] > 1:                       # duplicate sheet numbers (revised copies)
            p["num"] = f'{p["num"]}-{seen[p["num"]]}'
    return pages


def classify(pages):
    """Series, ceiling flag, floor/part for primary floor plans."""
    for p in pages:
        num, title = p["num"], p["title"]
        m = re.match(r"^A-?(\d)", num)
        p["ser"] = SERIES.get(m.group(1), "Other") if m else "Other"
        p["ceil"] = bool(re.search(r"REFLECTED CEILING|\bRCP\b|CEILING PLAN", title))
        p["floor"], p["part"] = primary_floor(num, title, p["ser"])
    return pages


LEVELS = [
    (r"CRAWL ?SPACE|BASEMENT|LOWER LEVEL|CELLAR|FOUNDATION", 0, None),
    (r"GROUND|MAIN|FIRST|LEVEL 1\b|1ST", 1, None),
    (r"SECOND|LEVEL 2\b|2ND", 2, None),
    (r"THIRD|LEVEL 3\b|3RD", 3, None),
    (r"FOURTH|LEVEL 4\b|4TH", 4, None),
    (r"FIFTH|LEVEL 5\b|5TH", 5, None),
    (r"PENTHOUSE|MECHANICAL PENTHOUSE", 8, None),
    (r"ROOF", 9, None),
]
EXCLUDE = r"REFLECTED|CEILING|ENLARGED|FINISH|FURNITURE|FURNISHING|LIFE SAFETY|KEY PLAN|SITE|DEMOLITION|" \
          r"PARTIAL|DETAIL|MILLWORK|EQUIPMENT|SIGNAGE|PHASING|FIRE SEPARATION|CODE|STAIR|ELEVATOR|PAVING|LANDSCAPE"


def level_of(title):
    for pat, lv, _ in LEVELS:
        if re.search(pat, title):
            return lv
    return None


def primary_floor(num, title, ser):
    """Return (floor name, part) for main floor / crawlspace / roof plans, else ('', '')."""
    if "PLAN" not in title or re.search(EXCLUDE, title):
        return "", ""
    if ser not in ("Floor plans", "Crawlspace, key & roof plans"):
        return "", ""
    lv = level_of(title)
    if lv is None:
        return "", ""
    m = re.search(r"^(.*?)\s*(FLOOR\s+)?PLAN", title)
    name = (m.group(1) if m else title).strip(" -–")
    if lv == 9:
        name = "Roof"
    elif lv == 0:
        name = "Crawlspace" if "CRAWL" in title else name.title()
    else:
        name = (name.title() + " Floor").replace("Floor Floor", "Floor") if "FLOOR" in title or "LEVEL" not in title else name.title()
    part = ""
    pm = re.search(r"PART\s+([A-Z0-9])\b|AREA\s+([A-Z0-9])\b", title)
    if pm:
        part = pm.group(1) or pm.group(2)
    else:
        sm = re.match(r"^A-?\d+(\.\d+)*([A-Z])$", num)
        if sm:
            part = sm.group(2)
    return name, part


def render_all(pdf, pages, out_dir, workers=None, progress=None, floor_colors=32, other_colors=16):
    """Render every page to out_dir/p<index>.png (quantised PNG). Updates pages with w/h/z."""
    jobs = []
    for p in pages:
        png = os.path.join(out_dir, f'p{p["i"]}.png')
        colors = floor_colors if (p.get("floor") or "PLAN" in p.get("title", "")) else other_colors
        jobs.append((pdf, p["i"], png, colors))
    workers = workers or max(1, min(6, (os.cpu_count() or 2) - 1))
    done = 0
    by_i = {p["i"]: p for p in pages}
    if workers == 1:
        it = map(_render_one, jobs)
        for i, w, h, z in it:
            by_i[i].update(w=w, h=h, z=z)
            done += 1
            progress and progress(done, len(jobs))
        return pages
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_render_one, j) for j in jobs]
        for f in as_completed(futs):
            i, w, h, z = f.result()
            by_i[i].update(w=w, h=h, z=z)
            done += 1
            progress and progress(done, len(jobs))
    return pages
