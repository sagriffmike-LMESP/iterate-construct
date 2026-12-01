"""Step 5: link plan-type drawings (floor <-> enlarged <-> finish/furniture <-> ceiling).

Each link is [a, b, s, tx, ty, [x0, y0, x1, y1]] meaning  b = s * a + t  (s >= 1), with the box
being the matched area on sheet b expanded by 300 px.
"""
import random
import re
from functools import lru_cache

import numpy as np

STD = [0.5, 0.75, 1, 4 / 3, 1.5, 2, 2.5, 3, 4]
NONPLAN = r"ELEVATION|SECTION|DETAIL|SCHEDULE|LEGEND|LIFE SAFETY|KEY PLAN|SITE PLAN|ASSEMBL|TYPES|DIAGRAM"


def is_plan_sheet(p):
    t = p.get("title", "")
    return ("PLAN" in t and not re.search(NONPLAN, t)) or bool(p.get("floor")) or bool(p.get("ceil"))


def _corr(la, lb, cap=9):
    P, Q, L = [], [], []
    for k in set(la) & set(lb):
        n = 0
        for p in la[k]:
            for q in lb[k]:
                P.append(p); Q.append(q); L.append(k)
                n += 1
                if n >= cap:
                    break
            if n >= cap:
                break
    return np.array(P, float).reshape(-1, 2), np.array(Q, float).reshape(-1, 2), L


def _best_translation(P, Q, s, tol, mask):
    """Densest cluster of translation votes t = q - s p among rows where mask is True."""
    idx = np.nonzero(mask)[0]
    if len(idx) == 0:
        return None, np.zeros(len(P), bool)
    T = Q[idx] - s * P[idx]
    d = np.abs(T[:, None, :] - T[None, :, :]).max(axis=2)
    cnt = (d <= tol).sum(axis=1)
    j = int(cnt.argmax())
    t = T[j]
    for _ in range(3):
        inl = mask & (np.abs(Q - (s * P + t)).max(axis=1) <= tol)
        if inl.sum() == 0:
            break
        t = np.median(Q[inl] - s * P[inl], axis=0)
    inl = mask & (np.abs(Q - (s * P + t)).max(axis=1) <= tol)
    return t, inl


def _snap(s):
    for v in STD:
        if abs(s / v - 1) < 0.12:
            return v
    return s


def _distinct_labels(L, inl):
    return len({L[i] for i in np.nonzero(inl)[0]})


def fit_pair(la, lb, min_tags=5, max_views=4, tol_base=42, seed=0):
    """All fits b = s a + t between two sheets' label positions. Returns [(s, t, inlier_mask, P, Q)]."""
    P, Q, L = _corr(la, lb)
    if len(P) < min_tags:
        return []
    rng = random.Random(seed)
    mask = np.ones(len(P), bool)
    fits = []
    for _ in range(max_views):
        best = None
        scales = set(STD)
        # free estimates from random pairs (catches non-standard ratios)
        idx = np.nonzero(mask)[0]
        if len(idx) >= 2:
            for _ in range(min(300, len(idx) * 4)):
                i, j = rng.sample(list(idx), 2)
                if L[i] == L[j]:
                    continue
                dp = np.hypot(*(P[j] - P[i]))
                if dp < 150:
                    continue
                scales.add(round(_snap(np.hypot(*(Q[j] - Q[i])) / dp), 3))
        for s in scales:
            if not (0.24 <= s <= 4.2):
                continue
            tol = tol_base * max(1.0, s)
            t, inl = _best_translation(P, Q, s, tol, mask)
            if t is None:
                continue
            n = _distinct_labels(L, inl)
            if best is None or n > best[0] or (n == best[0] and s in STD and best[1] not in STD):
                best = (n, s, t, inl)
        if not best or best[0] < min_tags:
            break
        n, s, t, inl = best
        fits.append((s, t, inl, P, Q))
        mask &= ~inl
        # also drop every correspondence of the same labels (avoid re-fitting duplicates)
        used = {L[i] for i in np.nonzero(inl)[0]}
        mask &= np.array([l not in used for l in L])
        if mask.sum() < min_tags:
            break
    return fits


def _orient(a, b, s, t, P, Q, inl):
    """Return (a, b, s, t, Pb_inliers) with s >= 1 (b is the larger-scale sheet)."""
    if s < 1 - 1e-6:
        s2 = 1 / s
        t2 = -t / s
        return b, a, s2, t2, P[inl]
    return a, b, s, t, Q[inl]


