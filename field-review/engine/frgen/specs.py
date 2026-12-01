"""Read spec documents (finish schedule, door schedule, hardware groups, sequence tracker, FSR,
review notes) into structured data with the Claude API.

Each document is sent in page chunks as PDF (or as text for xlsx / csv / docx). A forced tool call
returns JSON in a fixed schema; chunk results are merged by key.

Set FR_SPECS_FIXTURE=<dir> to load <dir>/<slot>.json instead of calling the API (tests / demos).
"""
import base64
import csv
import io
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

from .util import norm_tag

DEFAULT_MODEL = "claude-sonnet-5-5"
CHUNK_PAGES = {"rfs": 12, "doors": 12, "hw": 10, "seq": 20, "fsr": 25, "review": 25}

SYSTEM = (
    "You extract data from construction contract documents (architectural specifications, schedules, "
    "field service reports) for a contract administration field review tool. Copy values exactly as "
    "printed: keep codes, room numbers, door numbers, catalogue numbers and abbreviations verbatim. "
    "Never invent rows. Use an empty string for blank cells. If a page has nothing relevant, return "
    "empty lists. Always answer by calling the provided tool."
)

S = {"type": "string"}
LEG = {"type": "array", "items": {"type": "object", "properties": {"code": S, "text": S, "section": S},
                                  "required": ["code", "text"]}}

TOOLS = {
    "rfs": {
        "name": "room_finish_schedule",
        "description": "Rows of a Room Finish Schedule plus its legends.",
        "input_schema": {"type": "object", "properties": {
            "title": {"type": "string", "description": "Section number, title and revision, e.g. '09 06 00 R3 Room Finish Schedule (SI 072.10)'"},
            "issued": S,
            "abbreviations": {**LEG, "description": "Finish code legend: code, meaning, spec section number if given"},
            "remarks": {**LEG, "description": "Remarks legend (R1, R2.1 ...)"},
            "rooms": {"type": "array", "items": {"type": "object", "properties": {
                "num": {"type": "string", "description": "Room number exactly as printed"},
                "name": S, "heading": {"type": "string", "description": "Group heading or note printed above this room's rows, e.g. 'Refer to Drawing A7.1.2 ...'"},
                "page": {"type": "integer", "description": "Page number within this document chunk (1-based)"},
                "floor": S, "floor2": S, "base": S, "base2": S,
                "north": S, "north2": S, "east": S, "east2": S, "south": S, "south2": S, "west": S, "west2": S,
                "remarks": S}, "required": ["num", "name"]}}},
            "required": ["rooms"]}},
    "doors": {
        "name": "door_schedule",
        "description": "Rows of a Door Schedule plus its legends.",
        "input_schema": {"type": "object", "properties": {
            "title": S,
            "abbreviations": LEG, "remarks": LEG,
            "doors": {"type": "array", "items": {"type": "object", "properties": {
                "id": {"type": "string", "description": "Door number exactly as printed"},
                "room": {"type": "string", "description": "Room name the door serves"},
                "width": S, "height": S, "thickness": S,
                "door_type": S, "door_finish": S, "door_style": S, "door_protection": S,
                "frame_type": S, "frame_finish": S, "frame_style": S, "frame_protection": S,
                "fire_rating": S, "hardware_group": S, "remarks": S,
                "auto_operator": {"type": "boolean", "description": "True if the row or remarks call for an automatic door operator (ADO)"}},
                "required": ["id"]}}},
            "required": ["doors"]}},
    "hw": {
        "name": "hardware_groups",
        "description": "Door hardware groups / sets from a hardware specification.",
        "input_schema": {"type": "object", "properties": {
            "title": S,
            "groups": {"type": "array", "items": {"type": "object", "properties": {
                "group": {"type": "string", "description": "Group number exactly as printed, e.g. '015' or '117.1'"},
                "provide": {"type": "string", "description": "The 'Provide each ... with the following' line"},
                "items": {"type": "array", "items": {"type": "object", "properties": {
                    "qty": S, "unit": S, "description": S, "catalogue": S, "finish": S, "manufacturer": S,
                    "electrified": {"type": "boolean"}}, "required": ["description"]}},
                "operation": {"type": "array", "items": S, "description": "Operation / sequence notes"},
                "doors": {"type": "array", "items": S, "description": "Door numbers listed for this group"}},
                "required": ["group"]}}},
            "required": ["groups"]}},
    "seq": {
        "name": "sequence_tracker",
        "description": "Doors with a normal sequence of operation (ILST / commissioning tracker).",
        "input_schema": {"type": "object", "properties": {
            "doors": {"type": "array", "items": {"type": "object", "properties": {
                "id": S, "sequence": {"type": "string", "description": "Normal sequence of operation text"}},
                "required": ["id", "sequence"]}}},
            "required": ["doors"]}},
    "fsr": {
        "name": "field_service_report",
        "description": "Numbered observation items from a field service report (FSR).",
        "input_schema": {"type": "object", "properties": {
            "number": {"type": "string", "description": "Report number, e.g. '94'"},
            "title": S, "issued": S,
            "items": {"type": "array", "items": {"type": "object", "properties": {
                "ref": {"type": "string", "description": "Item number, e.g. '94.01'"},
                "door": {"type": "string", "description": "Door number if the item is about a door, else ''"},
                "room": {"type": "string", "description": "Room number if given, else ''"},
                "kind": {"type": "string", "enum": ["def", "mis", "inc", "dmg", "act", "note"],
                         "description": "def deficiency, mis missing hardware, inc incomplete work, dmg damage, act action item, note"},
                "text": {"type": "string", "description": "Observation, without a 'Door X:' prefix"},
                "action": {"type": "string", "description": "Required action, if stated"}},
                "required": ["ref", "text"]}}},
            "required": ["items"]}},
    "review": {
        "name": "review_notes",
        "description": "Site review notes (e.g. a marked-up schedule or spreadsheet of observations).",
        "input_schema": {"type": "object", "properties": {
            "notes": {"type": "array", "items": {"type": "object", "properties": {
                "door": S, "room": S,
                "kind": {"type": "string", "enum": ["def", "mis", "inc", "dmg", "act", "note"]},
                "text": {"type": "string", "description": "Cleaned-up note"},
                "original": {"type": "string", "description": "Note exactly as written"},
                "cell": {"type": "string", "description": "Where it was found, e.g. 'Main Floor sheet, cell S20' or 'page 3'"}},
                "required": ["text"]}}},
            "required": ["notes"]}},
}

