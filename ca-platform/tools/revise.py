"""Import revised drawing sheets into a CA platform drawing set (p/<key>/).

  python revise.py --set p/<key> --pdf "IFC Rev 06.pdf" --by "SI-004" [--date 2026-12-04]
  python revise.py --set p/<key> --png A2.1A=new.png --rev "Rev 06" --by "SI-004"     (already rendered)

For each sheet in the new PDF whose revision differs from the set's current revision:
  1. render it at 2x (32 colours for floor plans, 16 otherwise) to sheets/<num>-<rev>.png
  2. line it up with the current image (align.py) -> xf = [s, tx, ty], old -> new
  3. append {rev, img, date, by, xf} to sheet.revs (the first import also records the original)
  4. move this sheet's room tags, door locations and plan-to-plan links by xf
Pins saved on the old revision keep their coordinates and revision label; the platform maps them
through the revs chain, so every note shows on the latest sheet, marked as carried forward.
"""
import argparse, json, os, re, datetime
from PIL import Image
from align import align

def title_block(page):
    W, H = page.rect.width, page.rect.height; num = rev = None; best = 0
    for b in page.get_text('dict')['blocks']:
        for l in b.get('lines', []):
            for sp in l['spans']:
                x, y = sp['bbox'][0], sp['bbox'][1]; t = sp['text'].strip()
                if x > 0.86 * W and y > 0.9 * H and sp['size'] > best and re.match(r'^[A-Z]{1,2}\d', t):
                    best = sp['size']; num = t
                m = re.search(r'REVIS?I?ON\s*(\d+)', t, re.I)
                if m and x > 0.8 * W and y > 0.85 * H: rev = 'Rev ' + m.group(1).zfill(2)
    return num, rev

def move(pt, xf): return [xf[0] * pt[0] + xf[1], xf[0] * pt[1] + xf[2]]

def apply(D, base, num, new_png, rev, by, date):
    idx = next((i for i, s in enumerate(D['sheets']) if s['num'].upper() == num.upper()), None)
    if idx is None: print('  new sheet not in set, skipped:', num); return None
    sh = D['sheets'][idx]
    if sh.get('rev') == rev: print('  already current:', num, rev); return None
    old_png = os.path.join(base, sh['img'])
    xf, score = align(old_png, new_png)
    if score < 0.08: print(f'  WARNING {num}: weak alignment ({score}); check before publishing')
    if not sh.get('revs'): sh['revs'] = [{'rev': sh.get('rev') or 'Original', 'img': sh['img'], 'date': ''}]
    rel = f"sheets/{num}-{re.sub(r'[^A-Za-z0-9]+', '', rev)}.png"
    im = Image.open(new_png)
    im = im.convert('RGB').quantize(32 if sh.get('floor') else 16, method=Image.Quantize.FASTOCTREE)
    im.save(os.path.join(base, rel), optimize=True)
    sh['revs'].append({'rev': rev, 'img': rel, 'date': date, 'by': by, 'xf': xf})
    sh['img'] = rel; sh['rev'] = rev
    sh['rooms'] = [[k, *[round(v) for v in move((x, y), xf)]] for k, x, y in sh.get('rooms', [])]
    for d in D.get('doors', []):
        for l in d.get('locs', []):
            if l['s'] == idx: l['x'], l['y'] = [round(v) for v in move((l['x'], l['y']), xf)]
    s_, tx, ty = xf
    for L in D.get('xf', []):          # link [a, b, s, tx, ty, box]: b = s*a + t
        a, b, s, lx, ly = L[0], L[1], L[2], L[3], L[4]
        if a == idx:                   # a' = s_*a + r  ->  a = (a' - r)/s_
            L[2] = s / s_; L[3] = lx - L[2] * tx; L[4] = ly - L[2] * ty
        if b == idx:                   # b' = s_*b + r
            L[2] = L[2] * s_; L[3] = s_ * L[3] + tx; L[4] = s_ * L[4] + ty
            if len(L) > 5 and L[5]: L[5] = [round(v) for v in (*move(L[5][:2], xf), *move(L[5][2:], xf))]
    print(f'  {num}: {rev} imported ({by}), shift {xf}, score {score}')
    return {'sheet': num, 'rev': rev, 'xf': xf, 'score': score}

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', required=True); ap.add_argument('--pdf'); ap.add_argument('--png', action='append', default=[])
    ap.add_argument('--rev'); ap.add_argument('--by', default=''); ap.add_argument('--date', default=datetime.date.today().isoformat())
    a = ap.parse_args(); path = os.path.join(a.set, 'data.json'); D = json.load(open(path)); done = []
    if a.pdf:
        import fitz
        doc = fitz.open(a.pdf)
        for page in doc:
            num, rev = title_block(page)
            if not num: continue
            rev = a.rev or rev or 'Rev ?'
            tmp = f'/tmp/rev_{num}.png'; page.get_pixmap(matrix=fitz.Matrix(2, 2)).save(tmp)
            r = apply(D, a.set, num, tmp, rev, a.by, a.date); r and done.append(r)
    for spec in a.png:
        num, f = spec.split('=', 1); r = apply(D, a.set, num, f, a.rev or 'Rev ?', a.by, a.date); r and done.append(r)
    json.dump(D, open(path, 'w'), separators=(',', ':'))
    print(json.dumps(done))
