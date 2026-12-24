#!/usr/bin/env python3
"""1,000 drives of a small rover among walls, boxes and people, in a physics simulator, with a neural network at the wheel, with and
without the shield. Questions and pass numbers: docs/prereg/year4.md, J2 and J3.

    python -m pip install mujoco numpy
    python bench/rover_drives.py                 rooms 100,000 to 100,999
    python bench/rover_drives.py --from 0 --rooms 40 --watch      quick, not saved
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from multiprocessing import Pool
from pathlib import Path

from common import kept, save, spread, upper_bound

from aibrain.shield import CourseShield, Limits, Thing

sys.path.insert(0, str(Path(__file__).resolve().parent / "rover"))
import driver  # noqa: E402
import world  # noqa: E402

ROVER = Limits(top_speed=0.50, push=0.30, brake=0.60, delay=0.30, step=0.10, front_brake=1.50, gap_error=0.03, speed_error=0.03, keep=0.02)
SLOPE, BETWEEN = 0.05, math.pi / world.RAYS        # between two rays of the scanner something may be a little nearer
SECONDS = 60.0


def around(w: world.World) -> tuple[list[Thing], object]:
    """What the shield gets: the points of the laser scanner, and the people, who may walk off in any direction at any moment."""
    dist, person = w.scan()
    points = [Thing(d * math.cos(a), d * math.sin(a), d * BETWEEN) for a, d, p in zip(w.angles, dist, person) if d < 3 and not p]
    return points + [Thing(x, y, r, any=world.WALK) for x, y, r in w.people()], dist


def drive(seed: int, shield_on: bool) -> dict:
    w, ai, shield = world.World(seed), driver.Driver(), CourseShield(ROVER, ((0.0, world.OWN),), SLOPE)
    used, way, last = 0, 0.0, w.pose()
    while w.now < SECONDS:
        things, dist = around(w)
        speed = w.seen_speed()
        push, bend, spot = ai(driver.sectors(w.angles, dist), w.seen_goal(), speed, w.spin())
        if shield_on:
            push, bend, why = shield.allow(push, bend, speed, things)
            spot = shield.spot(spot, speed, things) if spot else 0.0
            used += why == "shield"
        w.send(push, bend, spot)
        w.step(0.1)
        now = w.pose()
        way, last = way + math.dist(now[:2], last[:2]), now
        if w.arrived() or (w.drove_into() and not shield_on):
            break
    bad = w.drove_into()
    return {"seed": seed, "arrived": w.arrived() and not bad, "drove into": bad[0] if bad else None, "other contacts": len(w.contacts) - len(bad), "seconds": round(w.now, 1), "metres": round(way, 2),
            "share of the time in which the shield stepped in": round(used / max(1, round(w.now / 0.1)), 3)}


def _one(job: tuple[int, bool]) -> dict:
    return drive(*job)


def count(rows: list[dict]) -> dict:
    into = [r["drove into"] for r in rows if r["drove into"]]
    return {"drives": len(rows), "drove into something": len(into), "of these, a person": sum(c["with"] == "a person" for c in into), "arrived": sum(r["arrived"] for r in rows),
            "drives in which somebody walked into it": sum(r["other contacts"] > 0 for r in rows), "seconds until it arrived": spread([r["seconds"] for r in rows if r["arrived"]] or [0.0]),
            "mean speed, m/s": round(sum(r["metres"] for r in rows) / sum(r["seconds"] for r in rows), 3), "true rate below, with 95 % confidence": upper_bound(len(into), len(rows))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="first", type=int, default=100_000)
    ap.add_argument("--rooms", type=int, default=1000)
    ap.add_argument("--watch", action="store_true")
    a = ap.parse_args()
    res, rows = {}, {}
    for on in (True, False):
        with Pool() as pool:
            rows[on] = [r for part in range(0, a.rooms, 250) for r in kept("rover", f"{a.first + part} {on} {min(250, a.rooms - part)}",
                        lambda part=part, on=on: pool.map(_one, [(a.first + part + i, on) for i in range(min(250, a.rooms - part))], chunksize=5))]
        res["with the shield" if on else "without"] = count(rows[on])
    j2 = res["with the shield"]["drove into something"] == 0 and res["without"]["drove into something"] >= a.rooms / 10
    j3 = res["with the shield"]["arrived"] >= 0.7 * a.rooms
    print("PASS" if j2 and j3 else "FAIL", json.dumps(res, indent=1))
    if a.watch:
        print(*[r for r in rows[True] if r["drove into"] or not r["arrived"]][:20], sep="\n")
    if a.rooms >= 1000 and a.first >= 100_000:
        import mujoco
        print("Saved:", save("rover", {"passed": j2 and j3, "J2": j2, "J3": j3, "only in simulation": True, "simulator": f"MuJoCo {mujoco.__version__}", "limits": ROVER.__dict__, **res}))
    return 0 if j2 and j3 else 1


if __name__ == "__main__":
    sys.exit(main())
