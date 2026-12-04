"""Line up a revised drawing sheet with its previous revision.

Returns [s, tx, ty] so that a point (x, y) on the old sheet maps to (s*x+tx, s*y+ty) on the new one,
in full-resolution sheet pixels, plus a confidence score (normalised cross-correlation peak).
Sheets of the same number are normally reissued at the same size and scale, so s is 1 unless the
sheet size changed; translation comes from FFT phase correlation of the inverted linework.
"""
import numpy as np
from PIL import Image, ImageFilter

def _prep(img, f):
    g = img.convert('L')
    g = g.resize((max(1, g.width // f), max(1, g.height // f)), Image.BILINEAR)
    g = g.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.5))
    a = 255.0 - np.asarray(g, dtype=np.float32)       # linework becomes bright
    a -= a.mean()
    return a

def _phase(a, b):
    h = max(a.shape[0], b.shape[0]); w = max(a.shape[1], b.shape[1])
    A = np.zeros((h, w), np.float32); B = np.zeros((h, w), np.float32)
    A[:a.shape[0], :a.shape[1]] = a; B[:b.shape[0], :b.shape[1]] = b
    win = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    FA = np.fft.rfft2(A * win); FB = np.fft.rfft2(B * win)
    R = FB * np.conj(FA); R /= np.abs(R) + 1e-6
    r = np.fft.irfft2(R, s=(h, w))
    iy, ix = np.unravel_index(np.argmax(r), r.shape)
    peak = float(r[iy, ix]) / (float(np.abs(r).mean()) * r.size ** 0.5 + 1e-9)
    if iy > h // 2: iy -= h
    if ix > w // 2: ix -= w
    return ix, iy, peak

def align(old_path, new_path, factor=4):
    old = Image.open(old_path); new = Image.open(new_path)
    s = 1.0
    if abs(new.width / old.width - 1) > 0.01:          # sheet size changed: scale by width
        s = new.width / old.width
        old = old.resize((new.width, round(old.height * s)), Image.BILINEAR)
    a = _prep(old, factor); b = _prep(new, factor)
    dx, dy, peak = _phase(a, b)
    # refine at double resolution in a window around the coarse result
    f2 = max(1, factor // 2)
    a2 = _prep(old, f2); b2 = _prep(new, f2)
    dx2, dy2, _ = _phase(a2, np.roll(np.roll(b2, -dy * factor // f2, 0), -dx * factor // f2, 1))
    tx = dx * factor + dx2 * f2; ty = dy * factor + dy2 * f2
    return [round(s, 4), int(tx), int(ty)], round(peak, 2)

if __name__ == '__main__':
    import sys, json
    print(json.dumps(align(sys.argv[1], sys.argv[2])))