PROMPTS = {
    "rfs": "Extract every room row of this Room Finish Schedule. Each room row has floor, base and four wall (N/E/S/W) finish codes, some with a second line (floor2, base2, north2...). Also extract the finish abbreviation legend (with spec section numbers in brackets if printed) and the remarks legend.",
    "doors": "Extract every door row of this Door Schedule, and its abbreviation and remarks legends.",
    "hw": "Extract every hardware group in these pages: group number, the 'Provide each ... with the following' line, each item (qty, unit, description, catalogue number, finish, manufacturer, electrified true/false), operation notes, and the list of door numbers. If a group starts or ends outside these pages, still return the part shown.",
    "seq": "Extract each door that has a normal sequence of operation, with the sequence text.",
    "fsr": "Extract every numbered observation item in this field service report.",
    "review": "Extract every review note or observation.",
}


class SpecError(Exception):
    pass


# ---------- document -> content chunks ----------

def _pdf_chunks(path, n):
    import fitz
    src = fitz.open(path)
    out = []
    for start in range(0, len(src), n):
        d = fitz.open()
        d.insert_pdf(src, from_page=start, to_page=min(len(src), start + n) - 1)
        out.append(({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                     "data": base64.b64encode(d.tobytes(garbage=3, deflate=True)).decode()}}, start))
    return out


