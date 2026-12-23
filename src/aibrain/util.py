"""Small helpers used everywhere."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import time
from pathlib import Path

IS_WIN = os.name == "nt"


class Refused(Exception):
    """Someone in charge said no. The text is safe to show to the agent."""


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
        for left in range(20, -1, -1):          # Windows: another program may hold the target open for a moment
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if not left or not IS_WIN:
                    raise
                time.sleep(0.02)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return default
