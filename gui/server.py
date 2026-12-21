#!/usr/bin/env python3
"""
Browser GUI for the ThreadPool Library (Group 18).

Python is used only as a small helper: it serves gui/index.html and forwards
requests to the C back end build/gui_engine (which runs a real thread pool
from src/threadpool.c) through a pipe, one command per line. It can also run
the existing C programs (demos, tests, benchmark) and return their output.

    make gui            # build everything and open http://127.0.0.1:8090
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUI_DIR = os.path.join(ROOT, "gui")
BUILD = os.path.join(ROOT, "build")
ENGINE = os.path.join(BUILD, "gui_engine")

# Only these fixed commands can be started from the GUI.
PROGRAMS = {
    "demo_basic": [os.path.join(BUILD, "demo_basic")],
    "demo_dynamic": [os.path.join(BUILD, "demo_dynamic")],
    "tests": [os.path.join(BUILD, "tests")],
    "benchmark_cpu_tiny": [os.path.join(BUILD, "benchmark"), "cpu_tiny", "--repeats", "1",
                           "--csv", os.path.join(BUILD, "gui_benchmark.csv")],
    "benchmark_cpu_heavy": [os.path.join(BUILD, "benchmark"), "cpu_heavy", "--repeats", "1",
                            "--csv", os.path.join(BUILD, "gui_benchmark.csv")],
}


class Engine:
    """One long-running C back end, driven over its stdin/stdout pipes."""

    def __init__(self) -> None:
        if not os.path.exists(ENGINE):
            raise SystemExit("build/gui_engine not found - run 'make gui' first.")
        self.proc = subprocess.Popen([ENGINE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, bufsize=1)
        self.lock = threading.Lock()

    def call(self, command: str) -> dict:
        with self.lock:
            self.proc.stdin.write(command + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        if not line:
            return {"ok": False, "error": "engine stopped"}
        return json.loads(line)

    def close(self) -> None:
        try:
            self.proc.stdin.write("quit\n")
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


def _int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def make_handler(engine: Engine):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            return

        def _json(self, data: dict, status: int = 200) -> None:
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            n = _int(self.headers.get("Content-Length"), 0)
            if n <= 0:
                return {}
            try:
                return json.loads(self.rfile.read(n))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return {}

        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                with open(os.path.join(GUI_DIR, "index.html"), "rb") as f:
                    page = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
            elif self.path == "/api/stats":
                self._json(engine.call("stats"))
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self) -> None:
            b = self._body()
            if self.path == "/api/create":
                cap = _int(b.get("capacity"), 16)
                if b.get("mode") == "dynamic":
                    cmd = f"create dynamic {_int(b.get('min'), 2)} {_int(b.get('max'), 8)} {cap}"
                else:
                    cmd = f"create fixed {_int(b.get('threads'), 4)} {cap}"
                self._json(engine.call(cmd))
            elif self.path == "/api/submit":
                kind = "cpu" if b.get("kind") == "cpu" else "io"
                verb = "submit" if b.get("blocking", True) else "trysubmit"
                self._json(engine.call(f"{verb} {_int(b.get('count'), 20)} {_int(b.get('ms'), 100)} {kind}"))
            elif self.path == "/api/destroy":
                self._json(engine.call(f"destroy {1 if b.get('finish', True) else 0}"))
            elif self.path == "/api/run":
                cmd = PROGRAMS.get(b.get("program"))
                if not cmd:
                    self._json({"error": "unknown program"}, 400)
                    return
                try:
                    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=180)
                    out = r.stdout + (("\n" + r.stderr) if r.stderr else "")
                    self._json({"command": " ".join(os.path.relpath(c, ROOT) if c.startswith(ROOT) else c for c in cmd),
                                "exit_code": r.returncode, "output": out})
                except subprocess.TimeoutExpired:
                    self._json({"command": cmd[0], "exit_code": -1, "output": "Timed out after 180 s"})
            else:
                self._json({"error": "not found"}, 404)

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="ThreadPool Library browser GUI")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    engine = Engine()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(engine))
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"ThreadPool GUI running at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping GUI.")
    finally:
        server.server_close()
        engine.close()


if __name__ == "__main__":
    main()
