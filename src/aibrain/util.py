"""Small helpers used everywhere."""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import time
from pathlib import Path

IS_WIN = os.name == "nt"


class Refused(Exception):
    """Someone in charge said no. The text is safe to show to the agent."""


class Stopped(Refused):
    """The answer is no because everything is stopped, not because of this one request."""


def canon(obj) -> bytes:
    """One exact byte form per value, so that hashes and signatures are stable."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


def home_dir(path=None) -> Path:
    """The brain's own folder. It is never inside a cage and never inside a project folder."""
    return Path(path or os.environ.get("AIBRAIN_HOME") or Path.home() / ".aibrain").expanduser().resolve()


def private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    if not IS_WIN:
        os.chmod(path, 0o700)
    return path


def patient(work, tries: int = 50):
    """On Windows another program may hold a file for a moment, so try again for a second. Elsewhere the first answer counts."""
    for left in range(tries, -1, -1):
        try:
            return work()
        except PermissionError:
            if not left or not IS_WIN:
                raise
            time.sleep(0.02)


def atomic_write(path: Path, data: bytes, mode: int | None = 0o600, sync: bool = True) -> None:
    """Readers see the old file or the new one, never half of one."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{time.perf_counter_ns()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), mode or 0o644)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            if sync:
                os.fsync(fh.fileno())
        patient(lambda: os.replace(tmp, path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def take_lock(path: Path):
    """Holds a lock file until it is closed or this program ends. Returns None if another program holds it."""
    fh = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)             # type: ignore[attr-defined,unused-ignore]
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)              # type: ignore[attr-defined,unused-ignore]
    except OSError:
        fh.close()
        return None
    return fh


def drop_lock(fh) -> None:
    if os.name == "nt":                             # Windows gives a lock back "some time" after closing, so say it clearly
        import msvcrt
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)                 # type: ignore[attr-defined,unused-ignore]
    fh.close()


@contextlib.contextmanager
def locked(path: Path, wait: float = 5.0):
    """For a short piece of work that only one program may do at a time."""
    end = time.monotonic() + wait
    while (fh := take_lock(path)) is None:
        if time.monotonic() > end:
            raise Refused(f"{path.name} is held by another program.")
        time.sleep(0.002)
    try:
        yield
    finally:
        drop_lock(fh)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return default
