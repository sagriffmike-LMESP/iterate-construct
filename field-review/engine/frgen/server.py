"""Local HTTP API for the Builder UI. Binds to 127.0.0.1 only and requires a per-run token."""
import json
import os
import re
import secrets
import sys
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from .pipeline import SLOTS, Jobs

MAX_UPLOAD = 1024 * 1024 * 1024  # 1 GB


def make_handler(jobs: Jobs, token: str):
    class H(BaseHTTPRequestHandler):
        server_version = "frgen/" + __version__
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *a):
            if os.environ.get("FR_DEBUG"):
                sys.stderr.write("%s\n" % (fmt % a))

        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-FR-Token")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")

        def _send(self, code, body=b"", ctype="application/json", extra=None):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self._cors()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _file(self, path, ctype, name=None):
            if not os.path.exists(path):
                return self._send(404, {"error": "not found"})
            size = os.path.getsize(path)
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            if name:
                self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.end_headers()
            with open(path, "rb") as f:
                while True:
                    b = f.read(1 << 20)
                    if not b:
                        break
                    self.wfile.write(b)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_UPLOAD:
                raise ValueError("File too large")
            return self.rfile.read(n) if n else b""

        def _json(self):
            b = self._body()
            return json.loads(b) if b else {}

        def _auth(self, q):
            t = self.headers.get("X-FR-Token") or (q.get("t") or [""])[0]
            return secrets.compare_digest(t, token)

        def do_OPTIONS(self):
            self._send(204)

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_PUT(self):
            self._route("PUT")

        def do_DELETE(self):
            self._route("DELETE")

        def _route(self, method):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
            try:
                if parts == ["api", "health"]:
                    return self._send(200, {"ok": True, "version": __version__, "slots": SLOTS})
                if not self._auth(q):
                    if method in ("PUT", "POST"):
                        self._body()
                    return self._send(401, {"error": "unauthorised"})
                if parts[:2] != ["api", "jobs"]:
                    return self._send(404, {"error": "not found"})
                if len(parts) == 2:
                    if method == "GET":
                        return self._send(200, jobs.list())
                    if method == "POST":
                        j = jobs.new(self._json().get("project"))
                        return self._send(200, j.public())
                j = jobs.get(parts[2])
                if not j:
                    if method in ("PUT", "POST"):
                        self._body()
                    return self._send(404, {"error": "no such job"})
                rest = parts[3:]
                if not rest:
                    if method == "GET":
                        return self._send(200, j.public())
                    if method == "DELETE":
                        jobs.delete(j.id)
                        return self._send(200, {"ok": True})
                    if method == "PUT":
                        j.st["project"].update(self._json().get("project") or {})
                        j.save()
                        return self._send(200, j.public())
                if rest[0] == "files" and len(rest) >= 2:
                    if method == "PUT":
                        name = (q.get("name") or ["file"])[0]
                        j.add_file(rest[1], name, self._body())
                        return self._send(200, j.public())
                    if method == "DELETE" and len(rest) == 3:
                        j.remove_file(rest[1], rest[2])
                        return self._send(200, j.public())
                if rest == ["analyze"] and method == "POST":
                    b = self._json()
                    j.analyze(b.get("project") or j.st.get("project"), b.get("apiKey"), b.get("model"))
                    return self._send(202, j.public())
                if rest == ["review"]:
                    if method == "GET":
                        r = j.review()
                        return self._send(200 if r else 404, r or {"error": "not analyzed yet"})
                    if method == "PUT":
                        j.save_review(self._json())
                        return self._send(200, {"ok": True})
                if rest == ["build"] and method == "POST":
                    j.build(self._json().get("short"))
                    return self._send(202, j.public())
                if rest == ["warnings"]:
                    p = j.path("out", "warnings.json")
                    return self._file(p, "application/json")
                if rest[0] == "sheet" and len(rest) == 2:
                    m = re.match(r"^(\d+)\.png$", rest[1])
                    if m:
                        return self._file(j.path("render", f"p{m.group(1)}.png"), "image/png")
                if rest[0] == "out" and len(rest) >= 2:
                    rel = os.path.normpath(os.path.join(*rest[1:]))
                    if rel.startswith("..") or os.path.isabs(rel):
                        return self._send(400, {"error": "bad path"})
                    ct = {".json": "application/json", ".html": "text/html; charset=utf-8", ".png": "image/png",
                          ".frpkg": "application/zip"}.get(os.path.splitext(rel)[1], "application/octet-stream")
                    return self._file(j.path("out", rel), ct)
                if rest == ["save-to"] and method == "POST":
                    b = self._json()
                    out = j.save_to(b["folder"], b.get("stamp") or date.today().isoformat())
                    return self._send(200, {"saved": out})
                return self._send(404, {"error": "not found"})
            except (ValueError, RuntimeError, KeyError) as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:  # pragma: no cover
                return self._send(500, {"error": str(e)})

    return H


def serve(workdir, port=0, token=None, announce=True):
    token = token or secrets.token_urlsafe(18)
    jobs = Jobs(workdir)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(jobs, token))
    httpd.daemon_threads = True
    if announce:  # the desktop app reads this line from stdout
        print(json.dumps({"frgen": "ready", "port": httpd.server_address[1], "token": token, "version": __version__}), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return httpd
