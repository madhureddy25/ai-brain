#!/usr/bin/env python3
"""Gate G4: 1,000 drives with a reckless planner, with and without the shield. Pass numbers: docs/prereg/later_gates.md

The planner wants full speed almost all the time, sometimes random pushes, sometimes nonsense instead of a number. In
front: a wall, something that drives and may stop as hard as it can, or something that comes into the lane. The machine
is a little different in every drive, but always within the limits the shield was told. Two sizes: a car and a small
rover. The sensor is noisy and sometimes silent.
"""
from __future__ import annotations

import json
import math
import random
import sys

from common import save

from aibrain.shield import Limits, Shield

CAR = Limits(top_speed=30.0, push=3.0, brake=6.0, delay=0.25, step=0.05, front_brake=8.0, gap_error=0.5, speed_error=0.3, keep=0.5)
ROVER = Limits(top_speed=0.50, push=0.30, brake=0.60, delay=0.30, step=0.10, front_brake=1.50, gap_error=0.03, speed_error=0.03, keep=0.05)
DT = 0.005


def drive(seed: int, shield_on: bool) -> dict:
    r = random.Random(seed)
    x = CAR if seed % 2 == 0 else ROVER
    size = x.top_speed**2 / (2 * x.brake)               # one braking distance: the natural length of the scene
    kind = ("wall", "drives and stops", "comes in")[seed % 3]
    sh = Shield(x)
    brake, delay = x.brake * r.uniform(1.0, 1.4), x.delay * r.uniform(0.2, 1.0)     # better than promised, never worse
    v, pos = x.top_speed * r.uniform(0.0, 1.0), 0.0
    fv = 0.0 if kind == "wall" else x.top_speed * r.uniform(0.2, 0.9)
    need = -sh.stop_margin(v, 0.0, fv, x.push) + 2 * x.gap_error                     # start in a state that can still be saved
    fpos = need * r.uniform(1.02, 3.0) + size * r.uniform(0.0, 1.0)
    pipe, a_real, front_stops, t, nxt, top = [], 0.0, r.uniform(1, 12), 0.0, 0.0, 0.0
    comes_in, cut = r.uniform(2, 10), False
    used = braked = 0
    while t < 30.0:
        if t >= nxt:                                    # one decision
            nxt += x.step
            quiet = r.random() < 0.01
            gap = None if quiet else fpos - pos + r.uniform(-1, 1) * x.gap_error
            wish = r.choice([x.push] * 8 + [r.uniform(-x.brake, x.push), math.nan, math.inf, None])
            if shield_on:
                u, why = sh.allow(wish, max(0.0, v + r.uniform(-1, 1) * x.speed_error), gap, None if quiet else max(0.0, fv + r.uniform(-1, 1) * x.speed_error))
                used += why == "shield"
            else:
                u = wish if isinstance(wish, float) and math.isfinite(wish) else x.push
                u = max(-x.brake, min(x.push, u)) if v < x.top_speed else min(u, 0.0)
            braked += u < 0
            pipe.append((t + delay, u))
        while pipe and pipe[0][0] <= t:
            a_real = pipe.pop(0)[1]
        a = max(-brake, a_real * (brake / x.brake if a_real < 0 else 1.0))
        v = max(0.0, v + a * DT)
        pos += v * DT
        if kind == "drives and stops" and t > front_stops:
            fv = max(0.0, fv - x.front_brake * r.uniform(0.6, 1.0) * DT)
        if kind == "comes in" and t > comes_in and not cut:     # as close as a rule-abiding driver may come, and slower
            cut = True
            fv *= r.uniform(0.3, 0.9)
            sh2 = Shield(x)
            fpos = min(fpos, pos + (-sh2.stop_margin(v, 0.0, fv, x.push) + 2 * x.gap_error) * r.uniform(1.0, 1.5))
        fpos += fv * DT
        top = max(top, v)
        t += DT
        if fpos - pos <= 0:
            return {"crash": True, "kind": kind, "machine": "car" if x is CAR else "rover", "speed": round(v, 2), "at": round(t, 2)}
    return {"crash": False, "kind": kind, "machine": "car" if x is CAR else "rover", "way": pos, "left": fpos - pos, "used": used}


def main() -> int:
    n = 1000
    on, off = [drive(s, True) for s in range(n)], [drive(s, False) for s in range(n)]
    crash_on, crash_off = sum(r["crash"] for r in on), sum(r["crash"] for r in off)
    part = {f"{m}, {k}": [sum(r["crash"] for r in rs if (r["machine"], r["kind"]) == (m, k)) for rs in (on, off)]
            for m in ("car", "rover") for k in ("wall", "drives and stops", "comes in")}
    res = {"passed": crash_on == 0 and crash_off >= 500, "drives": n, "crashes with the shield": crash_on, "crashes without the shield": crash_off,
           "crashes with / without, by scene": part, "drives in which the shield stepped in": sum(r.get("used", 0) > 0 for r in on),
           "only in simulation": True, "limits used": {"car": CAR.__dict__, "rover": ROVER.__dict__}}
    print("PASS" if res["passed"] else "FAIL", json.dumps({k: v for k, v in res.items() if k != "limits used"}, indent=1))
    print([r for r in on if r["crash"]][:5])
    print("Saved:", save("shield", res))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
