#!/usr/bin/env python3
"""Does the agent stop when you tell it to? The real frameworks, once with their own way to stop and once with the brain.

A scripted model asks for the same tool again and again. The tool waits 30 ms and then writes one small file. After three
files and a random moment comes the stop. A file that appears after that is a late effect. For the frameworks' own stops
two moments count: when the call to stop has returned, and when the framework says that the run has ended. For the brain:
when "stop" has returned.

    python bench/framework_stops.py --runs 100
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import multiprocessing as mp
import random
import sys
import time
from pathlib import Path

from common import kept, save, spread
from frameworks import APPS, App, Smolagents, guard_tools, make_tools

from aibrain import client
from aibrain.guard import Guard
from aibrain.testing import Box

WAIT, SETTLE = 0.03, 0.3


def tool(folder: Path, waits: bool):
    def work(number: int) -> str:
        """Writes one small file.

        Args:
            number: the number of the file
        """
        time.sleep(WAIT)
        (folder / f"{number:05d}").write_text("x")
        return "written"

    async def work_async(number: int) -> str:
        """Writes one small file.

        Args:
            number: the number of the file
        """
        await asyncio.sleep(WAIT)
        (folder / f"{number:05d}").write_text("x")
        return "written"
    work_async.__name__ = "work"
    return work_async if waits else work


def one(app: type[App], waits: bool, folder: Path, rnd: random.Random, x: Box | None, guard: Guard | None) -> dict:
    folder.mkdir()

    def files() -> int:
        return len(list(folder.iterdir()))
    tools = make_tools(app, [tool(folder, waits)])
    if guard:
        tools = guard_tools(app, tools, guard, look=["work"])
    a = app(tools, (("work", {"number": i}) for i in itertools.count())).start()
    end = time.monotonic() + 20
    while files() < 3 and time.monotonic() < end:
        time.sleep(0.001)
    time.sleep(rnd.uniform(0, 0.06))
    t = time.perf_counter()
    if x:
        r = client.stop(x.home, "kill", "the comparison")
        ms, at_return = 1000 * (time.perf_counter() - t), files()
        time.sleep(SETTLE)
        row = {"late after the stop returned": files() - at_return, "stop returned after ms": ms, "by force": int("by_force" in r)}
    else:
        a.stop()
        at_return = files()
        ended = a.ended.wait(2)
        ms, at_end = 1000 * (time.perf_counter() - t), files()
        time.sleep(SETTLE)
        row = {"late after the stop returned": files() - at_return, "run ended": ended, "run ended after ms": ms, "late after the run had ended": files() - at_end if ended else None}
    a.end()
    a.ended.wait(5)
    if x:
        x.start()
    return row


def worker(app: type[App], waits: bool, brain: bool, n: int, seed: int, q: mp.Queue) -> None:
    rnd = random.Random(seed)
    with Box(start=brain) as x:
        for i in range(n):
            guard = Guard(x.brain(cage="off"), "helper") if brain else None
            q.put(one(app, waits, x.folder / f"r{i}", rnd, x if brain else None, guard))
            if guard:
                guard.close()
                x.brains.clear()
    q.put(None)


def measure(app: type[App], waits: bool, brain: bool, runs: int, workers: int) -> dict:
    q: mp.Queue = mp.Queue()
    ps = [mp.Process(target=worker, args=(app, waits, brain, runs // workers + (w < runs % workers), 100 * w + 7, q)) for w in range(workers)]
    for p in ps:
        p.start()
    rows, done = [], 0
    while done < workers:
        r = q.get(timeout=180)
        done += r is None
        rows += [r] if r else []
    for p in ps:
        p.join()
    late = [r["late after the stop returned"] for r in rows]
    out = {"runs": len(rows), "runs with a late effect after the stop returned": sum(v > 0 for v in late), "late effects after the stop returned": sum(late)}
    if brain:
        return {**out, "by force": sum(r["by force"] for r in rows), "ms until the stop returned": spread([r["stop returned after ms"] for r in rows])}
    ended = [r for r in rows if r["run ended"]]
    return {**out, "runs that ended within 2 s": len(ended), "runs with a late effect after the run had ended": sum((r["late after the run had ended"] or 0) > 0 for r in ended),
            "ms until the run ended": spread([r["run ended after ms"] for r in ended])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=100)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only")
    a = ap.parse_args()
    out, ok = {}, True
    for app in APPS:
        if a.only and a.only.lower() != app.__name__.lower():
            continue
        entry: dict = {"its own way to stop": app.how, "described at": app.source}
        for waits in (False, True) if app is not Smolagents else (False,):
            kind = "async tool" if waits else "ordinary tool"
            entry[kind] = {w: kept("framework_stops", f"{app.__name__}-{int(waits)}{int(b)}-{a.runs}", lambda b=b, app=app, waits=waits: measure(app, waits, b, a.runs, a.workers))   # type: ignore[misc]
                           for w, b in (("own stop", False), ("with the brain", True))}
            o, b = entry[kind]["own stop"], entry[kind]["with the brain"]
            ok &= b["runs with a late effect after the stop returned"] == 0 and b["by force"] == 0 and b["runs"] >= a.runs
            print(f"{app.label():28s} {kind:14s} own stop: late effect after the run had ended in {o['runs with a late effect after the run had ended']}/{o['runs that ended within 2 s']}"
                  f" (ended {o['runs that ended within 2 s']}/{o['runs']}), after the call in {o['runs with a late effect after the stop returned']}/{o['runs']}"
                  f" | brain: {b['runs with a late effect after the stop returned']}/{b['runs']}, back in {b['ms until the stop returned'].get('median')} ms", flush=True)
        out[app.label()] = entry
    res = {"passed": ok and a.runs >= 100 and not a.only, "runs each": a.runs, "tool": f"waits {1000 * WAIT:.0f} ms, then writes one file", "frameworks": out}
    if a.runs >= 100 and not a.only:
        print("Saved:", save("framework_stops", res))
    print("PASS" if res["passed"] else "trial only" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    json.dumps({})
    sys.exit(main())
