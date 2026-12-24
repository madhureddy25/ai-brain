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

from .core import DEAD_AFTER, alive, describe_pid, fingerprint, kill
from .keys import Signer, Trust
from .util import IS_WIN, Refused, atomic_write, canon, drop_lock, private_dir, read_json, sha, take_lock

HELLO = 3.0                 # a healthy stop service answers the first word at once
ANSWER = {"kill": 15.0, "finish": 45.0, "pause": 45.0}      # and carries out a stop within this many seconds


class CoreGone(Exception):
    """The stop service does not answer. By rule 11 that means: stop."""


class Link:
    def __init__(self, home: Path, role: str = "person", timeout: float | None = None, **hello) -> None:
        info = read_json(home / "run" / "core.json")
        if not isinstance(info, dict):
            raise CoreGone("The stop service is not running. Start it with: aibrain serve")
        self._lock = threading.Lock()
        try:
            self._sock = socket.create_connection(("127.0.0.1", info["port"]), timeout=HELLO)
            self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._file = self._sock.makefile("rb")
            self.welcome = self._ask({"token": info["token"], "role": role, **hello})
            self._sock.settimeout(timeout)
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
        self.mode, self.why, self.who = self.welcome["mode"], "", ""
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
                        self.mode, self.why, self.who = m["mode"], m["why"], m["who"]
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
def _service(home: Path) -> dict | None:
    """The process of the stop service, if one is running."""
    t = read_json(home / "run" / "core.json")
    return t if isinstance(t, dict) and {"kind", "pid", "born"} <= set(t) and alive(t) else None


def end_stopped_service(home: Path) -> bool:
    """Ends the stop service itself, but only if everything is stopped already. True if none is running after that."""
    try:
        if once(home, "status")["mode"] == "run":
            return False
    except CoreGone:
        pass
    if service := _service(home):
        kill(service)
        end = time.monotonic() + 3
        while alive(service) and time.monotonic() < end:
            time.sleep(0.01)
        return not alive(service)
    return True


def outdated(home: Path, status: dict) -> bool:
    """Is the service that answers another version than the one that would be started now? That is so after an update."""
    chosen = read_json(home / "core_program.json")
    try:
        return status.get("print") != (fingerprint() if chosen is None else chosen["body"]["sha256"][:16])
    except (KeyError, TypeError):
        return False


def service_program(home: Path) -> list[str]:
    """How to start the stop service: the Python version, or another program that two owners have signed with its fingerprint."""
    chosen = read_json(home / "core_program.json")
    if chosen is None:
        return [sys.executable, "-m", "aibrain.core"]
    try:
        Trust.load(home).check("core-program", chosen["body"], chosen["sigs"])
        path = home / "bin" / Path(chosen["body"]["file"]).name
        good = sha(path.read_bytes()) == chosen["body"]["sha256"]
    except (KeyError, TypeError, OSError) as e:
        raise Refused(f"The chosen program of the stop service cannot be read ({type(e).__name__}).") from e
    if not good:
        raise Refused("The program of the stop service is not the one the owners have signed, so it is not started.")
    return [str(path)]


def _start_core(home: Path) -> subprocess.Popen:
    flags: dict = {"creationflags": 0x00000200 | 0x08000000} if IS_WIN else {"start_new_session": True}
    with open(home / "run" / "core.err", "wb") as err:
        return subprocess.Popen([*service_program(home), "--home", str(home)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=err, cwd=str(home), **flags)


def ensure_core(home: Path, wait: float = 15.0) -> dict:
    """Start the stop service if it is not running yet."""
    for _ in range(2):                                       # twice, because a new address may just have been written
        try:
            return once(home, "status")
        except CoreGone as e:
            problem = e
        if not _service(home):
            break
    else:
        raise Refused(f"{problem} It is there, but it hangs. End it with: aibrain stop. Then start again.")
    try:
        wait += (home / "logs" / "log.jsonl").stat().st_size / 5e6      # it reads the whole log first
    except OSError:
        pass
    private_dir(home / "run")
    p, began, end = _start_core(home), time.monotonic(), time.monotonic() + wait
    while time.monotonic() < end:
        time.sleep(0.02)
        code = p.poll()
        if code == 3 and time.monotonic() - began > 1:       # 3: another one held the lock at that moment. Still nobody there?
            p, began = _start_core(home), time.monotonic()
        elif code not in (None, 3):
            text = (home / "run" / "core.err").read_text("utf-8", "replace").strip()
            raise Refused(text or "The stop service cannot start.")
        if _service(home):                                   # the address file may still be the one of an earlier service
            try:
                return once(home, "status")
            except CoreGone:
                continue
    raise Refused("The stop service did not start in time.")


def once(home: Path, op: str, limit: float = 20.0, **kw) -> dict:
    link = Link(home, timeout=limit)
    try:
        return link.ask(op, **kw)
    finally:
        link.close()


def stop(home: Path, level: str = "kill", who: str = "a person", why: str = "asked to stop") -> dict:
    """Three ways, one after the other: ask the stop service; put the stop file there; end a service that hangs."""
    t0 = time.perf_counter()
    try:
        return once(home, "stop", ANSWER[level], level=level, who=who, why=why)
    except CoreGone:
        if not (home / "trust.json").exists():
            raise
    out = {"ok": True, "mode": "kill", "changed": True, "open_at_stop": 0, "forced": 0, **_stop_by_force(home, who, why)}
    return {**out, "ms": round(1000 * (time.perf_counter() - t0), 3)}


def _stop_by_force(home: Path, who: str, why: str) -> dict:
    latch, saved = private_dir(home / "state") / "STOPPED", True
    try:
        atomic_write(latch, canon({"who": who, "why": why}))            # it holds: no service starts as "running" while this is there
    except OSError:
        saved = False
    if hung := _service(home):
        kill(hung)                                                      # the brains notice at once and end their AIs
        end = time.monotonic() + 2
        while alive(hung) and time.monotonic() < end:
            time.sleep(0.01)
        return {"by_force": "The stop service did not answer, so it was ended. That ends every AI.", "saved": saved,
                "still_alive": ["the stop service"] if alive(hung) else []}
    end = time.monotonic() + 3
    while (lock := take_lock(private_dir(home / "run") / "core.lock")) is None:      # it runs, but nobody knows its address
        note = read_json(latch, {}) or {}
        if saved and "left" in note:                                    # it has seen the file, ended everything and said so
            return {"by_force": "The stop service could not be reached, but it saw the stop file and stopped.", "saved": True, "still_alive": note["left"]}
        if time.monotonic() > end:
            return {"by_force": "A stop service is running that cannot be reached.", "saved": saved, "still_alive": ["the stop service and its AIs"]}
        time.sleep(0.02)
    drop_lock(lock)
    return {"by_force": "The stop service was not running. Without it, no AI can act.", "saved": saved, "still_alive": []}


def restart(home: Path, signers: list[Signer]) -> dict:
    payload = once(home, "challenge")["payload"]
    out = once(home, "restart", payload=payload, sigs=[s.sign("restart", payload) for s in signers])
    if not out.get("ok"):
        raise Refused(out.get("why", "refused"))
    return out