def link_sheets(pages, labels_by_sheet, plan_idx, images=None, progress=None, min_tags=5):
    """Compute all links among plan sheets. images: {sheet_index: png_path} for linework refinement."""
    links = []
    pairs = [(a, b) for ai, a in enumerate(plan_idx) for b in plan_idx[ai + 1:]]
    for n, (a, b) in enumerate(pairs):
        la, lb = labels_by_sheet.get(a, {}), labels_by_sheet.get(b, {})
        if len(set(la) & set(lb)) >= min_tags:
            fits = fit_pair(la, lb, min_tags=min_tags)
            found = []
            for s, t, inl, P, Q in fits:
                A, B, s2, t2, pts_b = _orient(a, b, s, t, P, Q, inl)
                # merge views on the same pair closer than 450 px (tag placement noise)
                if any(f[0] == A and f[1] == B and abs(f[2] - s2) < 1e-3 and np.hypot(*(f[3] - t2)) < 450 for f in found):
                    continue
                Wb, Hb = pages[B]["w"], pages[B]["h"]
                x0, y0 = pts_b.min(axis=0) - 300
                x1, y1 = pts_b.max(axis=0) + 300
                box = [int(max(0, x0)), int(max(0, y0)), int(min(Wb, x1)), int(min(Hb, y1))]
                found.append([A, B, s2, np.array(t2, float), box])
            for A, B, s2, t2, box in found:
                if images and A in images and B in images:
                    try:
                        t2 = refine(images[A], images[B], s2, t2, box)
                    except Exception:
                        pass
                links.append([A, B, float(s2), round(float(t2[0]), 1), round(float(t2[1]), 1), box])
        if progress:
            progress(n + 1, len(pairs))
    return links


@lru_cache(maxsize=6)
def _prep(path, scale):
    """Greyscale linework: inverted, dilated 3x3, Gaussian-blurred (sigma 2), at `scale` resolution."""
    from PIL import Image, ImageFilter
    im = Image.open(path).convert("L")
    im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.BOX)
    im = Image.eval(im, lambda v: 255 - v).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(2))
    return np.asarray(im, dtype=np.float32)


def _warp(A, s, tx, ty, shape):
    """Image A mapped into b's frame (b = s*a + t), output size shape (h, w)."""
    from PIL import Image
    im = Image.fromarray(A)
    out = im.transform((shape[1], shape[0]), Image.AFFINE, (1 / s, 0, -tx / s, 0, 1 / s, -ty / s), resample=Image.BILINEAR)
    return np.asarray(out, dtype=np.float32)


def ncc(search, tpl):
    """Normalised cross-correlation (same as OpenCV TM_CCOEFF_NORMED), valid positions only, via FFT."""
    H, W = search.shape
    h, w = tpl.shape
    t = tpl - tpl.mean()
    tn = np.sqrt((t * t).sum())
    if tn < 1e-6:
        return np.zeros((H - h + 1, W - w + 1), np.float32)
    fh, fw = H + h - 1, W + w - 1
    F = np.fft.rfft2(search, (fh, fw)) * np.conj(np.fft.rfft2(t, (fh, fw)))
    num = np.fft.irfft2(F, (fh, fw))[:H - h + 1, :W - w + 1]

    def box(a):  # window sums with an integral image
        c = np.pad(a, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        return c[h:, w:] - c[:-h, w:] - c[h:, :-w] + c[:-h, :-w]
    s1 = box(search.astype(np.float64))
    s2 = box(search.astype(np.float64) ** 2)
    var = np.maximum(s2 - s1 * s1 / (h * w), 1e-6)
    return (num / (np.sqrt(var) * tn)).astype(np.float32)


def _match(B, warped, box, m):
    x0, y0, x1, y1 = box
    tx0, ty0, tx1, ty1 = x0 + m, y0 + m, x1 - m, y1 - m
    if tx1 - tx0 < 40 or ty1 - ty0 < 40:
        return None
    tpl = warped[ty0:ty1, tx0:tx1]
    sx0, sy0 = max(0, tx0 - m), max(0, ty0 - m)
    sx1, sy1 = min(B.shape[1], tx1 + m), min(B.shape[0], ty1 + m)
    search = B[sy0:sy1, sx0:sx1]
    if search.shape[0] < tpl.shape[0] or search.shape[1] < tpl.shape[1] or tpl.std() < 1:
        return None
    res = ncc(search, tpl)
    j = int(res.argmax())
    yy, xx = divmod(j, res.shape[1])
    return float(res[yy, xx]), sx0 + xx - tx0, sy0 + yy - ty0


def refine(png_a, png_b, s, t, box, margin=250, min_score=0.25, max_shift=400):
    """Refine translation t by matching linework of sheet a (warped by s) inside box on sheet b.

    Coarse search at 1/8 resolution over the full margin, then a +-12 px check at 1/4 resolution.
    """
    t = np.array(t, float)
    best = None
    for q, m in ((0.125, margin), (0.25, 12)):
        A, B = _prep(png_a, q), _prep(png_b, q)
        tt = t if best is None else t + np.array(best[1:]) 
        warped = _warp(A, s, tt[0] * q, tt[1] * q, B.shape)
        bx = [int(v * q) for v in box]
        mm = max(3, int(m * q))
        r = _match(B, warped, bx, mm)
        if r is None:
            return t
        score, dx, dy = r
        shift = np.array([dx / q, dy / q]) + (np.array(best[1:]) if best is not None else 0)
        best = (score, shift[0], shift[1])
    score, dx, dy = best
    if score > min_score and np.hypot(dx, dy) < max_shift:
        return t + np.array([dx, dy])
    return t
