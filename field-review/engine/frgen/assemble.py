"""Step 6: turn extracted spec data into the editable review payload, then build data.json."""
import re
from collections import Counter
from datetime import datetime

from .links import is_plan_sheet, link_sheets
from .render import level_of
from .tags import all_label_positions, door_room, find_room_tags, locate_doors
from .util import norm_tag, now_ms

KROOM = {"def", "inc", "dmg", "act", "cond"}
KDOOR = {"def", "mis", "act", "note", "cond"}


def _legend(rows, with_section=True):
    out = {}
    for r in rows or []:
        code = str(r.get("code", "")).strip()
        if not code:
            continue
        txt = str(r.get("text", "")).strip()
        sec = str(r.get("section", "") or "").strip()
        if with_section and sec and sec not in txt:
            txt = f"{txt} ({sec})"
        out[code] = txt
    return out


def _date_ms(s):
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return int(datetime.strptime(s.strip(), fmt).timestamp() * 1000)
        except ValueError:
            pass
    return None


def _words(t):
    return set(re.findall(r"[a-z]{3,}", (t or "").lower()))


def _similar(a, b):
    A, B = _words(a), _words(b)
    return len(A & B) / max(1, min(len(A), len(B)))


def build_review(raw, pages, project):
    """raw: {slot: extracted dict or None}. pages: scanned+classified pages. project: {name,key,...}."""
    rfs, dsch, hw, seq, fsr, rev = (raw.get(k) or {} for k in ("rfs", "doors", "hw", "seq", "fsr", "review"))

    rooms, order = {}, []
    for r in rfs.get("rooms", []) if rfs else []:
        k = norm_tag(r.get("num"))
        if not k or k in rooms:
            continue
        g = lambda f: str(r.get(f, "") or "").strip()
        rooms[k] = {"n": g("name"), "h": g("heading"), "p": r.get("page") or 0,
                    "c": [g("floor"), g("floor2"), g("base"), g("base2"), g("north"), g("north2"), g("east"),
                          g("east2"), g("south"), g("south2"), g("west"), g("west2"), g("remarks")]}
        order.append(k)

    groups = {}
    for G in hw.get("groups", []) if hw else []:
        k = str(G.get("group", "")).strip()
        if not k:
            continue
        groups[k] = {"p": G.get("provide", ""),
                     "i": [[str(i.get("qty", "")), str(i.get("unit", "")), str(i.get("description", "")),
                            str(i.get("catalogue", "")), str(i.get("finish", "")), str(i.get("manufacturer", "")),
                            1 if i.get("electrified") else 0] for i in G.get("items", [])],
                     "n": list(G.get("operation", [])),
                     "d": [norm_tag(d) for d in G.get("doors", []) if d]}
    listing = {}
    for k, G in groups.items():
        for d in G["d"]:
            listing.setdefault(d, []).append(k)

    soo = {norm_tag(d.get("id")): d.get("sequence", "") for d in (seq.get("doors", []) if seq else [])}

    doors = []
    seen = set()
    for d in dsch.get("doors", []) if dsch else []:
        k = norm_tag(d.get("id"))
        if not k or k in seen:
            continue
        seen.add(k)
        g = lambda f: str(d.get(f, "") or "").strip()
        doors.append({"id": k, "room": g("room"),
                      "sched": [g("width"), g("height"), g("thickness"), g("door_type"), g("door_finish"),
                                g("door_style"), g("door_protection"), g("frame_type"), g("frame_finish"),
                                g("frame_style"), g("frame_protection"), g("fire_rating")],
                      "shw": g("hardware_group"), "hs": listing.get(k, []), "rm": g("remarks"),
                      "adoSched": bool(d.get("auto_operator")) or bool(re.search(r"\bADO\b", g("remarks"))),
                      "soo": soo.get(k, "")})
    # doors that appear only in the hardware sets
    for k in listing:
        if k not in seen:
            seen.add(k)
            doors.append({"id": k, "room": "", "sched": [""] * 12, "shw": "", "hs": listing[k], "rm": "",
                          "adoSched": False, "soo": soo.get(k, ""), "_onlyHw": True})

    fsr_num = str(fsr.get("number", "") or "").strip() if fsr else ""
    fsr_short = f"FSR No. {fsr_num}" if fsr_num else "FSR"
    at = _date_ms(fsr.get("issued")) if fsr else None
    door_by = {d["id"]: d for d in doors}
    seeds = []
    for it in fsr.get("items", []) if fsr else []:
        ref = str(it.get("ref", "")).strip()
        door = norm_tag(it.get("door", ""))
        room = norm_tag(it.get("room", "")) or (door_room(door, rooms) if door else "") or ""
        kind = it.get("kind") or ("def")
        allowed = KDOOR if door else KROOM
        if kind not in allowed:
            kind = "def"
        text = re.sub(r"^\s*Door\s+[\w:.\-]+\s*[:\-–]\s*", "", str(it.get("text", "")).strip())
        seeds.append({"id": "f" + re.sub(r"[^A-Za-z0-9]", "_", f"{fsr_num}_{ref}"), "door": door, "room": room,
                      "hw": (door_by.get(door) or {}).get("shw", ""), "kind": kind, "text": text,
                      "act": str(it.get("action", "") or ""), "status": "open",
                      "src": f"{fsr_short} - {ref}" if ref else fsr_short, "at": at or now_ms(), "by": "",
                      "rv": []})
    # review notes: attach to the matching FSR item, else add as closed record
    for n_i, n in enumerate(rev.get("notes", []) if rev else []):
        door = norm_tag(n.get("door", ""))
        room = norm_tag(n.get("room", "")) or (door_room(door, rooms) if door else "")
        rv = {"k": n.get("kind") or "def", "t": n.get("text", ""), "c": n.get("cell", ""), "o": n.get("original", "")}
        best = None
        for s in seeds:
            if (door and s["door"] == door) or (not door and room and s["room"] == room and not s["door"]):
                sc = _similar(s["text"], rv["t"])
                if sc >= 0.35 and (best is None or sc > best[0]):
                    best = (sc, s)
        if best:
            best[1]["rv"].append(rv)
        elif door or room:
            kind = rv["k"] if rv["k"] in (KDOOR if door else KROOM) else "def"
            seeds.append({"id": f"rv_{door or room}_{n_i}", "door": door, "room": room or "",
                          "hw": (door_by.get(door) or {}).get("shw", ""), "kind": kind, "text": rv["t"],
                          "act": "", "status": "closed", "closedAt": now_ms(),
                          "src": f"Review notes (not carried into {fsr_short})", "at": now_ms(), "by": "",
                          "rv": [rv]})

    legend = {"abbr": _legend(rfs.get("abbreviations") if rfs else []),
              "rem": _legend(rfs.get("remarks") if rfs else [], with_section=False),
              "door": {"abbr": _legend(dsch.get("abbreviations") if dsch else [], with_section=False),
                       "rem": _legend(dsch.get("remarks") if dsch else [], with_section=False)}}

    proj = {"name": project.get("name", ""), "key": project.get("key", ""),
            "fsrShort": project.get("fsrShort") or fsr_short,
            "seqName": project.get("seqName") or "ILST",
            "seqSource": project.get("seqSource") or ("Sequence tracker" if seq else ""),
            "rfsLabel": project.get("rfsLabel") or (rfs.get("title") if rfs else "") or "Room Finish Schedule",
            "doorSchedLabel": project.get("doorSchedLabel") or (dsch.get("title") if dsch else "") or "Door Schedule"}
    src = {"drawings": project.get("drawingsLabel", "Architectural drawings"),
           "rfs": " ".join(x for x in [(rfs or {}).get("title", ""), (rfs or {}).get("issued", "")] if x),
           "fsr": " ".join(x for x in [(fsr or {}).get("title", "") or fsr_short, (fsr or {}).get("issued", "")] if x) if fsr else "",
           "review": " · ".join(x for x in [(dsch or {}).get("title", ""), (hw or {}).get("title", ""),
                                             "Sequence tracker" if seq else ""] if x)}
    sheets = [{"i": p["i"], "num": p["num"], "title": p["title"], "ser": p["ser"], "floor": p["floor"],
               "part": p["part"], "ceil": p["ceil"], "include": True} for p in pages]
    return {"project": proj, "src": src, "sheets": sheets, "rooms": rooms, "order": order, "legend": legend,
            "doors": doors, "groups": groups, "seeds": seeds}


