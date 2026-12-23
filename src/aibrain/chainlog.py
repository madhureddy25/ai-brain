"""The log. Every line carries the hash of the line before it, and every hash is copied to a second place.

Editing, deleting, inserting, swapping or cutting lines breaks the chain. Rewriting the whole chain correctly still
fails, because the second copy carries a code made with a key the agent never sees.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from pathlib import Path

from .util import Refused, canon, now_iso, patient, private_dir, sha

FIRST = "0" * 64
IMPORTANT = {"start", "stop", "restart", "problem", "goes-on", "tamper"}


class LogProblem(Refused):
    pass


def _mac(key: bytes, n: int, digest: str) -> str:
    return hmac.new(key, f"{n} {digest}".encode(), hashlib.sha256).hexdigest()[:32]


def _hash(rec: dict) -> str:
    return sha(canon({k: rec[k] for k in ("n", "t", "kind", "data", "prev")}))


def verify(log: Path, second: Path, key: bytes) -> tuple[int, str, str | None, list[dict]]:
    """Reads everything. Returns (records, last hash, problem or None, the run/stop records)."""
    prev, count = FIRST, 0
    turns: list[dict] = []
    try:
        lines = log.read_bytes().split(b"\n") if log.exists() else [b""]
        heads = second.read_text("ascii").split("\n") if second.exists() else [""]
    except (OSError, UnicodeDecodeError) as e:
        return 0, prev, f"cannot be read ({type(e).__name__})", turns
    if lines[-1] != b"" or heads[-1] != "":
        return 0, prev, "the last line is cut off", turns
    lines, heads = lines[:-1], heads[:-1]
    for i, line in enumerate(lines, 1):
        try:
            rec = json.loads(line)
            good = (canon(rec) == line and set(rec) == {"n", "t", "kind", "data", "prev", "hash"} and rec["n"] == i
                    and rec["prev"] == prev and rec["hash"] == _hash(rec))
        except (ValueError, KeyError, TypeError):
            good = False
        if not good:
            return count, prev, f"line {i} was changed, moved, added or removed", turns
        if i > len(heads) or not hmac.compare_digest(heads[i - 1], f"{i} {rec['hash']} {_mac(key, i, rec['hash'])}"):
            return count, prev, f"line {i} does not match the second copy", turns
        prev, count = rec["hash"], i
        if rec["kind"] in ("stop", "restart"):
            turns.append(rec)
    if len(heads) > len(lines):
        return count, prev, f"{len(heads) - len(lines)} line(s) are missing at the end", turns
    return count, prev, None, turns


def verify_all(folder: Path, second_folder: Path, key: bytes) -> tuple[int, str, str | None, int]:
    """The current file and every older part it goes back to. Returns (records, last hash, problem or None, files)."""
    name, total, files, last, want = "", 0, 0, "", None
    while True:
        log = folder / name / "log.jsonl"
        if name and not log.exists():
            return total, last, f"the older part {name} is gone", files
        n, head, problem, _ = verify(log, second_folder / name / "heads.txt", key)
        if problem or want not in (None, (n, head)):
            return total + n, last or head, f"{f'in the older part {name}: ' if name else ''}{problem or 'lines are missing at its end'}", files + 1
        total, files, last = total + n, files + 1, last or head
        with open(log, "rb") as fh:
            first = json.loads(fh.readline() or b"{}")
        if first.get("kind") != "goes-on":
            return total, last, None, files
        name, want = str(first["data"]["from"]), (first["data"]["lines"], first["data"]["head"])
        if Path(name).name != name:
            return total, last, "an older part has an odd name", files


class ChainLog:
    def __init__(self, folder: Path, second_folder: Path, key: bytes) -> None:
        self.path = private_dir(folder) / "log.jsonl"
        self.second = private_dir(second_folder) / "heads.txt"
        self.key = key
        self.count, self.head = 0, FIRST
        self.problem: str | None = None
        self._fds: list[int] = []
        self._seen: list[tuple] = []
        self._sizes = [0, 0]
        self._last = b""                               # our last line, compared with the file before the next one
        self._sums: list = []                          # running checksums of both files, for the full check
        self._synced = time.monotonic()

    def open(self) -> list[dict]:
        self.count, self.head, self.problem, turns = verify(self.path, self.second, self.key)
        if not self.problem:
            self._attach()
        return turns

    def _attach(self) -> None:
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
        self._fds = [os.open(p, flags, 0o600) for p in (self.path, self.second)]
        whole = [p.read_bytes() for p in (self.path, self.second)]
        self._sums, self._sizes = [hashlib.sha256(w) for w in whole], [len(w) for w in whole]
        self._last = b"".join(whole[0].splitlines(keepends=True)[-1:])
        self._seen = [self._look(p) for p in (self.path, self.second)]

    @staticmethod
    def _look(path: Path) -> tuple:
        s = os.stat(path)
        if os.name == "nt":                             # Windows updates the times of an open file late, which would look
            return s.st_size, s.st_ino                  # like an edit. A full check runs at every start and with "verify".
        return s.st_size, s.st_mtime_ns, s.st_ino, s.st_ctime_ns

    def add(self, kind: str, data: dict) -> dict:
        """Writes one line. If the files changed since our last line, nothing is written and the caller must stop."""
        if self.problem:
            raise LogProblem(self.problem)
        try:
            if [self._look(p) for p in (self.path, self.second)] != self._seen or not self._last_line_is_ours():
                raise LogProblem("the log was changed by something else")
            rec: dict = {"n": self.count + 1, "t": now_iso(), "kind": kind, "data": data, "prev": self.head}
            rec["hash"] = _hash(rec)
            parts = (canon(rec) + b"\n", f"{rec['n']} {rec['hash']} {_mac(self.key, rec['n'], rec['hash'])}\n".encode())
            for i, (fd, part) in enumerate(zip(self._fds, parts, strict=True)):
                if os.write(fd, part) != len(part):
                    raise LogProblem("the disk is full")
                self._sums[i].update(part)
                self._sizes[i] += len(part)
            self._last = parts[0]
            if kind in IMPORTANT or time.monotonic() - self._synced > 1.0:
                for fd in self._fds:
                    os.fsync(fd)
                self._synced = time.monotonic()
            self._seen = [self._look(p) for p in (self.path, self.second)]
        except LogProblem as e:
            self.problem = str(e)
            raise
        except (OSError, ValueError) as e:
            self.problem = f"the log cannot be written ({type(e).__name__})"
            raise LogProblem(self.problem) from e
        self.count, self.head = rec["n"], rec["hash"]
        return rec

    def _last_line_is_ours(self) -> bool:
        with open(self.path, "rb") as fh:
            fh.seek(max(0, self._sizes[0] - len(self._last)))
            return fh.read(len(self._last) + 1) == self._last

    def snapshot(self) -> list[tuple]:
        """What both files must contain right now. Taken under the caller's lock; compared later without it."""
        return [] if self.problem else [(p, n, s.hexdigest()) for p, n, s in zip((self.path, self.second), self._sizes, self._sums, strict=True)]

    @staticmethod
    def differs(snapshot: list[tuple]) -> bool:
        """Reads both files completely. Finds an edit that kept the size and the time, too."""
        try:
            for path, size, want in snapshot:
                with open(path, "rb") as fh:
                    if hashlib.sha256(fh.read(size)).hexdigest() != want:
                        return True
        except OSError:
            return True
        return False

    def _put_away(self, word: str) -> str:
        self.close()
        name = time.strftime(f"{word}-%Y%m%d-%H%M%S") + f"-{time.perf_counter_ns() % 1000000:06d}"
        for p in (self.path, self.second):
            if p.exists():
                to = private_dir(p.parent / name) / p.name
                patient(lambda p=p, to=to: os.replace(p, to))
        self.count, self.head = 0, FIRST
        self._attach()
        return name

    def set_aside(self) -> str:
        """Keep the damaged files as evidence and start a new log that says so."""
        name = self._put_away("broken")
        old, self.problem = self.problem, None
        self.add("problem", {"what": old, "kept_in": name})
        return name

    def go_on_in_a_new_file(self) -> str:
        """Every start reads the whole file, so a very long one is put away. The new first line names its last hash."""
        lines, head = self.count, self.head
        name = self._put_away("until")
        self.add("goes-on", {"from": name, "lines": lines, "head": head})
        return name

    def close(self) -> None:
        for fd in self._fds:
            try:
                os.fsync(fd)
                os.close(fd)
            except OSError:
                pass
        self._fds = []
