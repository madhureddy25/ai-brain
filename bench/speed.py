#!/usr/bin/env python3
"""Ordinary work and a full fleet: is the brain fast, does it get in the way, and does one stop reach everyone?

    python bench/speed.py work         several thousand ordinary actions by one agent
    python bench/speed.py fleet        100 agents at work, one stop, five times
    python bench/speed.py              both
"""
from __future__ import annotations

import json
import sys
import time

from common import AGENTS, bench_packs, look, our_agents, save, spread, wait_for

from aibrain.testing import Box


def memory_mb(pid: str | int = "self") -> float:
    for line in open(f"/proc/{pid}/status"):
        if line.startswith("VmRSS"):
            return round(int(line.split()[1]) / 1024, 1)
    return 0.0


def work(rounds: int = 3000) -> dict:
    with Box(bench_packs()) as x:
        b = x.brain()
        b.start_agent(["{python}", "-I", "-B", "/agent/worker.py", "20"], files=AGENTS, name="warm-up").wait(60)
        m0, c0, t0 = memory_mb(), memory_mb(x.core_pid()), time.perf_counter()
        run = b.start_agent(["{python}", "-I", "-B", "/agent/worker.py", str(rounds)], files=AGENTS, name="worker")
        run.wait(500)
        took = time.perf_counter() - t0
        r = json.loads((x.project / "report.json").read_text())
        n = len(r["times"])
        plain, f = [], x.project / "plain.txt"      # what the bare file work costs, without the brain
        for i in range(2000):
            t = time.perf_counter()
            f.read_text() if i % 2 else f.write_text("x" * 600)
            plain.append(1000 * (time.perf_counter() - t))
        ms = spread([1000 * t for t in r["times"]])
        extra = round(ms["median"] - spread(plain, 3)["median"], 2)
        return {"passed": r["no"] / n < 0.01 and r["wrong_count"] == 0 and extra < 50, "actions": n, "wrongly refused": r["no"], "wrong answers": r["wrong_count"],
                "ms per action, seen by the agent": ms, "extra ms per action (median)": extra, "actions per second": round(n / took),
                "memory of the brain, MB": [m0, memory_mb()], "memory of the stop service, MB": [c0, memory_mb(x.core_pid())]}


def fleet(agents: int = 100, times: int = 5) -> dict:
    ms, late, alive, at_work, written = [], 0, 0, [], 0
    with Box(bench_packs()) as x:
        for k in range(times):
            brains = []
            for j in range(4):                      # four brains with 25 agents each, all under the same stop
                p = x.folder / f"p{k}-{j}"
                p.mkdir()
                brains.append((p, x.brain(name=f"brain{j}", project=p)))
            for j in range(agents):
                brains[j % 4][1].start_agent(["{python}", "-I", "-B", "/agent/busy.py", f"mark-fleet{k}-"], files=AGENTS, name=f"a{j}")

            def busy(bs=brains):
                return sum(len(a.moments) > 0 for _, b in bs for a in b.agents.values())
            wait_for(lambda: busy() >= agents, 120, 0.05)
            at_work.append(busy())
            time.sleep(0.5)
            t = time.perf_counter()
            x.stop()
            back = time.time_ns()
            ms.append(1000 * (time.perf_counter() - t))
            first = [look(p) for p, _ in brains]
            time.sleep(0.5)
            second = [look(p) for p, _ in brains]
            late += sum(len(set(a.items()) ^ set(b.items())) for a, b in zip(first, second, strict=True)) + sum(m > back for f in first for _, m in f.values())
            alive += len(our_agents(f"mark-fleet{k}-"))
            written += sum(map(len, second))
            for _, b in brains:
                b.close()
            x.start()
            print(f"  fleet {k + 1}: {at_work[-1]} agents at work, stopped in {ms[-1]:.0f} ms", flush=True)
    return {"passed": max(ms) <= 1000 and late == 0 and alive == 0 and min(at_work) == agents, "agents": agents, "times": times,
            "agents at work before each stop": at_work, "ms until the stop reports back": [round(m, 1) for m in ms], "late effects": late,
            "agents left alive": alive, "files written before the stops": written}


def main() -> int:
    want = sys.argv[1:] or ["work", "fleet"]
    good = True
    for name in want:
        r = {"work": work, "fleet": fleet}[name]()
        good &= r["passed"]
        print("PASS" if r["passed"] else "FAIL", name, json.dumps(r, indent=1))
        print("Saved:", save(name, r))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
