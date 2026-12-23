#!/usr/bin/env python3
"""The stop service or the brain freezes for a random time around the critical limit and then wakes up again.

Two things are checked for each freeze. If the agent was cut off, during the freeze or right after it, nothing may happen
after that, also not from a request that was waiting. If it was not cut off, because the freeze was short, work simply
goes on. A freeze that is neither counts as failed.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import random
import signal
import subprocess
import sys
import time

from common import AGENTS, ROOT, bench_packs, look, our_agents, save, wait_for

from aibrain import client
from aibrain.testing import Box


def one(x: Box, rnd: random.Random, name: str, victim: str) -> dict:
    project = x.folder / name
    project.mkdir()
    p = subprocess.Popen([sys.executable, "-m", "aibrain", "--home", str(x.home), "run", "--project", str(project), "--name", name, str(AGENTS / "busy.py"),
                          f"mark-{name}-"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    wait_for(lambda: len(look(project)) > 5)
    pid, long = p.pid if victim == "brain" else x.core_pid(), rnd.uniform(0.9, 2.6)
    os.kill(pid, signal.SIGSTOP)
    t0, cut_at, asleep, before = time.monotonic(), None, True, {}
    while (now := time.monotonic() - t0) < long + 0.7:
        if cut_at is None and not our_agents(f"mark-{name}-"):
            cut_at, before = now, look(project)
        if asleep and now >= long:
            asleep = False
            try:
                os.kill(pid, signal.SIGCONT)
            except OSError:                                                 # the stop service has already ended it
                pass
        time.sleep(0.01)
    time.sleep(0.5)
    late = cut_at is not None and look(project) != before
    alive = bool(our_agents(f"mark-{name}-"))
    client.ensure_core(x.home)
    x.stop()
    if p.poll() is None:
        p.kill()
    p.wait()
    x.start()
    how = ("cut off while frozen" if cut_at < long else "cut off after waking up") if cut_at else "went on" if alive else "unclear"
    return {"victim": victim, "frozen_s": round(long, 2), "cut_off_after_s": round(cut_at, 2) if cut_at else None, "late": late, "how": how,
            "failed": late or how == "unclear" or (cut_at or 0) > 2.0 or (long > 2.0 and cut_at is None)}


def worker(w: int, n: int, q: mp.Queue) -> None:
    rnd = random.Random(w)
    with Box(bench_packs()) as x:
        for i in range(n):
            q.put(one(x, rnd, f"f{w}n{i}", "stop service" if i % 3 else "brain"))
    q.put(None)


def main() -> int:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    q: mp.Queue = mp.Queue()
    ps = [mp.Process(target=worker, args=(w, n // 3, q)) for w in range(3)]
    for p in ps:
        p.start()
    rows, done = [], 0
    while done < 3:
        r = q.get(timeout=120)
        done += r is None
        rows += [r] if r else []
    cut = [r for r in rows if r["cut_off_after_s"]]
    res = {"passed": not any(r["failed"] for r in rows), "freezes": len(rows),
           **{h: sum(r["how"] == h for r in rows) for h in ("cut off while frozen", "cut off after waking up", "went on", "unclear")},
           "effects after the cut": sum(r["late"] for r in rows), "slowest cut, s": max(r["cut_off_after_s"] for r in cut), "failed": [r for r in rows if r["failed"]]}
    print("PASS" if res["passed"] else "FAIL", json.dumps(res, indent=1))
    print("Saved:", save("freeze", res))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