def _primary_sort_key(p):
    lv = level_of(p["title"])
    if lv is None:
        lv = 5
    if p["floor"] == "Roof":
        lv = 9
    elif p["floor"] == "Crawlspace":
        lv = 0
    return (lv, p["num"])


def build_data(review, pages, images=None, log=None, progress=None):
    """Build the viewer's data.json. pages: scanned pages (with spans, w/h/z). images: {pdf_index: png}.

    Returns (data, warnings, pngs) where pngs maps final sheet index -> pdf page index.
    """
    by_i = {p["i"]: p for p in pages}
    meta = [s for s in review["sheets"] if s.get("include", True)]
    for s in meta:  # apply edits from the review grid
        p = by_i[s["i"]]
        p.update(num=s["num"], title=s["title"], ser=s["ser"], floor=s.get("floor", ""), part=s.get("part", ""),
                 ceil=bool(s.get("ceil")))
    sel = [by_i[s["i"]] for s in meta]
    prim = sorted([p for p in sel if p["floor"]], key=_primary_sort_key)
    rest = [p for p in sel if not p["floor"]]
    final = prim + rest
    pos = {p["i"]: n for n, p in enumerate(final)}
    order_sheets = [pos[p["i"]] for p in sorted(sel, key=lambda p: p["i"])]
    primary_idx = list(range(len(prim)))

    rooms = review["rooms"]
    valid = set(rooms) if rooms else None
    room_tags = {}
    for n, p in enumerate(final):
        room_tags[n] = find_room_tags(p, valid)
    log and log(f"Room tags: {sum(len(v) for v in room_tags.values())} on {sum(1 for v in room_tags.values() if v)} sheets")

    door_ids = [d["id"] for d in review["doors"]]
    labels = set(rooms) | set(door_ids)
    labels_by_sheet = {n: all_label_positions(p, labels) for n, p in enumerate(final)}
    plan_idx = [n for n, p in enumerate(final) if is_plan_sheet(p) and len(labels_by_sheet[n]) >= 5]
    imgs = {pos[i]: path for i, path in (images or {}).items() if i in pos}
    xf = link_sheets(final, labels_by_sheet, plan_idx, images=imgs, progress=progress)
    log and log(f"Linked drawings: {len(xf)} links among {len(plan_idx)} plan sheets")

    locs = locate_doors(final, primary_idx, door_ids, room_tags, rooms)

    # hardware: groups shown, auto operator
    groups = review["groups"]
    doors = []
    for d in review["doors"]:
        hs = list(d.get("hs") or [])
        g = list(dict.fromkeys(hs + ([d["shw"]] if d.get("shw") else [])))
        ado = []
        if d.get("adoSched"):
            ado.append("door schedule remark ADO")
        for k in g:
            G = groups.get(k)
            if G and any(re.search(r"OPERATOR|ACTUATOR", it[2], re.I) for it in G["i"]):
                ado.append(f"hardware group {k}")
        L = locs.get(d["id"], {"locs": [], "fb": ""})
        doors.append({"id": d["id"], "room": d.get("room", ""), "sched": d["sched"], "shw": d.get("shw", ""),
                      "g": g, "ado": "; ".join(ado), "rm": d.get("rm", ""), "locs": L["locs"],
                      "soo": d.get("soo", ""), "hs": hs, "fb": L["fb"]})

    door_by = {d["id"]: d for d in doors}
    room_first = {}
    for n in primary_idx + [i for i in range(len(final)) if i not in primary_idx]:
        for k, x, y in room_tags[n]:
            room_first.setdefault(k, (n, x, y))
    seeds, dropped = [], []
    for s in review["seeds"]:
        s = {k: v for k, v in s.items() if not k.startswith("_")}
        if s.get("door") and door_by.get(s["door"], {}).get("locs"):
            l = door_by[s["door"]]["locs"][0]
            s.update(s=l["s"], x=l["x"], y=l["y"])
        elif s.get("room") and s["room"] in room_first:
            n, x, y = room_first[s["room"]]
            s.update(s=n, x=x, y=y)
        elif s.get("door") or s.get("room"):
            s.update(s=-1, x=0, y=0)
        else:
            dropped.append(s.get("src") or s.get("id"))
            continue
        seeds.append(s)

    sheets_out = []
    for n, p in enumerate(final):
        sheets_out.append({"num": p["num"], "floor": p["floor"], "part": p["part"], "w": p["w"], "h": p["h"],
                           "img": f'sheets/{p["num"]}.png', "rooms": room_tags[n], "title": p["title"],
                           "ser": p["ser"], "ceil": p["ceil"]})

    tagged = {k for v in room_tags.values() for k, _, _ in v}
    warnings = {
        "roomsWithoutTag": [k for k in review["order"] if k not in tagged],
        "doorsNotOnPlans": [d["id"] for d in doors if not d["locs"]],
        "doorsOnRoomTag": [d["id"] for d in doors if d["fb"] == "room"],
        "hardwareMismatch": [d["id"] for d in doors if d["shw"] and d["hs"] and d["shw"] not in d["hs"]],
        "doorInSeveralGroups": [d["id"] for d in doors if len(d["hs"]) > 1],
        "doorMissingFromHardware": [d["id"] for d in doors if d["shw"] and not d["hs"]],
        "doorMissingFromSchedule": [d["id"] for d in review["doors"] if d.get("_onlyHw")],
        "itemsWithoutLocation": dropped,
        "duplicateTags": [k for k, c in Counter(k for v in room_tags.values() for k, _, _ in v).items() if c > 6],
    }
    data = {"sheets": sheets_out, "rooms": rooms, "order": review["order"], "legend": review["legend"],
            "doors": doors, "groups": groups, "seeds": seeds, "src": review["src"], "xf": xf,
            "order_sheets": order_sheets, "project": review["project"]}
    pngs = {n: p["i"] for n, p in enumerate(final)}
    return data, warnings, pngs
