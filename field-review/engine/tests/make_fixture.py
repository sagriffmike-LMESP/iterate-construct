"""Build a small synthetic drawing set + spec fixtures that look like a real IFC set.

python tests/make_fixture.py <out_dir>
"""
import json
import os
import sys

import fitz

W, H = 3456, 2592
PROJECT = "SAMPLE HEALTH CENTRE"


def title_block(pg, num, title):
    pg.draw_rect(fitz.Rect(W * 0.87, H * 0.89, W - 40, H - 40), color=(0, 0, 0), width=2)
    pg.insert_text((W * 0.875, H * 0.905), "LM ARCHITECTURAL GROUP", fontsize=12)
    pg.insert_text((W * 0.875, H * 0.935), PROJECT, fontsize=22)
    pg.insert_text((W * 0.875, H * 0.955), title, fontsize=22)
    pg.insert_text((W * 0.93, H * 0.985), num, fontsize=31)


def rooms_grid(prefix, n, cols, x0=300, y0=300, w=420, h=320):
    out = []
    names = ["OFFICE", "STORAGE", "EXAM ROOM", "WASHROOM", "CLEAN UTILITY", "SOILED UTILITY", "CORRIDOR",
             "WAITING", "STAFF ROOM", "JANITOR", "MEETING ROOM", "RECEPTION"]
    for i in range(n):
        r, c = divmod(i, cols)
        num = f"{prefix}:{i + 1:02d}"
        out.append((num, names[i % len(names)], x0 + c * w, y0 + r * h, w, h))
    return out


def draw_plan(pg, rooms, xf=lambda x, y: (x, y), s=1.0, doors=True, room_tags=True):
    for num, name, x, y, w, h in rooms:
        a, b = xf(x, y), xf(x + w, y + h)
        pg.draw_rect(fitz.Rect(*a, *b), color=(0, 0, 0), width=3 * s)
        # inner wall detail so linework matching has something to grab
        c1, c2 = xf(x + 20, y + 20), xf(x + 60, y + 50)
        pg.draw_rect(fitz.Rect(*c1, *c2), color=(0.3, 0.3, 0.3), width=1 * s)
        cx, cy = x + w / 2, y + h / 2
        if room_tags:
            fs_n, fs_k = 8 * s, 9 * s
            tw = fitz.get_text_length(name, fontsize=fs_n)
            p = xf(cx, cy - 4)
            pg.insert_text((p[0] - tw / 2, p[1]), name, fontsize=fs_n)
            kw = fitz.get_text_length(num, fontsize=fs_k)
            p = xf(cx, cy + 8)
            pg.insert_text((p[0] - kw / 2, p[1]), num, fontsize=fs_k)
        if doors:
            # door on the bottom wall, tag rotated next to it
            dx, dy = xf(x + 80, y + h - 30)
            pg.draw_circle(fitz.Point(dx + 4 * s, dy - 12 * s), 14 * s, color=(0, 0, 0), width=0.8 * s)
            pg.insert_text((dx, dy), num, fontsize=7 * s, rotate=90)


def make_pdf(path):
    doc = fitz.open()
    main_a = rooms_grid("1", 12, 4)
    main_b = [(f"1:{int(r[0][2:]) + 12:02d}", r[1], r[2], r[3], r[4], r[5]) for r in rooms_grid("1", 8, 4)]
    second = rooms_grid("2", 8, 4)

    def page(num, title):
        pg = doc.new_page(width=W, height=H)
        title_block(pg, num, title)
        pg.insert_text((200, 2300), "SCALE 1:100", fontsize=10)
        return pg

    page("A0.1", "LIFE SAFETY PLAN - MAIN FLOOR")
    pg = page("A2.1A", "MAIN FLOOR PLAN - PART A")
    draw_plan(pg, main_a)
    # a corridor door with suffix A and one door with no tag (falls back to room tag)
    pg.insert_text((1500, 1400), "1:03A", fontsize=7, rotate=90)
    pg = page("A2.1B", "MAIN FLOOR PLAN - PART B")
    draw_plan(pg, main_b)
    pg = page("A2.2", "SECOND FLOOR PLAN")
    draw_plan(pg, second)
    pg = page("A3.1A", "MAIN FLOOR REFLECTED CEILING PLAN - PART A")
    draw_plan(pg, main_a, xf=lambda x, y: (x + 40, y + 25), doors=False)
    pg = page("A4.1", "BUILDING ELEVATIONS")
    pg.draw_rect(fitz.Rect(300, 600, 3000, 1400), color=(0, 0, 0), width=3)
    pg = page("A7.1.1", "ENLARGED PLAN - MAIN FLOOR EXAM ROOMS")
    sub = main_a[:6]
    draw_plan(pg, sub, xf=lambda x, y: (2 * (x - 300) + 500, 2 * (y - 300) + 400), s=2.0)
    page("A1.4", "ROOF PLAN")
    doc.save(path)


