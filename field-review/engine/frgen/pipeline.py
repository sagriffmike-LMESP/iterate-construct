"""Job orchestration: analyze (scan, render, read specs, find tags) -> review -> build package."""
import json
import os
import shutil
import threading
import traceback
import uuid

from . import specs
from .assemble import build_data, build_review
from .package import write_bundle, write_frpkg, write_offline_html
from .render import classify, render_all, scan_pdf
from .util import now_ms, read_json, slug_key, write_json

SLOTS = {
    "drawings": "Architectural drawings (PDF)",
    "rfs": "Room Finish Schedule",
    "doors": "Door Schedule",
    "hw": "Hardware Groups",
    "seq": "Sequence / ILST tracker",
    "fsr": "Field Service Report",
    "review": "Review notes",
}


class Job:
    def __init__(self, root, jid=None):
        self.id = jid or uuid.uuid4().hex[:12]
        self.dir = os.path.join(root, self.id)
        self.lock = threading.Lock()
        self.thread = None
        st = read_json(self.path("job.json"))
        self.st = st or {"id": self.id, "created": now_ms(), "project": {}, "files": {}, "state": "new",
                         "stage": "", "pct": 0, "log": [], "error": "", "outputs": {}}
        if self.st["state"] in ("analyzing", "building"):   # engine restarted mid-run
            self.st["state"], self.st["error"] = "error", "The engine stopped while this job was running. Run it again."

    def path(self, *p):
        return os.path.join(self.dir, *p)

    def save(self):
        with self.lock:
            write_json(self.path("job.json"), self.st)

    def public(self):
        with self.lock:
            s = dict(self.st)
            s["log"] = s["log"][-200:]
            return s

    def log(self, msg):
        with self.lock:
            self.st["log"].append([now_ms(), msg])
        self.save()

    def stage(self, name, pct=None):
        with self.lock:
            self.st["stage"] = name
            if pct is not None:
                self.st["pct"] = pct
        self.log(name)

    def pct(self, v):
        with self.lock:
            self.st["pct"] = round(v, 1)

    # ---------- inputs ----------
    def add_file(self, slot, name, data: bytes):
        if slot not in SLOTS:
            raise ValueError(f"Unknown slot {slot}")
        name = os.path.basename(name).replace("..", "_") or "file"
        d = self.path("in", slot)
        os.makedirs(d, exist_ok=True)
        if slot == "drawings":      # one drawing set per job
            for f in os.listdir(d):
                os.remove(os.path.join(d, f))
            self.st["files"][slot] = []
        p = os.path.join(d, name)
        with open(p, "wb") as f:
            f.write(data)
        files = [x for x in self.st["files"].get(slot, []) if x["name"] != name]
        files.append({"name": name, "size": len(data)})
        self.st["files"][slot] = files
        self.save()

    def remove_file(self, slot, name):
        p = self.path("in", slot, os.path.basename(name))
        if os.path.exists(p):
            os.remove(p)
        self.st["files"][slot] = [x for x in self.st["files"].get(slot, []) if x["name"] != name]
        self.save()

    def inputs(self, slot):
        return [self.path("in", slot, x["name"]) for x in self.st["files"].get(slot, [])]

    # ---------- runs ----------
    def _run(self, fn, state, *a):
        def wrap():
            try:
                with self.lock:
                    self.st.update(state=state, error="", pct=0)
                self.save()
                fn(*a)
            except Exception as e:  # report to the UI
                traceback.print_exc()
                with self.lock:
                    self.st["state"], self.st["error"] = "error", str(e) or e.__class__.__name__
                self.log("Error: " + (str(e) or e.__class__.__name__))
        if self.thread and self.thread.is_alive():
            raise RuntimeError("This job is already running")
        self.thread = threading.Thread(target=wrap, daemon=True)
        self.thread.start()

    def analyze(self, project, api_key=None, model=None):
        project = dict(project or {})
        project["key"] = (project.get("key") or slug_key(project.get("name", ""))).lower()
        self.st["project"] = project
        self._run(self._analyze, "analyzing", project, api_key, model)

    def _analyze(self, project, api_key, model):
        pdfs = self.inputs("drawings")
        if not pdfs:
            raise ValueError("Add the architectural drawings PDF first.")
        self.stage("Reading the drawing set", 2)
        pages = classify(scan_pdf(pdfs[0]))
        self.log(f"{len(pages)} sheets: " + ", ".join(p["num"] for p in pages[:12]) + (" …" if len(pages) > 12 else ""))
        write_json(self.path("scan.json"), pages)

        # render in the background while the specs are read
        rdir = self.path("render")
        rstate = {"done": 0, "n": len(pages), "err": None}

        def prog(d, n):
            rstate["done"] = d

        def render():
            try:
                render_all(pdfs[0], pages, rdir, progress=prog)
            except Exception as e:
                rstate["err"] = e
        rt = threading.Thread(target=render, daemon=True)
        rt.start()

        raw = {}
        slots = [s for s in ("rfs", "doors", "hw", "seq", "fsr", "review") if self.inputs(s) or os.environ.get("FR_SPECS_FIXTURE")]
        for n, slot in enumerate(slots):
            self.stage(f"Reading {SLOTS[slot]}", 5 + 60 * n / max(1, len(slots)))
            r = specs.extract(slot, self.inputs(slot), api_key=api_key, model=model, log=self.log)
            if r is not None:
                raw[slot] = r
                write_json(self.path("raw", f"{slot}.json"), r, indent=1)
        self.stage("Rendering drawings", 66)
        while rt.is_alive():
            rt.join(1.0)
            self.pct(66 + 30 * rstate["done"] / max(1, rstate["n"]))
        if rstate["err"]:
            raise rstate["err"]
        write_json(self.path("scan.json"), pages)
        review = build_review(raw, pages, project)
        write_json(self.path("review.json"), review)
        self.log(f"Found {len(review['rooms'])} rooms, {len(review['doors'])} doors, {len(review['groups'])} hardware groups, {len(review['seeds'])} report items")
        with self.lock:
            self.st.update(state="review", stage="Ready for review", pct=100)
        self.save()

    def review(self):
        return read_json(self.path("review.json"))

    def save_review(self, review):
        write_json(self.path("review.json"), review)

    def build(self, short=None):
        self._run(self._build, "building", short)

    def _build(self, short):
        review = self.review()
        pages = read_json(self.path("scan.json"))
        if not review or not pages:
            raise ValueError("Analyze the files first.")
        self.stage("Finding room tags, doors and linked drawings", 5)
        images = {p["i"]: self.path("render", f'p{p["i"]}.png') for p in pages}
        data, warnings, pngs = build_data(review, pages, images=images, log=self.log,
                                          progress=lambda d, n: self.pct(5 + 75 * d / max(1, n)))
        write_json(self.path("out", "warnings.json"), warnings, indent=1)
        self.stage("Writing the project package", 82)
        key = data["project"]["key"]
        bundle = write_bundle(data, pngs, self.path("render"), self.path("out", "bundle"), short)
        name = f'{key.upper()} Field Review'
        manifest = write_frpkg(bundle, self.path("out", "package.frpkg"), data)
        self.stage("Writing the offline copy", 92)
        write_offline_html(bundle, self.path("out", "offline.html"), data)
        with self.lock:
            self.st["outputs"] = {"package": "package.frpkg", "offline": "offline.html", "data": "bundle/data.json",
                                  "name": name, "manifest": manifest,
                                  "warnings": {k: len(v) for k, v in warnings.items()}}
            self.st.update(state="done", stage="Package ready", pct=100)
        self.save()

    def save_to(self, folder, stamp):
        """Copy the outputs into a project folder (e.g. the CA field review folder)."""
        if self.st.get("state") != "done":
            raise ValueError("Build the package first.")
        os.makedirs(folder, exist_ok=True)
        key = self.st["project"]["key"].upper()
        job = self.st["project"].get("job") or key
        out = []
        for src, name in (("package.frpkg", f"{job} - {key} - Field Review ({stamp}).frpkg"),
                          ("offline.html", f"{job} - {key} - Field Review - Offline Copy ({stamp}).html")):
            dst = os.path.join(folder, name)
            shutil.copyfile(self.path("out", src), dst)
            out.append(dst)
        return out


class Jobs:
    def __init__(self, root):
        self.root = root
        os.makedirs(root, exist_ok=True)
        self.jobs = {}
        for jid in os.listdir(root):
            if os.path.exists(os.path.join(root, jid, "job.json")):
                self.jobs[jid] = Job(root, jid)

    def new(self, project=None):
        j = Job(self.root)
        os.makedirs(j.dir, exist_ok=True)
        j.st["project"] = project or {}
        j.save()
        self.jobs[j.id] = j
        return j

    def get(self, jid):
        return self.jobs.get(jid)

    def delete(self, jid):
        j = self.jobs.pop(jid, None)
        if j:
            shutil.rmtree(j.dir, ignore_errors=True)

    def list(self):
        return sorted((j.public() for j in self.jobs.values()), key=lambda s: -s["created"])
