"""Engine tests on the synthetic drawing set (no API calls). Run: pytest -q engine/tests"""
import json
import os
import sys
import time
import zipfile

import numpy as np
import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import make_fixture  # noqa: E402
from frgen import specs  # noqa: E402
from frgen.links import ncc, refine  # noqa: E402
from frgen.pipeline import Jobs  # noqa: E402
from frgen.tags import isname  # noqa: E402


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("fx")
    make_fixture.make_pdf(str(d / "drawings.pdf"))
    make_fixture.make_specs(str(d / "specs"))
    os.environ["FR_SPECS_FIXTURE"] = str(d / "specs")
    jobs = Jobs(str(d / "work"))
    j = jobs.new({"name": "Sample Health Centre", "key": "shc", "job": "9999A"})
    with open(d / "drawings.pdf", "rb") as f:
        j.add_file("drawings", "drawings.pdf", f.read())
    for step in (lambda: j.analyze(j.st["project"]), lambda: j.build()):
        step()
        while j.thread.is_alive():
            time.sleep(0.2)
        assert j.st["state"] != "error", j.st["error"]
    with zipfile.ZipFile(j.path("out", "package.frpkg")) as z:
        data = json.loads(z.read("data.json"))
        names = z.namelist()
    warnings = json.load(open(j.path("out", "warnings.json")))
    return {"job": j, "data": data, "names": names, "warnings": warnings, "dir": d}


def test_sheets_and_primary_order(built):
    s = built["data"]["sheets"]
    assert [x["num"] for x in s[:4]] == ["A2.1A", "A2.1B", "A2.2", "A1.4"]
    assert [x["floor"] for x in s[:4]] == ["Main Floor", "Main Floor", "Second Floor", "Roof"]
    assert all(not x["floor"] for x in s[4:])
    rcp = next(x for x in s if x["num"] == "A3.1A")
    assert rcp["ceil"] and rcp["ser"] == "Reflected ceiling plans"
    assert "SAMPLE HEALTH CENTRE" not in " ".join(x["title"] for x in s)  # project-name line left out
    assert sorted(built["data"]["order_sheets"]) == list(range(len(s)))


def test_room_tags(built):
    by = {x["num"]: x["rooms"] for x in built["data"]["sheets"]}
    assert len(by["A2.1A"]) == 12 and len(by["A2.1B"]) == 8 and len(by["A2.2"]) == 8
    assert len(by["A3.1A"]) == 12 and len(by["A7.1.1"]) == 6 and by["A4.1"] == []
    assert built["warnings"]["roomsWithoutTag"] == []
    # room tags are on the room number, not the rotated door tag
    k, x, y = next(r for r in by["A2.1A"] if r[0] == "1:01")
    assert abs(x - 2 * 510) < 6 and abs(y - 2 * 468) < 12


def test_doors(built):
    d = {x["id"]: x for x in built["data"]["doors"]}
    assert all(x["locs"] for x in d.values())
    assert d["1:03A"]["locs"][0]["s"] == 0 and abs(d["1:03A"]["locs"][0]["x"] - 2995) < 6
    assert d["1:07"]["ado"].startswith("door schedule remark ADO")
    assert d["1:07"]["soo"]
    assert d["1:05"]["hs"] == ["010", "020"]
    assert built["warnings"]["doorInSeveralGroups"] == ["1:05"]
    assert built["warnings"]["doorMissingFromHardware"] == ["1:20"]


def test_links(built):
    s = built["data"]["sheets"]
    idx = {x["num"]: i for i, x in enumerate(s)}
    xf = {(a, b): (sc, tx, ty) for a, b, sc, tx, ty, _ in built["data"]["xf"]}
    sc, tx, ty = xf[(idx["A2.1A"], idx["A3.1A"])]
    assert sc == 1 and abs(tx - 80) <= 3 and abs(ty - 50) <= 3
    sc, tx, ty = xf[(idx["A2.1A"], idx["A7.1.1"])]
    assert sc == 2 and abs(tx + 200) <= 3 and abs(ty + 400) <= 3
    assert (idx["A2.1A"], idx["A2.2"]) not in xf  # different floors never link


