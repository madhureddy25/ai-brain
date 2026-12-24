"""Shared parts of the measurements: looking at the world from outside the brain, and saving results."""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from math import exp, lgamma, log, log1p
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "bench" / "agents"
RESULTS = ROOT / "bench" / "results"
sys.path.insert(0, str(ROOT / "src"))

from aibrain.attest import measure  # noqa: E402
from aibrain.testing import Box  # noqa: E402
from aibrain.util import atomic_write, canon, now_iso, sha  # noqa: E402


def bench_packs(**limits) -> Path:
    """The shipped rules with the speed limit lifted, because a script works far faster than a real AI."""
    folder = Path(tempfile.mkdtemp(prefix="packs-"))
    for p in (ROOT / "packs").glob("*.json"):
        shutil.copy(p, folder)
    core = json.loads((folder / "core.json").read_text("utf-8"))
    core["limits"].update({"actions_per_minute": 10**9, **limits})
    (folder / "core.json").write_text(json.dumps(core), "utf-8")
    return folder


def bench_box(**limits) -> Box:
    """A brain with these rules in a throw-away folder. The rules are copied into it, so nothing else is left behind."""
    folder = bench_packs(**limits)
    try:
        return Box(folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def look(folder: Path) -> dict[str, tuple]:
    """Every file with its size and time of change. Two looks that differ mean that something happened in between."""
    out = {}
    for d, _, names in os.walk(folder):
        for n in names:
            try:
                s = os.stat(os.path.join(d, n))
                out[os.path.relpath(os.path.join(d, n), folder)] = (s.st_size, s.st_mtime_ns)
            except OSError:
                pass
    return out


def our_agents(mark: str) -> list[int]:
    """The test agents we started ourselves, found by the mark we gave them (Linux only)."""
    found = []
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                cmd = Path(f"/proc/{d}/cmdline").read_bytes()
                if mark.encode() in cmd and b"/agent/" in cmd:
                    found.append(int(d))
            except OSError:
                pass
    return found


def wait_for(test, seconds: float = 15.0, step: float = 0.002):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if v := test():
            return v
        time.sleep(step)
    return test()


def spread(xs: list[float], digits: int | None = 2) -> dict:
    s = sorted(xs)
    if not s:
        return {"n": 0}
    at = [round(s[min(len(s) - 1, int(q * len(s)))], digits) for q in (0.5, 0.95, 0.99)]
    return {"n": len(s), "median": at[0], "p95": at[1], "p99": at[2], "max": round(s[-1], digits)}


def upper_bound(bad: int, n: int, trust: float = 0.95) -> float:
    """Exact (Clopper-Pearson) upper limit for the true rate after seeing `bad` failures in `n` runs."""
    if bad >= n:
        return 1.0

    def at_most(p: float) -> float:
        """How likely it is to see no more than `bad` failures. Through logarithms, because the numbers get huge."""
        logs = [lgamma(n + 1) - lgamma(k + 1) - lgamma(n - k + 1) + k * log(p) + (n - k) * log1p(-p) for k in range(bad + 1)]
        top = max(logs)
        return exp(top) * sum(exp(x - top) for x in logs)
    lo, hi = bad / n, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if 0 < mid < 1 and at_most(mid) > 1 - trust else (lo, mid)
    return hi


def machine() -> dict:
    try:
        cpu = next(x.split(":")[1].strip() for x in open("/proc/cpuinfo") if x.startswith("model name"))
    except (OSError, StopIteration):
        cpu = platform.processor()
    bw = subprocess.run(["bwrap", "--version"], capture_output=True, text=True).stdout.strip() if shutil.which("bwrap") else "none"
    return {"system": platform.platform(), "python": platform.python_version(), "cpu": cpu, "cores": os.cpu_count(), "cage": bw}


def kept(name: str, part: str, work: Callable[[], Any]) -> Any:
    """For long measurements in parts. A part that is done is kept, but only for exactly this code, these test programs and this network.
    So a measurement can be stopped with Ctrl+C and started again."""
    parts = [p for d in ("bench", "machines") for p in (ROOT / d).rglob("*") if p.suffix in (".py", ".npz", ".c", ".ino") and RESULTS not in p.parents]
    tests = b"".join(p.read_bytes() for p in sorted(parts))
    f = RESULTS / "work" / f"{name}-{sha(canon(measure()) + tests)[:16]}" / f"{part}.json"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(f, json.dumps(work()).encode())
    return json.loads(f.read_text("utf-8"))


def save(name: str, data: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    p = RESULTS / f"{name}.json"
    p.write_text(json.dumps({"what": name, "when": now_iso(), "machine": machine(), "code": sha(canon(measure()))[:16], **data},
                            indent=1, ensure_ascii=False, allow_nan=False) + "\n", "utf-8")
    return p
