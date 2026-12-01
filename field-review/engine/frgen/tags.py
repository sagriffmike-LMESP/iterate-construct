"""Steps 3-4: find room tags (number with a room name printed just above) and door tags."""
import re
from collections import defaultdict

from .util import norm_tag

DEFAULT_ROOM_RE = r"\d[A-Z]{0,2}:[A-Z]{0,2}\d{1,3}[A-Z]?\d?"
STOP = {'PLP', 'NFS', 'ELP', 'TYP', 'DN', 'UP', 'REF', 'SIM', 'CR', 'ZV', 'AL', 'FE', 'EQ', 'CL', 'OPEN',
        'ABOVE', 'BELOW', 'ADO', 'HB', 'FD', 'NIC'}


def isname(t):
    if re.search(r'FLOOR LEVEL|LEGEND|ROOM NUMBER', t, re.I):
        return False
    return any(len(re.sub('[^A-Za-z]', '', w)) >= 2 and not re.search(r'\d', w) and w.upper() not in STOP
               for w in t.split())


def _in_title_block(x0, y0, W, H):
    return x0 > 0.86 * W and y0 > 0.85 * H


def find_room_tags(page, valid_rooms=None, room_re=DEFAULT_ROOM_RE):
    """Return [[room, cx_px, cy_px], ...] for one scanned page.

    A room tag is a horizontal room number with a room name printed just above it.
    valid_rooms (set of normalised numbers from the finish schedule) is preferred; without it the
    room-number regex is used.
    """
    W, H, z = page["W"], page["H"], page.get("z", 2.0)
    spans = page["spans"]
    horiz = [s for s in spans if abs(s[7]) < 0.01 and s[6] > 0]
    pat = re.compile("^" + room_re + "$") if room_re else None
    out = []
    for t, x0, y0, x1, y1, sz, dx, dy in horiz:
        k = norm_tag(t)
        if valid_rooms is not None:
            if k not in valid_rooms:
                continue
        elif not (pat and pat.match(k)):
            continue
        if _in_title_block(x0, y0, W, H):
            continue
        cx = (x0 + x1) / 2
        above = []
        for a in horiz:
            if a[1] == x0 and a[2] == y0:
                continue
            acx = (a[1] + a[3]) / 2
            gap = y0 - a[4]
            if abs(acx - cx) <= 35 and -3 <= gap <= 19:
                above.append((gap, a[0]))
        if not above or min(g for g, _ in above) > 10:
            continue
        if not any(isname(a) for _, a in above):
            continue
        px, py = round(cx * z), round((y0 + y1) / 2 * z)
        if any(r[0] == k and abs(r[1] - px) < 30 and abs(r[2] - py) < 30 for r in out):
            continue
        out.append([k, px, py])
    return out


def find_number_spans(page, valid, room_tags=()):
    """Spans whose text is in `valid` (door ids), excluding the accepted room tags.

    Returns {id: [(x_px, y_px, r_px), ...]}.
    """
    W, H, z = page["W"], page["H"], page.get("z", 2.0)
    taken = [(k, x, y) for k, x, y in room_tags]
    out = defaultdict(list)
    for t, x0, y0, x1, y1, sz, dx, dy in page["spans"]:
        k = norm_tag(t)
        if k not in valid or _in_title_block(x0, y0, W, H):
            continue
        cx, cy = (x0 + x1) / 2 * z, (y0 + y1) / 2 * z
        if any(tk == k and abs(tx - cx) < 30 and abs(ty - cy) < 30 for tk, tx, ty in taken):
            continue
        r = max(28, min(44, round(max(x1 - x0, y1 - y0) * z * 0.5 + 12)))
        if any(abs(ox - cx) < 30 and abs(oy - cy) < 30 for ox, oy, _ in out[k]):
            continue
        out[k].append((round(cx), round(cy), r))
    return out


def all_label_positions(page, labels):
    """Positions of every span whose text is a known room or door number (for drawing links)."""
    z = page.get("z", 2.0)
    W, H = page["W"], page["H"]
    out = defaultdict(list)
    for t, x0, y0, x1, y1, *_ in page["spans"]:
        k = norm_tag(t)
        if k in labels and not _in_title_block(x0, y0, W, H):
            out[k].append(((x0 + x1) / 2 * z, (y0 + y1) / 2 * z))
    return out


def door_room(door_id, rooms):
    """Door 1:03A / 1:03.1 opens into room 1:03."""
    k = re.sub(r"\.\d+$", "", door_id)
    if k in rooms:
        return k
    k2 = re.sub(r"[A-Z]$", "", k)
    return k2 if k2 in rooms else None


def locate_doors(pages, primary_idx, door_ids, room_tags_by_sheet, rooms):
    """Door locations on the primary floor plans. Doors with no tag fall back to their room tag.

    pages: final ordered list; primary_idx: indexes of the primary sheets.
    Returns {door_id: {"locs": [{s,x,y,r}], "fb": "" | "room"}}
    """
    valid = set(door_ids)
    found = defaultdict(list)
    for si in primary_idx:
        spans = find_number_spans(pages[si], valid, room_tags_by_sheet.get(si, []))
        for k, locs in spans.items():
            for x, y, r in locs:
                found[k].append({"s": si, "x": x, "y": y, "r": r})
    out = {}
    for d in door_ids:
        if found.get(d):
            out[d] = {"locs": found[d], "fb": ""}
            continue
        rk = door_room(d, rooms)
        loc = None
        if rk:
            for si in primary_idx:
                for k, x, y in room_tags_by_sheet.get(si, []):
                    if k == rk:
                        loc = {"s": si, "x": x, "y": y, "r": 32}
                        break
                if loc:
                    break
        out[d] = {"locs": [loc] if loc else [], "fb": "room" if loc else ""}
    return out
