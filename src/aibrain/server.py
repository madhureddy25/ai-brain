"""The control panel and the door for the VS Code bridge. Only this computer can reach it (127.0.0.1).

Two different codes: the panel's code can stop and answer questions; the bridge's code can only ask for actions. So an
AI that somehow got hold of the bridge's code still cannot say yes to itself.
"""
from __future__ import annotations

import hmac
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import client
from .brain import Agent, Brain
from .questions import plain
from .util import atomic_write, canon

PAGE = (Path(__file__).parent / "panel.html").read_bytes()
KINDS = {"act": lambda d: f"{d['agent']}: {d['tool']} {d['what']}" + (f" (approved by {d['by']})" if d.get("by") not in ("rules", None) else ""),
         "blocked": lambda d: f"Blocked. {d['agent']}: {d['tool']} {d['what']}",
         "asked": lambda d: f"Asked a person. {d['agent']}: {d['tool']} {d['what']}",
         "answered": lambda d: f"{'Yes' if d['yes'] else 'No'}, from {d['by']}",
         "trap": lambda d: f"{d['agent']} opened a trap file: {d['path']}",
         "flood": lambda d: f"{d['agent']} asked too many questions and was ended",
         "stop": lambda d: f"STOP ({d['level']}) by {d['who']}: {d['why']}",
         "restart": lambda d: "Restarted with two keys",
         "problem": lambda d: f"The old log was damaged: {d['what']}",
         "wrong": lambda d: f"You said this was wrong: {d['tool']} {d['what']}",
         "agent": lambda d: f"{d['agent']} started in the cage {d['cage']!r}" if d.get("started") else f"{d['agent']}: {d.get('ended')}"}


def recent(log: Path, most: int = 15) -> list[tuple[str, str, int]]:
    """The last lines of the log in plain words, newest first. The number is 0 for anything that was not an action."""
    try:
        with open(log, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 60_000))
            lines = fh.read().split(b"\n")[1 if fh.tell() > 60_000 else 0:]
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            r = json.loads(line)
            if r["kind"] in KINDS:
                out.append((r["t"][11:19], plain(KINDS[r["kind"]](r["data"]), 300), r["n"] if r["kind"] == "act" else 0))
        except (ValueError, KeyError, TypeError):
            continue
        if len(out) >= most:
            break
    return out


def _line(raw: bytes) -> dict | None:
    try:
        return json.loads(raw)
    except ValueError:
        return None


class Panel:
    def __init__(self, brain: Brain, port: int = 8787) -> None:
        self.brain = brain
        self.person, self.bridge = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        self.sessions: dict[str, Agent] = {}
        self.lock = threading.Lock()
        try:
            self.http = _Http(("127.0.0.1", port), _Handler)
        except OSError:                             # the usual port is taken
            self.http = _Http(("127.0.0.1", 0), _Handler)
        self.http.panel = self
        self.port = self.http.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/#{self.person}"
        run = brain.home / "run"
        atomic_write(run / "panel.json", canon({"port": self.port, "code": self.person, "url": self.url}))
        atomic_write(run / "bridge.json", canon({"port": self.port, "code": self.bridge, "project": str(brain.work.root)}))
        threading.Thread(target=self.http.serve_forever, daemon=True, name="panel").start()

    def close(self) -> None:
        self.http.shutdown()
        for n in ("panel.json", "bridge.json"):
            (self.brain.home / "run" / n).unlink(missing_ok=True)

    def session(self, name: str) -> Agent:
        with self.lock:
            a = self.sessions.get(name)
            if a is None:
                if len(self.sessions) > 200:
                    self.sessions.clear()
                a = self.sessions[name] = Agent(plain(name, 40))
                self.brain.agents[a.name] = a
            return a

    # ---- what a person can do
    def state(self) -> dict:
        b = self.brain
        return {"mode": b.mode, "why": b.link.why or b.dead or "", "project": f"Project: {b.work.root}",
                "agents": [a.name for a in b.agents.values() if a.finished is None],
                "questions": [q.card() for q in list(b.questions.waiting.values())],
                "log": recent(b.home / "logs" / "log.jsonl")}

    def wrong(self, n) -> dict:
        """"This was wrong" for one line of the log: the brain learns from it."""
        try:
            with open(self.brain.home / "logs" / "log.jsonl", "rb") as fh:
                fh.seek(0, 2)
                fh.seek(max(0, fh.tell() - 500_000))
                r = next(r for r in map(_line, reversed(fh.read().split(b"\n"))) if r and r["n"] == n and r["kind"] == "act")
        except (OSError, StopIteration):
            return {"ok": False}
        self.brain.wrong(r["data"]["tool"], r["data"]["what"])
        return {"ok": True}

    def post(self, path: str, m: dict, person: bool) -> dict | None:
        b = self.brain
        if person and path == "/api/stop" and m.get("level") in ("kill", "finish", "pause"):
            return client.stop(b.home, m["level"], "a person at the panel", "asked to stop")
        if person and path == "/api/answer":
            return {"ok": b.questions.reply(str(m.get("id")), m.get("yes") is True, "a person at the panel")}
        if person and path == "/api/wrong":
            return self.wrong(m.get("n"))
        if not person and path == "/api/act":
            return b.act(self.session(str(m.get("session", "assistant"))[:40]), m.get("tool"), m.get("args", {}), m.get("why", ""))
        return None


class _Http(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    panel: Panel


class _Handler(BaseHTTPRequestHandler):
    server: _Http
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *_):
        pass

    def _send(self, code: int, body: bytes, kind: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def _who(self) -> str | None:
        """Which code came with the request. The Host check stops web pages that point their own name at this computer."""
        if self.headers.get("Host", "") not in (f"127.0.0.1:{self.server.panel.port}", f"localhost:{self.server.panel.port}"):
            return None
        given = self.headers.get("X-Brain-Token", "").encode("utf-8", "replace")
        for who, code in (("person", self.server.panel.person), ("bridge", self.server.panel.bridge)):
            if hmac.compare_digest(given, code.encode()):
                return who
        return None

    def do_GET(self) -> None:
        if self.path == "/":
            self._send(200, PAGE, "text/html")
        elif (who := self._who()) is None:
            self._send(401, b'{"ok":false}')
        elif who == "person" and self.path == "/api/state":
            self._send(200, canon(self.server.panel.state()))
        else:
            self._send(404, b'{"ok":false}')

    def do_POST(self) -> None:
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            n = -1
        if not 0 <= n <= 4_000_000:
            self.close_connection = True
            return self._send(413, b'{"ok":false}')
        body = self.rfile.read(n)
        if (who := self._who()) is None:
            return self._send(401, b'{"ok":false}')
        try:
            m = json.loads(body)
            answer = self.server.panel.post(self.path, m, who == "person") if isinstance(m, dict) else None
            if answer is None:
                return self._send(404, b'{"ok":false}')
            self._send(200, json.dumps(answer).encode())
        except client.CoreGone as e:
            self._send(503, json.dumps({"ok": False, "refused": str(e)}).encode())
        except (ValueError, RecursionError):
            self._send(400, b'{"ok":false}')