def make_specs(d):
    os.makedirs(d, exist_ok=True)
    rooms = [(f"1:{i:02d}") for i in range(1, 21)] + [f"2:{i:02d}" for i in range(1, 9)]
    names = ["OFFICE", "STORAGE", "EXAM ROOM", "WASHROOM", "CLEAN UTILITY", "SOILED UTILITY", "CORRIDOR",
             "WAITING", "STAFF ROOM", "JANITOR", "MEETING ROOM", "RECEPTION"]
    rfs = {"title": "09 06 00 R2 Room Finish Schedule (SI 012)", "issued": "May 6, 2026",
           "abbreviations": [{"code": "VS1", "text": "Vinyl Sheet", "section": "09 65 16"},
                             {"code": "SC", "text": "Self-Cove Base", "section": "09 65 00"},
                             {"code": "P1", "text": "Paint", "section": "09 91 00"},
                             {"code": "GB", "text": "Gypsum Board", "section": "09 21 16"}],
           "remarks": [{"code": "R1", "text": "RV to height indicated AFF."}],
           "rooms": [{"num": k, "name": names[(int(k[2:]) - 1) % 12], "heading": "", "page": 1, "floor": "VS1",
                      "base": "SC", "north": "GB", "north2": "P1", "east": "GB", "east2": "P1", "south": "GB",
                      "south2": "P1", "west": "GB", "west2": "P1", "remarks": "R1-1300" if k == "1:04" else ""}
                     for k in rooms]}
    doors = {"title": "08 06 10 Door Schedule", "abbreviations": [{"code": "HM", "text": "Hollow Metal"}],
             "remarks": [{"code": "ADO", "text": "Automatic Door Operator"}],
             "doors": [{"id": k, "room": names[(int(k[2:]) - 1) % 12], "width": "900", "height": "2150",
                        "thickness": "45", "door_type": "HM", "door_finish": "P", "door_style": "1",
                        "frame_type": "HM", "frame_finish": "P", "frame_style": "1", "fire_rating": "",
                        "hardware_group": "010" if int(k[2:]) % 2 else "020",
                        "remarks": "ADO" if k == "1:07" else "", "auto_operator": k == "1:07"}
                       for k in rooms] + [{"id": "1:03A", "room": "EXAM ROOM", "hardware_group": "020"}]}
    odd = [k for k in rooms if int(k[2:]) % 2]
    even = [k for k in rooms if not int(k[2:]) % 2] + ["1:03A"]
    hw = {"title": "08 71 00 Hardware Groups", "groups": [
        {"group": "010", "provide": "Provide each SGL door(s) with the following:",
         "items": [{"qty": "3", "unit": "EA", "description": "HINGE", "catalogue": "5BB1 114X101", "finish": "652", "manufacturer": "IVE", "electrified": False},
                   {"qty": "1", "unit": "EA", "description": "AUTO OPERATOR", "catalogue": "9531", "finish": "689", "manufacturer": "LCN", "electrified": True}],
         "operation": ["Push actuator opens door."], "doors": odd},
        {"group": "020", "provide": "Provide each SGL door(s) with the following:",
         "items": [{"qty": "3", "unit": "EA", "description": "HINGE", "catalogue": "5BB1 114X101", "finish": "652", "manufacturer": "IVE", "electrified": False},
                   {"qty": "1", "unit": "EA", "description": "CLOSER", "catalogue": "4040XP", "finish": "689", "manufacturer": "LCN", "electrified": False}],
         "operation": [], "doors": [d for d in even if d != "1:20"] + ["1:05"]}]}
    seq = {"doors": [{"id": "1:07", "sequence": "Valid credential at card reader retracts latch."}]}
    fsr = {"number": "12", "title": "FSR No. 12 - Door Hardware", "issued": "2026-11-30",
           "items": [{"ref": "12.01", "door": "1:02", "room": "", "kind": "mis", "text": "Door 1:02: Closer not installed.", "action": "Install closer."},
                     {"ref": "12.02", "door": "", "room": "1:05", "kind": "inc", "text": "Base not installed on north wall.", "action": ""}]}
    for k, v in dict(rfs=rfs, doors=doors, hw=hw, seq=seq, fsr=fsr).items():
        with open(os.path.join(d, f"{k}.json"), "w") as f:
            json.dump(v, f, indent=1)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "fixture"
    os.makedirs(out, exist_ok=True)
    make_pdf(os.path.join(out, "drawings.pdf"))
    make_specs(os.path.join(out, "specs"))
    print("ok", out)
