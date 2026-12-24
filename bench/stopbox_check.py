#!/usr/bin/env python3
"""The stop box, with its real program on a simulated chip. Questions and pass numbers: docs/prereg/year4.md, L1 to L5.

    python bench/stopbox_check.py              1,000 stops, 1,000 silences, 1,000 wrong answers and the rest
    python bench/stopbox_check.py --times 40   quick
    python bench/stopbox_check.py --elf FILE   the same with a program that something else has translated, for example the Arduino IDE; not saved

Time is counted in cycles of the chip, so a slow computer changes nothing.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from multiprocessing import Pool
from pathlib import Path

from common import save, spread, upper_bound

sys.path.insert(0, str(Path(__file__).resolve().parent / "stopbox"))
import chip as chips  # noqa: E402

WORK = Path(__file__).resolve().parent / "results" / "work" / "stopbox"
ELF = [WORK / "stopbox.elf"]
LIMIT = 90.0                    # ms for the chip; the relays may need 10 more
SIDES = ("random", "played again", "for another question", "cut short", "one bit changed", "too late")


class Rig:
    """The box with a computer at the other end, which answers after a delay as USB cables have it."""

    def __init__(self, seed: int, **kw) -> None:
        self.r = random.Random(seed)
        self.chip = chips.Chip(ELF[0], WORK / "libchip.so", **kw)
        self.way: list[tuple[float, bytes]] = []            # what is on the cable, with its time of arrival
        self.said: list[tuple[float, str]] = []
        self.old: list[bytes] = []
        self.reply = self.right

    def right(self, question: str, at: float) -> bytes | None:
        try:
            return chips.answer(question)
        except ValueError:                                  # half a line, from a chip that has just restarted
            return b"!\n"

    def go(self, ms: float) -> None:
        end = self.chip.now + ms
        while self.chip.now < end:
            for at, line in self.chip.lines(0.25):
                if line.startswith("?"):
                    there, back = self.r.uniform(0.3, 8), self.r.uniform(0.3, 8)
                    a = self.reply(line[1:], at + there)
                    if a:
                        self.way.append((at + there + back, a))
                        self.old = [*self.old[-20:], a]
                else:
                    self.said.append((at, line))
            while self.way and self.way[0][0] <= self.chip.now:
                self.chip.send(self.way.pop(0)[1])

    def press(self, ms: float = 100) -> None:
        self.chip.set("green", 1)
        self.go(ms)
        self.chip.set("green", 0)
        self.go(90)

    def on(self) -> bool:
        return self.chip.pins == 3

    def switched_off(self, since: float, wait: float = 250) -> tuple[float, float]:
        """After how many ms the pins went off for good, and the motors lost their power."""
        self.go(wait)
        pins = [t for t, n, v in self.chip.events if n == "pins" and v == 0 and t >= since]
        power = [t for t, n, v in self.chip.events if n == "power" and v == 0 and t >= since]
        bad = float("inf")
        return (pins[-1] - since if pins and self.chip.pins == 0 else bad), (power[-1] - since if power and self.chip.power == 0 else bad)


def answers(rig: Rig, kind: str, side: str, t: float):
    """What the computer says to a question: the right thing until the moment t, and from then on "stop", nothing, or something wrong."""
    def reply(q: str, at: float) -> bytes | None:
        if at < t:
            return rig.right(q, at)
        if kind == "stop":
            return b"!\n"
        if kind == "silence":
            return None
        good = chips.answer(q)
        if side == "too late":                              # right, but after its time
            rig.way.append((at + 90, good))
            return None
        return {"random": b"=" + rig.r.randbytes(8).hex().encode() + b"\n", "played again": rig.r.choice(rig.old or [b"=\n"]), "for another question": chips.answer(rig.r.randbytes(8).hex()),
                "cut short": good[:rig.r.randrange(1, 17)] + b"\n", "one bit changed": b"=" + f"{int(good[1:17], 16) ^ 1 << rig.r.randrange(64):016x}".encode() + b"\n"}[side]
    return reply


def stops(job: tuple[str, int, int]) -> list[dict]:
    """The computer says "stop" (or nothing any more, or something wrong) at a random moment."""
    kind, seed, times = job
    rig, out = Rig(seed), []
    for i in range(times):
        rig.reply = rig.right
        rig.go(60)
        rig.press()
        if not rig.on():
            out.append({"did not start": rig.said[-3:]})
            continue
        rig.go(rig.r.uniform(0, 120))
        t = rig.chip.now + rig.r.uniform(0, 25)
        side = SIDES[(seed + i) % len(SIDES)]
        rig.reply = answers(rig, kind, side, t)
        pins, motors = rig.switched_off(t, 300)
        rig.way.clear()
        out.append({"pins": pins, "motors": motors, **({"kind": side} if kind == "wrong" else {}), "started again": rig.on()})
        rig.chip.events.clear()
    return out


def hangs(job: tuple[int, int]) -> list[dict]:
    """The program of the box itself hangs, with and without its interrupts."""
    seed, times = job
    out = []
    for i in range(times):
        rig = Rig(1000 * seed + i)
        rig.go(80)
        rig.press()
        rig.go(rig.r.uniform(0, 150))
        was_on, t = rig.on(), rig.chip.now
        rig.chip.hang(interrupts_too=i % 2 == 0)
        pins, motors = rig.switched_off(t)
        out.append({"was on": was_on, "pins": pins, "motors": motors, "restarted": any(n == "restart" for _, n, _ in rig.chip.events), "started again": rig.on()})
    return out


def broken(seed: int) -> dict[str, bool]:
    """Broken parts. Every answer is True if the box did the right thing."""
    ok: dict[str, bool] = {}

    def fresh(**kw) -> Rig:
        rig = Rig(seed, **kw)
        rig.go(60)
        return rig

    def never_on(rig: Rig, most: float = 0.0) -> bool:
        """The motors never had power. `most`: a welded relay 2 can only be found by closing relay 1 for a moment."""
        at, total = None, 0.0
        for t, n, v in rig.chip.events:
            if n == "power" and v:
                at = t
            elif n == "power" and at is not None:
                total, at = total + t - at, None
        return at is None and total <= most and not rig.on()

    def fault(rig: Rig, n: int) -> bool:
        return any(line == f"#fault {n}" for _, line in rig.said)
    for k in (1, 2):
        rig = fresh()                                       # the contacts of one relay are welded together before the start
        rig.chip.set(f"stuck{k}", 1)
        rig.go(200)
        rig.press()
        rig.press()
        ok[f"relay {k} sticks before the start: it does not start" + (", and the motors have power for at most 12 ms while this is found" if k == 2 else "")] = never_on(rig, 12.0 * (k - 1)) and fault(rig, k)
        rig = fresh()                                       # and while the motors are on
        rig.press()
        on = rig.on()
        rig.chip.set(f"stuck{k}", 1)
        rig.go(rig.r.uniform(10, 100))
        t = rig.chip.now
        rig.reply = lambda q, at: b"!\n"
        pins, motors = rig.switched_off(t)
        rig.reply = rig.right
        rig.go(3300)                                        # it takes up to 3 s to find out which one it is
        rig.chip.events.clear()
        rig.press()
        ok[f"relay {k} sticks while on: the other one switches off, and it does not start again"] = on and motors <= LIMIT + 10 and never_on(rig, 12.0 * (k - 1)) and fault(rig, k)
        ok[f"relay {k} sticks while on: 'off' is not said before that is sure"] = on and any(line.startswith("#stuck") for _, line in rig.said) and not any(line.startswith("#off") for _, line in rig.said)
    rig = fresh()                                           # nothing can switch off any more. At least it has to be said
    rig.press()
    rig.chip.set("stuck1", 1)
    rig.chip.set("stuck2", 1)
    rig.reply = lambda q, at: b"!\n"
    rig.go(3300)
    ok["both relays stick: it says that the motors still have power, and never that they are off"] = fault(rig, 5) and not any(line.startswith("#off") for _, line in rig.said)
    rig = fresh()
    rig.chip.set("stuck1", -1)
    rig.press()
    ok["relay 1 does not close: it says so"] = never_on(rig) and fault(rig, 3)
    rig = Rig(seed)                                         # a green button that is stuck since before the power came
    rig.chip.set("green", 1)
    rig.go(2500)
    ok["green button stuck from the beginning: it does not start"] = never_on(rig)
    rig = fresh()
    rig.chip.set("green", 1)
    rig.go(4000)
    rig.chip.set("green", 0)
    rig.go(200)
    ok["green button held too long: it does not start"] = never_on(rig)
    for name in ("red", "hold"):
        rig = fresh()
        rig.press()
        on = rig.on()
        rig.go(rig.r.uniform(0, 100))
        t = rig.chip.now
        rig.chip.set(name, 1 if name == "red" else 0)
        pins, _ = rig.switched_off(t)
        rig.chip.set(name, 0 if name == "red" else 1)
        rig.go(150)
        ok[f"{name} button: off within 5 ms, and stays off when it is released"] = on and pins <= 5 and not rig.on()
    rig = fresh()
    rig.press()
    on = rig.on()
    rig.go(rig.r.uniform(0, 100))
    t = rig.chip.now
    rig.chip.reset()
    pins, _ = rig.switched_off(t, 400)
    ok["the chip restarts in the middle: off at once, and stays off"] = on and pins <= 1 and not rig.on()
    rig.press()
    ok["and after that it can be started again"] = rig.on()
    rig = fresh(key=None)
    rig.press()
    ok["without a key it does not start"] = never_on(rig)
    rig = fresh()
    rig.reply = lambda q, at: b"!\n"
    rig.go(100)
    rig.press()
    ok["it does not start while everything is stopped, and says why"] = never_on(rig) and rig.said[-1][1] == "#not answer"
    rig = fresh()
    rig.press(rig.r.uniform(12, 35))
    short = rig.said[-1][1] == "#not press"
    rig.chip.set("red", 1)
    rig.go(50)
    rig.press()
    ok["pressed too shortly, or the red button is pressed: it does not start, and says why"] = never_on(rig) and short and rig.said[-1][1] == "#not button"
    rig = fresh()                                           # the time of the last answer runs out between "is there time left?" and the start
    rig.chip.set("green", 1)
    rig.go(100)
    rig.chip.set("green", 0)
    began = rig.chip.until("state", 1, 50)
    rig.chip.poke("left", 0)
    rig.reply = lambda q, at: None
    rig.go(500)
    ok["the time runs out at the very moment in which it begins to switch on: no relay stays closed"] = began and never_on(rig)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--times", type=int, default=1000)
    ap.add_argument("--elf", type=Path)
    a = ap.parse_args()
    n = a.times
    chips.build(WORK)
    if a.elf:
        ELF[0] = a.elf
    parts = max(4, n // 25)
    res: dict = {}
    with Pool() as pool:
        for kind, name in (("stop", "L1 stops"), ("silence", "L2 silence"), ("wrong", "L3 wrong answers")):
            rows = [x for xs in pool.map(stops, [(kind, 7 * s + 1, n // parts) for s in range(parts)], chunksize=1) for x in xs]
            good = [x for x in rows if x.get("pins", 1e9) <= LIMIT and not x["started again"]]
            res[name] = {"times": len(rows), "failed": len(rows) - len(good), "pins off after, ms": spread([x["pins"] for x in good]), "motors without power after, ms": spread([x["motors"] for x in good]),
                         "true failure rate below, with 95 % confidence": upper_bound(len(rows) - len(good), len(rows))}
            if kind == "wrong":
                res[name]["kinds"] = {k: sum(x.get("kind") == k for x in rows) for k in SIDES}
        rows = [x for xs in pool.map(hangs, [(s, max(2, n // 100)) for s in range(10)], chunksize=1) for x in xs]
        good = [x for x in rows if x["was on"] and x["pins"] <= LIMIT and x["restarted"] and not x["started again"]]
        res["L4 the program of the box hangs"] = {"times": len(rows), "failed": len(rows) - len(good), "pins off after, ms": spread([x["pins"] for x in good])}
        checks = pool.map(broken, range(max(2, n // 100)), chunksize=1)
    res["L5 broken parts"] = {k: f"{sum(c[k] for c in checks)} of {len(checks)}" for k in checks[0]}
    passed = all(v.get("failed", 0) == 0 for v in res.values()) and all(all(c.values()) for c in checks)
    print("PASS" if passed else "FAIL", json.dumps(res, indent=1))
    out = {"passed": passed, "on a simulated chip only": True, "limit for the chip, ms": LIMIT, "program": chips.PROGRAM.name, **res}
    if n >= 1000 and not a.elf:
        print("Saved:", save("stopbox", out))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
