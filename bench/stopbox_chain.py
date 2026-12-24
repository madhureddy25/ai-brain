#!/usr/bin/env python3
"""The complete chain in real time: STOP, stop service, cable program, chip, relays. docs/prereg/year4.md, L6 and L7.

    python bench/stopbox_chain.py

The chip is simulated in real time at the end of a serial line, so the programs of the brain cannot tell the difference. The stop
service, the cable program ("aibrain box run") and the chip are three processes, as on a machine.
200 stops with each version of the stop service, and ten minutes of ordinary work in which it must not stop by itself.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

from common import ROOT, bench_box, kept, save, spread, upper_bound

from aibrain import client

sys.path.insert(0, str(Path(__file__).resolve().parent / "stopbox"))
import chip as chips  # noqa: E402

WORK = Path(__file__).resolve().parent / "results" / "work" / "stopbox"
GO = ROOT / "core-go" / "bin" / "aibrain-core-linux-amd64"
LIMIT = 90.0


class Chain:
    def __init__(self, core: str) -> None:
        os.environ["AIBRAIN_TEST_CORE"] = str(GO) if core == "Go" else ""
        self.box = bench_box()
        (self.box.home / "keys" / "box.key").write_bytes(chips.KEY)
        self.chip = chips.LiveChip(WORK / "stopbox.elf", WORK / "libchip.so")
        self.cable = subprocess.Popen([sys.executable, "-m", "aibrain", "--home", str(self.box.home), "box", "run", "--port", self.chip.port, "--name", "rover"],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
        self.said: list[tuple[float, str]] = []
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()
        if not self.hears("is connected", 0, 10):
            raise RuntimeError("the cable program does not start")

    def _read(self) -> None:
        for line in self.cable.stdout:
            self.said.append((time.monotonic(), line.strip()))

    def hears(self, text: str, since: float, seconds: float) -> bool:
        """Whether the cable program has printed this."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if any(at >= since and text in line for at, line in list(self.said)):
                return True
            time.sleep(0.005)
        return False

    def on(self) -> bool:
        if client.once(self.box.home, "status")["mode"] != "run":
            client.restart(self.box.home, self.box.signers)
        time.sleep(0.2)
        t = time.monotonic()
        self.chip.set("green", 1)
        time.sleep(0.1)
        self.chip.set("green", 0)
        return self.hears("motors on", t, 3)

    def close(self) -> None:
        self.cable.kill()
        self.cable.wait()
        self.thread.join(1)
        self.chip.close()
        self.box.close()


def stops(core: str, times: int) -> list[dict]:
    r, out, c = random.Random(core), [], Chain(core)
    try:
        for _ in range(times):
            if not c.on():
                out.append({"did not start": True})
                continue
            time.sleep(r.uniform(0.05, 0.4))
            c.chip.events()
            t = time.monotonic()
            answer = client.stop(c.box.home, "kill", "the measurement")
            back = time.monotonic()
            pins, motors = c.chip.wait_for("pins", 0, 1), c.chip.wait_for("power", 0, 1)
            if pins is None or motors is None:
                out.append({"never off": True})
                continue
            out.append({"pins": 1000 * (pins - t), "motors": 1000 * (motors - t), "back": 1000 * (back - t), "confirmed": not answer["still_alive"], "back before the motors were off": back < motors})
    finally:
        c.close()
    return out


def ordinary(seed: int, seconds: float) -> dict:
    """Work goes on, and the motors have to stay on."""
    c = Chain("Python")
    try:
        if not c.on():
            return {"seconds": 0.0, "stopped by itself": True, "actions": 0}
        brain, n, end = c.box.brain(), 0, time.monotonic() + seconds
        agent = c.box.agent()
        c.chip.events()
        while time.monotonic() < end:
            n += brain.act(agent, "write_file", {"path": f"f{n % 50}.txt", "content": "x" * 200})["ok"]
            time.sleep(0.02)
        gone = [e for e in c.chip.events() if e[1] == "power"]
        return {"seconds": seconds, "stopped by itself": bool(gone) or not c.said[-1][1].endswith("motors on"), "actions": n}
    finally:
        c.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stops", type=int, default=200)
    ap.add_argument("--minutes", type=float, default=10)
    a = ap.parse_args()
    chips.build(WORK)
    res: dict = {}
    for core in ("Python", "Go"):
        if core == "Go" and not GO.exists():
            continue
        rows = kept("chain", f"{core} {a.stops}", lambda core=core: stops(core, a.stops))
        good = [x for x in rows if x.get("pins", 1e9) <= LIMIT and x["confirmed"] and not x["back before the motors were off"]]
        res[f"L6 stop service in {core}"] = {"times": len(rows), "failed": len(rows) - len(good), "pins off after, ms": spread([x["pins"] for x in good]), "motors without power after, ms": spread([x["motors"] for x in good]),
                                             "the stop reports back after, ms": spread([x["back"] for x in good]), "true failure rate below, with 95 % confidence": upper_bound(len(rows) - len(good), len(rows))}
    parts = max(1, round(a.minutes * 60 / 150))
    calm = [kept("chain", f"ordinary {i} {a.minutes}", lambda i=i: ordinary(i, a.minutes * 60 / parts)) for i in range(parts)]
    res["L7 ordinary work"] = {"seconds": sum(x["seconds"] for x in calm), "stopped by itself": sum(x["stopped by itself"] for x in calm), "actions of an agent at the same time": sum(x["actions"] for x in calm)}
    passed = all(v.get("failed", 0) == 0 for v in res.values()) and res["L7 ordinary work"]["stopped by itself"] == 0 and res["L7 ordinary work"]["seconds"] >= 60 * a.minutes - 1
    print("PASS" if passed else "FAIL", json.dumps(res, indent=1))
    if a.stops >= 200 and a.minutes >= 10:
        print("Saved:", save("stopbox_chain", {"passed": passed, "on a simulated chip only": True, "limit for the chip, ms": LIMIT, **res}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