def _xlsx_text(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        buf = io.StringIO()
        w = csv.writer(buf)
        for r_i, row in enumerate(ws.iter_rows(values_only=True), 1):
            if any(v not in (None, "") for v in row):
                w.writerow([f"r{r_i}"] + ["" if v is None else str(v) for v in row])
        parts.append(f"### Sheet: {ws.title}\n{buf.getvalue()}")
    return "\n\n".join(parts)


def _docx_text(path):
    import docx
    d = docx.Document(path)
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


def _text_chunks(text, size=60000):
    return [({"type": "text", "text": text[i:i + size]}, 0) for i in range(0, max(1, len(text)), size)]


def content_chunks(path, slot):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return _pdf_chunks(path, CHUNK_PAGES.get(slot, 15))
    if ext in (".xlsx", ".xlsm"):
        return _text_chunks(_xlsx_text(path))
    if ext == ".docx":
        return _text_chunks(_docx_text(path))
    with open(path, encoding="utf-8", errors="replace") as f:
        return _text_chunks(f.read())


# ---------- API ----------

def _call(client, model, slot, block):
    tool = TOOLS[slot]
    with client.messages.stream(
        model=model, max_tokens=32000, system=SYSTEM,
        tools=[tool], tool_choice={"type": "tool", "name": tool["name"]},
        messages=[{"role": "user", "content": [block, {"type": "text", "text": PROMPTS[slot]}]}],
    ) as stream:
        msg = stream.get_final_message()
    for b in msg.content:
        if getattr(b, "type", "") == "tool_use":
            return b.input
    raise SpecError(f"No structured answer for {slot}")


def extract(slot, paths, api_key=None, model=None, log=None, workers=4):
    """Extract one kind of document from one or more files. Returns merged raw tool output."""
    fx = os.environ.get("FR_SPECS_FIXTURE")
    if fx:
        p = os.path.join(fx, f"{slot}.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        return None
    if not paths:
        return None
    import anthropic
    key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise SpecError("An Anthropic API key is needed to read the spec documents (Settings → Claude API key).")
    client = anthropic.Anthropic(api_key=key, max_retries=4)
    blocks = []
    for p in paths:
        blocks += content_chunks(p, slot)
    log and log(f"{slot}: {len(blocks)} part(s) to read")
    results = [None] * len(blocks)

    def run(i):
        block, page0 = blocks[i]
        r = _call(client, model or DEFAULT_MODEL, slot, block)
        for row in r.get("rooms", []) or []:
            if isinstance(row.get("page"), int):
                row["page"] += page0
        log and log(f"{slot}: part {i + 1} of {len(blocks)} read")
        return i, r

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, r in ex.map(run, range(len(blocks))):
            results[i] = r
    return merge(slot, results)


def _merge_list(rows_lists, key):
    out, order = {}, []
    for rows in rows_lists:
        for r in rows or []:
            k = norm_tag(str(r.get(key, "")))
            if not k:
                continue
            if k not in out:
                order.append(k)
                out[k] = r
            else:  # keep the more complete row
                old = out[k]
                if sum(bool(v) for v in r.values()) > sum(bool(v) for v in old.values()):
                    out[k] = r
    return [out[k] for k in order]


def merge(slot, results):
    results = [r for r in results if r]
    if not results:
        return None
    first = {k: v for k, v in results[0].items() if not isinstance(v, list)}
    for r in results[1:]:
        for k, v in r.items():
            if not isinstance(v, list) and v and not first.get(k):
                first[k] = v
    leg = lambda name: _merge_list([r.get(name) for r in results], "code")
    if slot == "rfs":
        return {**first, "abbreviations": leg("abbreviations"), "remarks": leg("remarks"),
                "rooms": _merge_list([r.get("rooms") for r in results], "num")}
    if slot == "doors":
        return {**first, "abbreviations": leg("abbreviations"), "remarks": leg("remarks"),
                "doors": _merge_list([r.get("doors") for r in results], "id")}
    if slot == "hw":
        groups, order = {}, []
        for r in results:
            for g in r.get("groups") or []:
                k = str(g.get("group", "")).strip()
                if not k:
                    continue
                if k not in groups:
                    groups[k] = {"group": k, "provide": "", "items": [], "operation": [], "doors": []}
                    order.append(k)
                G = groups[k]
                G["provide"] = G["provide"] or g.get("provide", "")
                seen = {json.dumps(i, sort_keys=True) for i in G["items"]}
                for it in g.get("items") or []:
                    if json.dumps(it, sort_keys=True) not in seen:
                        G["items"].append(it)
                for o in g.get("operation") or []:
                    if o not in G["operation"]:
                        G["operation"].append(o)
                for d in g.get("doors") or []:
                    if d not in G["doors"]:
                        G["doors"].append(d)
        return {**first, "groups": [groups[k] for k in order]}
    if slot == "seq":
        return {"doors": _merge_list([r.get("doors") for r in results], "id")}
    if slot == "fsr":
        return {**first, "items": _merge_list([r.get("items") for r in results], "ref")}
    if slot == "review":
        notes = []
        for r in results:
            notes += r.get("notes") or []
        return {"notes": notes}
    return results[0]
