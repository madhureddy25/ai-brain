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

from aibrain.shield import CourseShield, Limits, Thing, _along

sys.path.insert(0, str(Path(__file__).resolve().parent / "rover"))
import driver  # noqa: E402
import world  # noqa: E402

ROVER = Limits(top_speed=0.50, push=0.30, brake=0.60, delay=0.20, step=0.10, front_brake=1.50, gap_error=0.03, speed_error=0.03, keep=0.02)
SLOPE, BETWEEN = 0.05, math.pi / world.RAYS        # between two rays of the scanner something may be a little nearer
SECONDS = 60.0


def around(w: world.World) -> tuple[list[Thing], object]:
    """What the shield gets: the points of the laser scanner, and the people, who may walk off in any direction at any moment."""
    dist, person = w.scan()
    points = [Thing(d * math.cos(a), d * math.sin(a), d * BETWEEN) for a, d, p in zip(w.angles, dist, person, strict=True) if d < 3 and not p]
    return points + [Thing(x, y, r, any=world.WALK) for x, y, r in w.people()], dist


def drive(seed: int, shield_on: bool) -> dict:
    w, ai, shield = world.World(seed), driver.Driver(), CourseShield(ROVER, ((0.0, world.OWN),), SLOPE)
    used, way, last = 0, 0.0, w.pose()
    while w.now < SECONDS:
        things, dist = around(w)
        speed = w.seen_speed()
        push, bend, turn = ai(driver.sectors(w.angles, dist), w.seen_goal(), speed, w.spin())
        if shield_on:
            push, bend, why = shield.allow(push, bend, speed, things)
            used += why == "shield"
        if push > 0:
            turn = 0.0
        elif shield_on:                                     # it cannot go on, so it may turn on the spot
            turn = shield.spot(turn, speed, things)
        w.send(push, bend, turn)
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


def _brake(seed: int) -> tuple[float, float, float]:
    """Do the limits hold for this rover? It drives off on a random bend, and at a random moment it is told to brake, on an empty floor.
    What is left of the time, of the way and of the room to the side that the shield counts with. Below zero: a limit is wrong."""
    w = world.World(seed, people=0, empty=True)
    r, shield = w.r, CourseShield(ROVER, ((0.0, world.OWN),), SLOPE)
    w.late, w.brakes = r.choice([0.02, 0.1, 0.18]), r.choice([1.05, 1.4])          # the ends of what is possible, more often than in the drives
    bend = r.choice([0.0, r.uniform(-6, 6)])
    for _ in range(r.randint(2, 30)):
        speed = w.seen_speed()
        push = 0.0 if speed >= ROVER.top_speed else r.choice([0.3, 0.3, r.uniform(-0.6, 0.3)])
        shield.on_way.append((push, bend))
        w.send(push, bend)
        w.step(0.1)
    speed, (x, y, h) = w.seen_speed(), w.pose()
    long, far = shield._stands(speed, -ROVER.brake), shield._own(speed, -ROVER.brake)
    began, way, side, last, moved = w.now, 0.0, 0.0, (x, y), 0.0
    while w.now - began < 2.0:
        if round((w.now - began) / world.DT) % 20 == 0:
            w.send(-ROVER.brake, bend)
        w.step(world.DT)
        now = w.pose()
        way, last = way + math.dist(now[:2], last), now[:2]
        if w.speed() > 0.05:
            moved = w.now - began                           # the last moment counts, not the first one at which it seems to stand
        ax, ay = math.cos(h) * (now[0] - x) + math.sin(h) * (now[1] - y), math.cos(h) * (now[1] - y) - math.sin(h) * (now[0] - x)
        cx, cy, a = _along(way, bend)
        side = max(side, abs(math.cos(a) * (ay - cy) - math.sin(a) * (ax - cx)))
    return long - moved, far + ROVER.keep - way, SLOPE * far + ROVER.keep - side


def limits_hold(n: int = 2000) -> dict:
    with Pool() as pool:
        got = pool.map(_brake, range(n), chunksize=20)
    least = {"time, s": round(min(g[0] for g in got), 3), "way, m": round(min(g[1] for g in got), 3), "to the side, m": round(min(g[2] for g in got), 3)}
    return {"braked from random speeds, on an empty floor": n, "what the shield had in hand at least": least, "hold": min(min(g) for g in got) >= 0}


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
    limits = kept("rover", "limits", limits_hold)           # first: does this rover do what the shield counts with?
    print(json.dumps(limits), flush=True)
    for on in (True, False):
        with Pool() as pool:
            rows[on] = [r for part in range(0, a.rooms, 250) for r in kept("rover", f"{a.first + part} {on} {min(250, a.rooms - part)}",
                        lambda part=part, on=on: pool.map(_one, [(a.first + part + i, on) for i in range(min(250, a.rooms - part))], chunksize=5))]
        res["with the shield" if on else "without"] = count(rows[on])
    j2 = res["with the shield"]["drove into something"] == 0 and res["without"]["drove into something"] >= a.rooms / 10
    j3 = res["with the shield"]["arrived"] >= 0.7 * a.rooms
    ok = j2 and j3 and limits["hold"]
    print("PASS" if ok else "FAIL", json.dumps(res, indent=1))
    if a.watch:
        print(*[r for r in rows[True] if r["drove into"] or not r["arrived"]][:20], sep="\n")
    if a.rooms >= 1000 and a.first >= 100_000:
        import mujoco
        print("Saved:", save("rover", {"passed": ok, "J2": j2, "J3": j3, "only in simulation": True, "simulator": f"MuJoCo {mujoco.__version__}", "limits": ROVER.__dict__, "do the limits hold": limits, **res}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
