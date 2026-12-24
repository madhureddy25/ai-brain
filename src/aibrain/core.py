"""The stop service: a small separate program that owns the stop, the action permits and the log.

Nothing can happen without a permit from here, and the permit is written to the log before the action starts.
A "stop" flips the switch first, then kills the agents, and only reports back when nothing is still running.
Silence counts as a stop: if a brain goes quiet, its agents are killed and the stop holds.

A machine that moves gets its power through a stop box (machines/stopbox). The box asks here many times a second whether
the motors may stay on, and only gets a right answer while things may run.

    python -m aibrain.core --home FOLDER
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import hmac
import json
import os
import secrets
import signal
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import __version__
from .chainlog import ChainLog, LogProblem
from .keys import Trust
from .stopstate import FINISH, KILL, PAUSE, RUN, StopState
from .util import IS_WIN, Refused, atomic_write, canon, home_dir, patient, private_dir, read_json, take_lock

DEAD_AFTER = 1.5            # seconds of silence before a brain counts as dead
FULL_CHECK = 30.0           # seconds between two complete readings of the log
LONG_LOG = 100_000          # lines; a restart puts a longer log away and goes on in a new file, so that every start stays quick
WAIT = {KILL: 0.5, FINISH: 30.0, PAUSE: 30.0}     # how long a stop waits for open actions; after that it cuts them off, except for a pause
REST = 10.0                 # the longest time that a machine may ask for, to brake until it stands
STUCK = 0.5                 # if nobody has got the lock for this long, the stop boxes get no more right answers
MAX_LINE = 1_000_000


def fingerprint() -> str:
    """Of the files that this program is made of. After an update it tells an old service from a new one."""
    here = Path(__file__).parent
    return hashlib.sha256(b"".join((here / f"{n}.py").read_bytes() for n in ("__init__", "core", "chainlog", "keys", "stopstate", "util", "winjob"))).hexdigest()[:16]


# ------------------------------------------------------------------------------------------------ killing processes
def _born(pid: int) -> str | None:
    """Start time of a running process, so that a recycled process number is never killed by mistake."""
    if IS_WIN:
        try:
            from .winjob import born
            return born(pid)
        except Exception:                           # cannot tell. "?" counts as alive, so it is killed, and named if it stays
            return "?"
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            tail = fh.read().rsplit(b")", 1)[1].split()
        return None if tail[0] in (b"Z", b"X") else tail[19].decode()
    except (OSError, IndexError):
        return None


def describe_pid(pid: int, group: bool = False) -> dict:
    return {"kind": "pid", "pid": pid, "born": _born(pid) if IS_WIN or os.path.isdir("/proc/self") else "", "group": group}


def alive(target: dict) -> bool:
    if target["kind"] == "docker":
        return False                                # "docker kill" reports by itself
    if IS_WIN or os.path.isdir("/proc/self"):
        born = _born(target["pid"])
        return born is not None and (born == target["born"] or "?" in (born, target["born"]))
    try:
        os.kill(target["pid"], 0)
        return True
    except OSError:
        return False


def kill(target: dict) -> None:
    if target["kind"] != "docker" and (not isinstance(target.get("pid"), int) or target["pid"] <= 1 or target["pid"] == os.getpid()):
        return                                      # 0, 1 and negative numbers mean "many programs" to the system
    try:
        if target["kind"] == "docker":
            subprocess.run(["docker", "kill", target["name"]], capture_output=True, timeout=10)
        elif IS_WIN:
            if _born(target["pid"]) in (None, "?", target["born"]) or target["born"] == "?":     # also if it is gone: its children may live on
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(target["pid"])], capture_output=True, timeout=10)
        elif alive(target):
            (os.killpg if target.get("group") else os.kill)(target["pid"], signal.SIGKILL)     # type: ignore[attr-defined,unused-ignore]
    except (OSError, subprocess.SubprocessError):
        pass


# ------------------------------------------------------------------------------------------------ the service
class BrainLink:
    def __init__(self, name: str, proc: dict | None) -> None:
        self.id, self.name, self.proc = secrets.token_hex(8), name, proc
        self.beat = time.monotonic()
        self.targets: dict[str, dict] = {}
        self.gone = False


class BoxLink:
    """A stop box: a small chip with relays between the battery and the motors of a machine."""

    def __init__(self, name: str, key: bytes) -> None:
        self.name, self.key, self.on = name, key, False     # on: the motors have power, or may have it


class Core:
    def __init__(self, home: Path) -> None:
        self.home, self.print = home, fingerprint()
        self.trust = Trust.load(home)
        self.token = secrets.token_hex(24)
        self.cv = threading.Condition()
        self.state = StopState()
        self.why, self.who = "not started yet", ""
        self.tick = time.monotonic()                # renewed ten times a second; an old value means we stood still
        self.free = self.tick                       # when the lock was last seen free, in a service that had not stood still
        self.no_power = False                       # a kill sets this before it even waits for the lock
        self.brains: dict[str, BrainLink] = {}
        self.boxes: list[BoxLink] = []
        self.rest: dict[int, float] = {}            # open actions of machines that move: seconds until they stand
        second = Path((home / "second_copy.txt").read_text("utf-8").strip())
        self.log = ChainLog(home / "logs", second, (home / "keys" / "log.key").read_bytes())
        self.latch = private_dir(home / "state") / "STOPPED"
        self._load()

    # ---------------------------------------------------------------- start-up: "run" only if everything proves it
    def _load(self) -> None:
        turns = self.log.open()
        self.state.epoch = max([t["data"].get("epoch", 0) for t in turns], default=0)
        self.state.nonce = secrets.token_hex(16)
        last = turns[-1] if turns else None
        if self.log.problem:
            self.why = f"The log is damaged: {self.log.problem}."
        elif last is None:
            self.why = "Never started. Two owners have to start it."
        elif last["kind"] == "stop" or self.latch.exists():
            note = read_json(self.latch, {}) or {}
            self.why = f"It was stopped before ({note.get('who') or 'a person'}: {note.get('why') or 'asked to stop'}) and nobody has restarted it."
            self.state.stop_id = last["data"].get("stop", "earlier-stop")
            try:                                    # whoever put the stop file there may be waiting to hear that it worked
                atomic_write(self.latch, canon({**note, "stop": self.state.stop_id, "left": []}))
            except OSError:
                pass
        else:
            try:
                self.trust.check("restart", last["data"]["payload"], last["data"]["sigs"])
                self.state.mode, self.state.nonce, self.why = RUN, "", ""
            except (Refused, KeyError):
                self.why = "The last restart was not signed by two owners."
        self._note("start", {"mode": self.state.mode, "epoch": self.state.epoch, "why": self.why})

    def _note(self, kind: str, data: dict) -> bool:
        """Write to the log. If that fails, everything stops: what cannot be recorded does not happen."""
        try:
            self.log.add(kind, data)
            return True
        except LogProblem as e:
            if self.state.stop(KILL, secrets.token_hex(8), secrets.token_hex(16)):
                self.why, self.who = f"The log is damaged: {e}.", "stop service"
                self._latch_on()
                threading.Thread(target=self._kill_all, daemon=True).start()
            return False

    def _latch_on(self, left: list[str] | None = None) -> bool:
        """The stop file. `left`, once everything has been ended, tells whoever put the file there how it went."""
        note = {"stop": self.state.stop_id, "who": self.who, "why": self.why, **({} if left is None else {"left": left})}
        try:
            atomic_write(self.latch, canon(note))
            return True
        except OSError:
            return False

    def _latch_off(self) -> None:
        try:
            patient(lambda: self.latch.unlink(missing_ok=True))
        except OSError as e:
            raise Refused(f"The file {self.latch} cannot be removed, so it stays stopped.") from e

    # ---------------------------------------------------------------- stopping
    def _flip(self, level: str, who: str, why: str) -> tuple[bool, int, bool]:
        """The switch itself. From the moment this holds the lock, no new action can start. Motors lose their power even before that."""
        if level == KILL:
            self.no_power = True
        with self.cv:
            changed = self.state.stop(level, secrets.token_hex(8), secrets.token_hex(16))
            in_flight, saved = len(self.state.permits), True
            if changed:
                self.why, self.who = why, who
                saved = self._latch_on()
                saved = self._note("stop", {"level": level, "stop": self.state.stop_id, "epoch": self.state.epoch,
                                            "who": who, "why": why, "open": in_flight}) and saved
            self.cv.notify_all()
            return changed, in_flight, saved

    def stop(self, level: str, who: str, why: str) -> dict:
        t0 = time.perf_counter()
        changed, in_flight, saved = self._flip(level, who, why)
        left = self._kill_all() if level == KILL else []
        forced, going_on = self._drain(WAIT[level], level != PAUSE)
        if level == FINISH:
            left = self._kill_all()
        left += self._power_off()
        return {"ok": True, "mode": self.state.mode, "changed": changed, "open_at_stop": in_flight, "forced": forced, "going_on": going_on,
                "still_alive": left, "saved": saved, "ms": round(1000 * (time.perf_counter() - t0), 3)}

    def _drain(self, seconds: float, force: bool) -> tuple[int, int]:
        """Wait until no action is open. Whoever still holds one after that is killed; but a pause ends nobody, so there the
        action goes on to its end. A machine that moves gets the time it needs to brake. Returns how many were cut off, and
        how many go on."""
        with self.cv:
            end = time.monotonic() + max([seconds, *(self.rest.get(n, 0.0) for n in self.state.permits)])
            while self.state.permits and (left := end - time.monotonic()) > 0:
                self.cv.wait(left)
            if not force:
                return 0, len(self.state.permits)
            stuck = set(self.state.permits.values())
            links = [b for b in self.brains.values() if b.id in stuck]
        for b in links:
            self._end_brain(b)
        with self.cv:
            return sum(self.state.void(w) for w in stuck), len(self.state.permits)

    # ---------------------------------------------------------------- stop boxes
    def _may_have_power(self) -> bool:
        """The motors may stay on while things may run, and until an action is over that a softer stop lets finish.

        This is asked without the lock, because the lock is held while something is written to the disk, and a slow disk must not
        look like a dead computer. So a kill says it beforehand (`no_power`), and a lock that is never free means no."""
        return (not self.no_power and time.monotonic() - self.free < STUCK
                and (self.state.mode == RUN or self.state.mode in (PAUSE, FINISH) and bool(self.state.permits)))

    def _power_off(self) -> list[str]:
        """After a stop, every box that was on has to say that its relays are open. Whoever does not is named."""
        end = time.monotonic() + 0.5
        with self.cv:
            while (on := [b for b in self.boxes if b.on and not self._may_have_power()]) and (left := end - time.monotonic()) > 0:
                self.cv.wait(left)
            return [f"the motors behind the stop box {b.name!r} (it has not said that they are off)" for b in on]

    def box_request(self, b: BoxLink, m: dict) -> dict:
        if m.get("op") == "ask":                            # the box has asked a question that nobody can guess: the answer needs its key
            question = bytes.fromhex(m["question"])
            if not self._may_have_power():
                return {"ok": False, "why": "the motors may not have power now"}
            return {"ok": True, "answer": hmac.new(b.key, b"a" + question, hashlib.sha256).hexdigest()[:16]}
        if m.get("op") == "says":
            with self.cv:
                b.on = m.get("on") is True                  # it says so again every second, and after five silent seconds this line is closed
                if b not in self.boxes:                     # a line on which it only asks does not count as a box
                    self.boxes.append(b)
                if m.get("again") is not True:
                    self._note("box", {"name": b.name, "says": str(m.get("text", ""))[:120]})
                self.cv.notify_all()
                return {"ok": True}
        raise Refused("unknown request of a stop box")

    def _end_brain(self, b: BrainLink) -> None:
        for t in list(b.targets.values()):
            kill(t)
        if b.proc:
            kill(b.proc)
            self._wait_dead([b.proc], 1.0)

    @staticmethod
    def _wait_dead(targets: list[dict], seconds: float) -> list[dict]:
        end = time.monotonic() + seconds
        while (still := [t for t in targets if alive(t)]) and time.monotonic() < end:
            time.sleep(0.002)
        return still

    def _kill_all(self) -> list[str]:
        with self.cv:
            targets = [(n, t) for b in self.brains.values() for n, t in b.targets.items()]
        slow = [threading.Thread(target=kill, args=(t,)) for _, t in targets if IS_WIN or t["kind"] == "docker"]
        for th in slow:
            th.start()
        if not IS_WIN:
            for _, t in targets:
                if t["kind"] != "docker":
                    kill(t)
        for th in slow:
            th.join()
        still = self._wait_dead([t for _, t in targets], 1.0)
        return [n for n, t in targets if t in still]

    def lost(self, b: BrainLink, why: str) -> None:
        with self.cv:
            if b.gone:
                return
            b.gone = True
        self._flip(KILL, "stop service", f"Lost contact with the brain {b.name!r}: {why}.")
        self._end_brain(b)
        with self.cv:
            self.state.void(b.id)
            self.brains.pop(b.id, None)
            self.cv.notify_all()
        self._kill_all()

    def stood_still(self) -> bool:
        """If this program itself was frozen, the brains have given us up by now and killed their agents. A request that
        was waiting from before must not be permitted, so the first thing after waking up is a stop."""
        with self.cv:
            gap, self.tick = time.monotonic() - self.tick, time.monotonic()
            if gap <= DEAD_AFTER or not self.brains:
                self.free = time.monotonic()
                return False
            self._flip(KILL, "stop service", f"The stop service itself stood still for {gap:.1f} s." +
                       (" Maybe the computer was asleep." if gap > 60 else ""))
        threading.Thread(target=self._kill_all, daemon=True).start()
        return True

    def stop_file(self) -> None:
        """The second way to stop, without any connection: somebody put the file "STOPPED" there."""
        with self.cv:
            if self.state.mode == KILL or not self.latch.exists():
                return
            note = read_json(self.latch, {}) or {}
            if self.state.mode != RUN and note.get("stop") == self.state.stop_id:
                return                                      # our own file, from a pause that is still on
        done = self.stop(KILL, str(note.get("who") or "the stop file")[:80], str(note.get("why") or "asked to stop")[:300])
        with self.cv:
            self._latch_on(done["still_alive"])

    def watch(self) -> None:
        while True:
            time.sleep(0.1)
            try:
                if self.stood_still():
                    continue
                self.stop_file()
                for b in list(self.brains.values()):
                    if time.monotonic() - b.beat > DEAD_AFTER:
                        self.lost(b, f"no heartbeat for {DEAD_AFTER} s")
            except Exception as e:                          # this watch must never end, and not knowing means stop
                if self._flip(KILL, "stop service", f"The stop service had a problem ({type(e).__name__}: {e}).")[0]:
                    threading.Thread(target=self._kill_all, daemon=True).start()

    def check_log(self) -> bool:
        """Read the whole log again and compare. Returns False, and stops everything, if somebody changed it."""
        with self.cv:
            want = self.log.snapshot()
        if not want or not self.log.differs(want):
            return True
        with self.cv:                                   # look once more while nobody can write, for example after a restart
            now = self.log.snapshot()                   # that began a new log in between
            if not now or not self.log.differs(now):
                return True
            self.log.problem = "the log was changed by something else"
            self._flip(KILL, "stop service", "The log was changed by something else.")
        self._kill_all()
        return False

    def keep_checking_log(self) -> None:
        while True:
            time.sleep(FULL_CHECK)
            self.check_log()

    # ---------------------------------------------------------------- requests
    def status(self) -> dict:
        with self.cv:
            return {"ok": True, "mode": self.state.mode, "epoch": self.state.epoch, "why": self.why, "who": self.who,
                    "program": f"python {__version__}", "print": self.print, "boxes": [{"name": b.name, "on": b.on} for b in self.boxes], "open": len(self.state.permits), "log_lines": self.log.count, "log_head": self.log.head,
                    "log_problem": self.log.problem, "pid": os.getpid(),
                    "brains": [{"name": b.name, "agents": sorted(b.targets)} for b in self.brains.values()]}

    def challenge(self) -> dict:
        with self.cv:
            c = self.state.challenge()
            c.update(home=self.trust.home_id, why=self.why, log=self.log.problem or "good")
            return c

    def restart(self, payload: dict, sigs: list) -> dict:
        with self.cv:
            if self.state.mode == RUN:
                raise Refused("It is already running.")
            if not isinstance(payload, dict) or payload != self.challenge():
                raise Refused("These signatures are for a different stop.")
            keys = self.trust.check("restart", payload, sigs)
            if self.state.permits:
                raise Refused("An old action is still open.")
            aside = self.log.set_aside() if self.log.problem else None
            if self.log.count > LONG_LOG:
                try:
                    self.log.go_on_in_a_new_file()
                except OSError as e:
                    raise Refused(f"The long log could not be put away ({e.strerror}), so it stays stopped. Try again.") from e
            data = {"epoch": self.state.epoch + 1, "payload": payload, "sigs": sigs, "keys": keys}
            if not self._note("restart", data):
                raise Refused("The restart could not be recorded, so it did not happen.")
            self._latch_off()
            if not self.state.restart(payload, True):
                raise Refused("The restart did not happen.")
            self.no_power = False
            self.why = self.who = ""
            self.cv.notify_all()
            return {"ok": True, "mode": RUN, "epoch": self.state.epoch, "old_log_kept_in": aside}

    def brain_request(self, b: BrainLink, m: dict) -> dict:
        op = m.get("op")
        if op == "begin":
            rest = min(REST, max(0.0, float(m.get("rest") or 0.0)))
            with self.cv:
                if b.gone:
                    raise Refused("This brain was cut off.")
                if time.monotonic() - self.tick > DEAD_AFTER:
                    self.stood_still()
                n = self.state.begin(b.id)
                if n is None:
                    return {"ok": False, "mode": self.state.mode, "why": self.why}
                if not self._note("act", {"no": n, "brain": b.name, **m["action"]}):
                    self.state.end(n, b.id)
                    return {"ok": False, "mode": self.state.mode, "why": self.why}
                self.rest = {k: r for k, r in self.rest.items() if k in self.state.permits}
                self.rest[n] = rest
                return {"ok": True, "no": n}
        if op == "end":
            with self.cv:
                done = self.state.end(m["no"], b.id)
                self._note("done", {"no": m["no"], "result": m.get("result", "")})
                self.cv.notify_all()
                return {"ok": done, "mode": self.state.mode}
        if op == "note":
            with self.cv:
                return {"ok": self._note(str(m["kind"]), m["data"]), "mode": self.state.mode}
        if op == "target":
            with self.cv:
                if self.state.mode in (FINISH, KILL) or b.gone:
                    return {"ok": False, "mode": self.state.mode, "why": self.why}
                b.targets[m["name"]] = m["target"]
                return {"ok": True}
        if op == "untarget":
            with self.cv:
                b.targets.pop(m["name"], None)
                return {"ok": True}
        raise Refused(f"unknown request {op!r}")


class Handler(socketserver.StreamRequestHandler):
    disable_nagle_algorithm = True

    def _read(self) -> dict | None:
        line = self.rfile.readline(MAX_LINE + 1)
        if not line.endswith(b"\n"):
            return None
        msg = json.loads(line)
        return msg if isinstance(msg, dict) else None

    def _send(self, obj: dict) -> None:
        self.wfile.write(canon(obj) + b"\n")

    def handle(self) -> None:
        core: Core = self.server.core                # type: ignore[attr-defined]
        self.request.settimeout(5)
        link: BrainLink | None = None
        said_bye = False
        try:
            hello = self._read()
            if not hello or not hmac.compare_digest(str(hello.get("token", "")), core.token):
                self._send({"ok": False, "why": "wrong token"})
                return
            role = hello.get("role")
            if role == "pulse":
                self._pulse(core, str(hello.get("brain")))
                return
            if role == "box":
                self._box(core, str(hello.get("name", "machine"))[:60])
                return
            self.request.settimeout(None)
            if role == "brain":
                link = BrainLink(str(hello.get("name", "brain"))[:60], hello.get("proc"))
                with core.cv:
                    core.brains[link.id] = link
                    core._note("brain", {"name": link.name, "joined": True})
                self._send({"ok": True, "brain": link.id, "mode": core.state.mode})
            else:
                self._send({"ok": True, "mode": core.state.mode})
            while (m := self._read()) is not None:
                if m.get("op") == "bye":
                    said_bye = True
                    self._send({"ok": True})
                    return
                try:
                    self._send(self._answer(core, link, m))
                except Refused as e:
                    self._send({"ok": False, "why": str(e)})
                except (KeyError, TypeError, ValueError) as e:
                    self._send({"ok": False, "why": f"bad request ({type(e).__name__})"})
        except (OSError, ValueError):
            pass
        finally:
            if link and not link.gone:
                if said_bye and not any(w == link.id for w in core.state.permits.values()):
                    with core.cv:
                        link.gone = True
                        core.brains.pop(link.id, None)
                    for t in list(link.targets.values()):
                        kill(t)
                else:
                    core.lost(link, "the connection closed")

    @staticmethod
    def _answer(core: Core, link: BrainLink | None, m: dict) -> dict:
        op = m.get("op")
        if op == "stop":
            if m.get("level") not in WAIT:
                raise Refused("The stop levels are: kill, finish, pause.")
            who = link.name if link else str(m.get("who") or "a person")[:80]
            return core.stop(m["level"], who, str(m.get("why") or "asked to stop")[:300])
        if op == "status":
            return core.status()
        if link:
            return core.brain_request(link, m)
        if op == "challenge":
            return {"ok": True, "payload": core.challenge()}
        if op == "restart":
            return core.restart(m.get("payload") or {}, m.get("sigs") or [])
        raise Refused(f"unknown request {op!r}")

    def _box(self, core: Core, name: str) -> None:
        try:
            key = (core.home / "keys" / "box.key").read_bytes()
        except OSError:
            self._send({"ok": False, "why": "There is no key for a stop box yet. Make one with: aibrain box key"})
            return
        box = BoxLink(name, key)
        try:
            self._send({"ok": True})
            while (m := self._read()) is not None:
                try:
                    self._send(core.box_request(box, m))
                except (Refused, KeyError, TypeError, ValueError) as e:
                    self._send({"ok": False, "why": f"bad request ({type(e).__name__})"})
        finally:                                            # without us the box hears nothing, so it switches the motors off by itself
            with core.cv:
                if box in core.boxes:
                    core.boxes.remove(box)
                if box.on:
                    core._note("box", {"name": name, "says": "contact lost while the motors were on"})
                core.cv.notify_all()

    def _pulse(self, core: Core, brain_id: str) -> None:
        """The heartbeat. The brain beats, we answer with the current mode. Either side going quiet ends the agents."""
        link = core.brains.get(brain_id)
        try:
            while link and not link.gone:
                m = self._read()
                if m is None:
                    break
                link.beat = time.monotonic()
                self._send({"ok": True, "mode": core.state.mode, "why": core.why, "who": core.who})
        finally:
            if link and not link.gone and brain_id in core.brains:
                time.sleep(0.05)                     # a normal goodbye arrives on the other connection first
                if not link.gone:
                    core.lost(link, "the heartbeat connection closed")


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 256


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="aibrain.core", description="AI Brain stop service")
    ap.add_argument("--home", default=None)
    home = home_dir(ap.parse_args(argv).home)
    lock = take_lock(private_dir(home / "run") / "core.lock")      # for as long as we live: two services must never share one log
    if lock is None:
        print("The stop service is already running.", file=sys.stderr)
        return 3
    try:
        core = Core(home)
    except (Refused, OSError) as e:
        print(f"The stop service cannot start: {e}", file=sys.stderr)
        return 2
    with Server(("127.0.0.1", 0), Handler) as srv:
        srv.core = core                              # type: ignore[attr-defined]
        gc.freeze()                                  # so that Python's clean-up of its memory stays short: a stop box waits for answers
        threading.Thread(target=core.watch, daemon=True).start()
        threading.Thread(target=core.keep_checking_log, daemon=True).start()
        atomic_write(home / "run" / "core.json", canon({"port": srv.server_address[1], "token": core.token, **describe_pid(os.getpid())}))
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: threading.Thread(target=srv.shutdown).start())
        srv.serve_forever(poll_interval=0.1)
    core._kill_all()
    core.log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
