import json
import os
import re
import tempfile
import time


def norm_tag(t: str) -> str:
    """Normalise a room/door number as printed on drawings or schedules."""
    t = (t or "").strip().upper()
    t = re.sub(r"\s+", "", t)
    t = t.replace("‐", "-").replace("–", "-").replace("—", "-")
    return t


def write_json(path, obj, indent=None):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d or ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":"))
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def now_ms():
    return int(time.time() * 1000)


def slug_key(name: str) -> str:
    """Short lowercase project key from a project name: 'Boundary Health Centre' -> 'bhc'."""
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name or "") if w.lower() not in {"the", "of", "and"}]
    if not words:
        return "proj"
    if len(words) == 1:
        return words[0][:6].lower()
    return "".join(w[0] for w in words)[:6].lower()