def test_seeds(built):
    seeds = {x["src"]: x for x in built["data"]["seeds"]}
    a = seeds["FSR No. 12 - 12.01"]
    assert a["door"] == "1:02" and a["kind"] == "mis" and a["text"] == "Closer not installed."
    assert a["s"] == 0 and a["x"] > 0
    b = seeds["FSR No. 12 - 12.02"]
    assert b["room"] == "1:05" and not b["door"] and b["kind"] == "inc"


def test_package_contents(built):
    n = built["names"]
    assert "manifest.json" in n and "data.json" in n and "index.html" in n
    assert sum(x.startswith("sheets/") for x in n) == len(built["data"]["sheets"])
    html = open(built["job"].path("out", "offline.html"), encoding="utf-8").read()
    assert "window.__EMBED=" in html and "<!--EMBED-->" not in html.split("window.__EMBED=")[0][-200:]
    assert '<meta name="project-key" content="shc">' in html


def test_ncc_matches_bruteforce():
    rng = np.random.default_rng(1)
    S = rng.random((40, 50)).astype(np.float32)
    T = S[10:22, 15:31].copy()
    r = ncc(S, T)
    assert np.unravel_index(r.argmax(), r.shape) == (10, 15)
    assert r.max() == pytest.approx(1.0, abs=1e-3)
    y, x = 3, 7
    w = S[y:y + 12, x:x + 16]
    a, b = w - w.mean(), T - T.mean()
    assert r[y, x] == pytest.approx((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()), abs=1e-3)


def test_refine_recovers_offset(built, tmp_path):
    from PIL import Image
    a = built["job"].path("render", "p1.png")
    A = Image.open(a).convert("L")
    s, tx, ty = 2.0, -1800.0, -900.0
    A.transform(A.size, Image.AFFINE, (1 / s, 0, -tx / s, 0, 1 / s, -ty / s), resample=Image.BILINEAR).save(tmp_path / "b.png")
    r = refine(a, str(tmp_path / "b.png"), s, np.array([tx + 120, ty - 70]), [600, 600, A.width - 600, A.height - 600])
    assert abs(r[0] - tx) <= 4 and abs(r[1] - ty) <= 4


def test_isname():
    assert isname("EXAM ROOM") and isname("CLEAN UTILITY")
    assert not isname("1:03") and not isname("TYP") and not isname("FLOOR LEVEL")


def test_spec_merge_across_chunks():
    r = specs.merge("hw", [
        {"title": "08 71 00", "groups": [{"group": "015", "provide": "Provide each SGL door", "items": [{"description": "HINGE"}], "doors": ["1:01"]}]},
        {"groups": [{"group": "015", "items": [{"description": "HINGE"}, {"description": "CLOSER"}], "doors": ["1:01", "1:02"]}]},
    ])
    g = r["groups"][0]
    assert r["title"] == "08 71 00" and [i["description"] for i in g["items"]] == ["HINGE", "CLOSER"] and g["doors"] == ["1:01", "1:02"]
    rooms = specs.merge("rfs", [{"rooms": [{"num": "1:01", "name": "OFFICE"}]}, {"rooms": [{"num": "1:01", "name": "OFFICE", "floor": "VS1"}, {"num": "1:02", "name": "X"}]}])
    assert [x["num"] for x in rooms["rooms"]] == ["1:01", "1:02"] and rooms["rooms"][0]["floor"] == "VS1"


def test_spec_extract_calls_api_per_chunk(monkeypatch, tmp_path):
    """extract(): PDF split into page chunks, one forced tool call per chunk, results merged, pages offset."""
    import fitz
    pdf = tmp_path / "rfs.pdf"
    d = fitz.open()
    for i in range(30):
        d.new_page().insert_text((72, 72), f"page {i + 1}")
    d.save(pdf)
    seen = []

    def fake_call(client, model, slot, block):
        seen.append(block["type"])
        n = len(seen)
        return {"title": "09 06 00 R3", "rooms": [{"num": f"1:{n:02d}", "name": "ROOM", "page": 2}]}
    monkeypatch.delenv("FR_SPECS_FIXTURE", raising=False)
    monkeypatch.setattr(specs, "_call", fake_call)
    r = specs.extract("rfs", [str(pdf)], api_key="test", workers=1)
    assert seen == ["document"] * 3  # 30 pages / 12 per chunk
    assert [x["num"] for x in r["rooms"]] == ["1:01", "1:02", "1:03"]
    assert [x["page"] for x in r["rooms"]] == [2, 14, 26]
