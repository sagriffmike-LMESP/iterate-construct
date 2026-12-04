"""ITERATE Contract Admin – find and import revised architectural sheets from new PDFs (SIs, CDs, COs, reissues).

  python ca_import.py --set <dir with data.json + sheets/> --pdf new.pdf [--pdf ...] --by "SI-019 Title" [--date 2026-12-10] [--dry]

For each full-size landscape page in the PDFs:
  * match it to a sheet of the set by comparing linework (FFT phase correlation, align.py)
  * read the newest row of the title-block revision table by OCR (tesseract), e.g. "12 2026/08/19 SI 16 ..."
  * if the revision is newer than the set's current one, import it with revise.apply (keeps the old image,
    appends revs[], moves room tags, doors and plan links), so pins carry forward on the platform.
Prints a JSON report: matched pages, imported sheets, pages that need a person to check.
"""
import argparse, io, json, os, re, subprocess, sys, datetime
import fitz
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align import _prep, _phase
from revise import apply

def small(img, w=620):
    return img.convert('L').resize((w, round(img.height * w / img.width)), Image.BILINEAR)

def rev_row(page):
    W, H = page.rect.width, page.rect.height; best = None
    for (y0, y1, z) in [(0.2, 0.8, 3), (0.1, 0.9, 2.5)]:
        pix = page.get_pixmap(matrix=fitz.Matrix(z, z), clip=fitz.Rect(W * 0.8, H * y0, W, H * y1))
        im = Image.open(io.BytesIO(pix.tobytes('png'))).convert('L').point(lambda v: 0 if v < 170 else 255)
        im.save('/tmp/_o.png')
        t = subprocess.run(['tesseract', '/tmp/_o.png', '-', '--psm', '6'], capture_output=True, text=True).stdout
        rows = []
        for l in t.splitlines():
            m = re.search(r'(\d{1,2})\s+(\d{4})\s*[/.-]\s*(\d{2})\s*[/.-]\s*(\d{2})\s+(.+?)(?:\s+[A-Z]{2,3})?\s*$', l.replace('|', ' ').strip())
            if m: rows.append((int(m.group(1)), f'{m.group(2)}-{m.group(3)}-{m.group(4)}', m.group(5).strip()))
        if rows:
            r = max(rows)
            if not best or r > best: best = r
    return best

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', required=True); ap.add_argument('--pdf', action='append', required=True)
    ap.add_argument('--by', default=''); ap.add_argument('--date', default=''); ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    D = json.load(open(os.path.join(a.set, 'data.json')))
    refs = []
    for i, sh in enumerate(D['sheets']):
        p = os.path.join(a.set, sh['img'])
        if os.path.exists(p): refs.append((i, sh['num'], _prep(small(Image.open(p)), 1)))
    rep = {'imported': [], 'skipped': [], 'check': []}
    for f in a.pdf:
        doc = fitz.open(f)
        for pg, page in enumerate(doc):
            W, H = page.rect.width, page.rect.height
            if W < H or W < 1500: continue
            im = Image.open(io.BytesIO(page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes('png')))
            q = _prep(small(im), 1)
            sc = sorted(((_phase(r, q)[2], num) for _, num, r in refs), reverse=True)
            row = rev_row(page)
            info = {'file': os.path.basename(f), 'page': pg + 1, 'best': [(round(s, 2), n) for s, n in sc[:3]], 'rev': row}
            if not sc or sc[0][0] < 0.18 or (len(sc) > 1 and sc[0][0] < 3 * sc[1][0]):
                rep['check'].append(info); continue          # not clearly one of the set's sheets (other discipline, sketch, heavy change)
            num = sc[0][1]; sh = next(s for s in D['sheets'] if s['num'] == num)
            if not row:
                rep['check'].append({**info, 'why': 'revision table not read'}); continue
            rev = f'Rev {row[0]}'; cur = int(re.sub(r'\D', '', sh.get('rev', '0')) or 0)
            if row[0] <= cur:
                rep['skipped'].append({**info, 'why': f'{num} already at {sh.get("rev")}'}); continue
            if a.dry: rep['imported'].append({**info, 'sheet': num, 'to': rev, 'dry': True}); continue
            tmp = f'/tmp/_new_{num}.png'; im.save(tmp)
            r = apply(D, a.set, num, tmp, rev, a.by or row[2], a.date or row[1])
            if r: rep['imported'].append({**info, **r})
    if not a.dry: json.dump(D, open(os.path.join(a.set, 'data.json'), 'w'), separators=(',', ':'))
    print(json.dumps(rep, indent=1))

if __name__ == '__main__':
    main()
