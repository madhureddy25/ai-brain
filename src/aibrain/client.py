"""Talking to the stop service."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from .core import DEAD_AFTER, describe_pid
from .keys import Signer
from .util import IS_WIN, Refused, canon, private_dir, read_json


class CoreGone(Exception):
    """The stop service does not answer. By rule 11 that means: stop."""


class Link:
    def __init__(self, home: Path, role: str = "person", timeout: float | None = None, **hello) -> None:
        info = read_json(home / "run" / "core.json")
        if not isinstance(info, dict):
            raise CoreGone("The stop service is not running. Start it with: aibrain serve")
        self._lock = threading.Lock()
        try:
            self._sock = socket.create_connection(("127.0.0.1", info["port"]), timeout=3)
            self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._sock.settimeout(timeout)
            self._file = self._sock.makefile("rb")
            self.welcome = self._ask({"token": info["token"], "role": role, **hello})
        except (OSError, KeyError, ValueError) as e:
            raise CoreGone(f"The stop service does not answer ({type(e).__name__}).") from e
        if not self.welcome.get("ok"):
            raise CoreGone("The stop service refused the connection.")

    def _ask(self, msg: dict) -> dict:
        self._sock.sendall(canon(msg) + b"\n")
        line = self._file.readline()
        if not line.endswith(b"\n"):
            raise OSError("closed")
        return json.loads(line)

    def ask(self, op: str, **kw) -> dict:
        with self._lock:
            try:
                return self._ask({"op": op, **kw})
            except (OSError, ValueError) as e:
                self._sock.close()                  # a late answer must never be taken for the answer to a later question
                raise CoreGone(f"The stop service does not answer ({type(e).__name__}).") from e

    def close(self) -> None:
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()


class BrainSide(Link):
    """A brain's connection, plus its heartbeat. `on_dead` is called once if the stop service goes quiet or stops us."""

    def __init__(self, home: Path, name: str, on_mode, on_dead, own_process: bool = True) -> None:
        super().__init__(home, "brain", timeout=2 * DEAD_AFTER, name=name, proc=describe_pid(os.getpid()) if own_process else None)
        self.mode, self.why = self.welcome["mode"], ""
        self._on_mode, self._on_dead, self._over = on_mode, on_dead, False
        self._home = home
        self._thread = threading.Thread(target=self._beat, daemon=True, name="heartbeat")
        self._thread.start()

    def _beat(self) -> None:
        info = read_json(self._home / "run" / "core.json", {})
        try:
            with socket.create_connection(("127.0.0.1", info["port"]), timeout=3) as s:
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                s.settimeout(DEAD_AFTER)
                fh = s.makefile("rb")
                s.sendall(canon({"token": info["token"], "role": "pulse", "brain": self.welcome["brain"]}) + b"\n")
                while not self._over:
                    s.sendall(b"{}\n")
                    line = fh.readline()
                    if not line.endswith(b"\n"):
                        raise OSError("closed")
                    m = json.loads(line)
                    if m["mode"] != self.mode:
                        self.mode, self.why = m["mode"], m["why"]
                        self._on_mode(self.mode, self.why)
                    time.sleep(0.1)
        except (OSError, ValueError, KeyError) as e:
            if not self._over:
                self._over = True
                self._on_dead(f"The stop service went quiet ({type(e).__name__}).")

    def bye(self) -> None:
        self._over = True
        try:
            self.ask("bye")
        except CoreGone:
            pass
        self.close()


# ------------------------------------------------------------------------------------------------ for people
def ensure_core(home: Path, wait: float = 15.0) -> dict:
    """Start the stop service if it is not running yet."""
    try:
        return once(home, "status")
    except CoreGone:
        pass
    private_dir(home / "run")
    (home / "run" / "core.json").unlink(missing_ok=True)     # an old address would only cost time
    err = open(home / "run" / "core.err", "wb")
    flags = {"creationflags": 0x00000200 | 0x08000000} if IS_WIN else {"start_new_session": True}
    p = subprocess.Popen([sys.executable, "-m", "aibrain.core", "--home", str(home)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=err, cwd=str(home), **flags)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        time.sleep(0.02)
        if p.poll() not in (None, 3):                        # 3: someone else started it at the same moment
            text = (home / "run" / "core.err").read_text("utf-8", "replace").strip()
            raise Refused(text or "The stop service cannot start.")
        if (home / "run" / "core.json").exists():
            try:
                return once(home, "status")
            except CoreGone:
                continue
    raise Refused("The stop service did not start in time.")


def once(home: Path, op: str, **kw) -> dict:
    link = Link(home)
    try:
        return link.ask(op, **kw)
    finally:
        link.close()


def stop(home: Path, level: str = "kill", who: str = "a person", why: str = "asked to stop") -> dict:
    return once(home, "stop", level=level, who=who, why=why)


def restart(home: Path, signers: list[Signer]) -> dict:
    payload = once(home, "challenge")["payload"]
    out = once(home, "restart", payload=payload, sigs=[s.sign("restart", payload) for s in signers])
    if not out.get("ok"):
        raise Refused(out.get("why", "refused"))
    return out
