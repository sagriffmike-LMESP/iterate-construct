"""Command line: `frgen serve` (for the desktop app) or `frgen build` (headless, one shot)."""
import argparse
import multiprocessing
import os
import sys
import time


def default_workdir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "FieldReview", "jobs")


def main(argv=None):
    multiprocessing.freeze_support()
    ap = argparse.ArgumentParser(prog="frgen", description="Field Review generator engine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the local API used by the Field Review desktop app")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--token")
    s.add_argument("--workdir", default=default_workdir())
    s.add_argument("--exit-on-stdin-eof", action="store_true",
                   help="stop when the parent app closes our stdin (desktop sidecar)")
    b = sub.add_parser("build", help="build a package from files in one go")
    b.add_argument("--name", required=True, help="project name, e.g. 'Boundary Health Centre'")
    b.add_argument("--key", help="short project key, e.g. bhc")
    b.add_argument("--job", help="job number, used in file names")
    b.add_argument("--drawings", required=True)
    for slot in ("rfs", "doors", "hw", "seq", "fsr", "review"):
        b.add_argument("--" + slot, nargs="*", default=[])
    b.add_argument("--api-key")
    b.add_argument("--model")
    b.add_argument("--out", default=".")
    b.add_argument("--workdir", default=default_workdir())
    a = ap.parse_args(argv)

    if a.cmd == "serve":
        from .server import serve
        if a.exit_on_stdin_eof:
            import threading

            def watch():
                try:
                    while sys.stdin.read(1024):
                        pass
                except Exception:
                    pass
                os._exit(0)
            threading.Thread(target=watch, daemon=True).start()
        serve(a.workdir, a.port, a.token)
        return 0

    from .pipeline import Jobs
    jobs = Jobs(a.workdir)
    j = jobs.new({"name": a.name, "key": a.key, "job": a.job})
    for slot in ("drawings", "rfs", "doors", "hw", "seq", "fsr", "review"):
        paths = [a.drawings] if slot == "drawings" else getattr(a, slot)
        for p in paths:
            with open(p, "rb") as f:
                j.add_file(slot, os.path.basename(p), f.read())

    seen = [0]

    def wait():
        while j.thread and j.thread.is_alive():
            time.sleep(0.5)
            log = j.st["log"]
            for t, m in log[seen[0]:]:
                print(f'[{j.st["pct"]:5.1f}%] {m}', flush=True)
            seen[0] = len(log)
        for t, m in j.st["log"][seen[0]:]:
            print(f'[{j.st["pct"]:5.1f}%] {m}', flush=True)
        seen[0] = len(j.st["log"])
        if j.st["state"] == "error":
            print("ERROR:", j.st["error"], file=sys.stderr)
            sys.exit(1)

    j.analyze(j.st["project"], a.api_key, a.model)
    wait()
    j.build()
    wait()
    out = j.save_to(a.out, time.strftime("%Y-%m-%d"))
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
