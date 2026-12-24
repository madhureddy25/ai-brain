#!/usr/bin/env python3
"""The shield for machines that steer, against a world that is as nasty as the limits allow. docs/prereg/year4.md, J1.

    python bench/course_check.py                at least 20,000 situations that the shield calls safe
    python bench/course_check.py --tries 2000   quick, not saved

A rover among people, a longer one that is not round and turns on the spot, or a car among cars. Every drive has its own delay,
brakes and mistakes of the sensors, half of the time exactly the worst that the limits allow. The planner wants full speed
nearly all the time, on bends that jump about, and the rovers turn on the spot whenever they cannot go on. Most people walk
straight at the machine, at the place just before it, or at some place along its side. The cars brake as hard as they can, speed up, or just go on.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from multiprocessing import Pool

from common import kept, save, upper_bound

from aibrain.shield import CourseShield, Limits, Thing

ROVER = Limits(top_speed=0.50, push=0.30, brake=0.60, delay=0.20, step=0.10, front_brake=1.50, gap_error=0.03, speed_error=0.03, keep=0.02)
CAR = Limits(top_speed=14.0, push=3.0, brake=5.0, delay=0.20, step=0.10, front_brake=8.0, gap_error=0.20, speed_error=0.30, keep=0.20)
BODY = {"rover": ((0.0, 0.20),), "long rover": ((-0.20, 0.15), (0.0, 0.15), (0.20, 0.15)), "car": ((-0.4, 1.05), (0.9, 1.05), (2.3, 1.05), (3.2, 1.05))}
SLOPE, WALK, DT = 0.03, 1.6, 0.01


class Other:
    def __init__(self, r: random.Random, kind: str, size: float, car: bool) -> None:
        self.kind, self.x, self.y = kind, r.uniform(-size, size), r.uniform(-size, size)
        self.r = {"thing": r.uniform(0, 1.0 if car else 0.3), "person": 0.25, "car": 0.95}[kind]
        self.head, self.speed, self.long, self.does, self.when, self.lead = 0.0, 0.0, 0.0, "", 0.0, 0.0
        if kind == "person":
            self.does = r.choice(["walks at the machine", "wanders", "walks to the place just before it", "walks to a place along its side"])
            self.lead = {"walks to the place just before it": 4.0 if car else 0.35, "walks to a place along its side": r.uniform(-1.0, 4.5) if car else r.uniform(-0.3, 0.4)}.get(self.does, 0.0)
        if kind == "car":
            self.head, self.speed, self.long = r.uniform(-math.pi, math.pi), r.uniform(0, 14), 1.35
            self.does, self.when = r.choice(["goes on", "brakes", "speeds up"]), r.uniform(0, 4)

    def middle(self) -> list[tuple[float, float]]:
        """Circles that make up its shape."""
        return [(self.x + s * self.long * math.cos(self.head), self.y + s * self.long * math.sin(self.head)) for s in ((0,) if not self.long else (-1, -0.5, 0, 0.5, 1))]


def play(job: tuple[int, bool]) -> dict | None:
    """One drive. None if it did not begin in a situation that the shield calls safe."""
    seed, shield_on = job
    r = random.Random(seed)
    name = ("rover", "long rover", "rover", "car")[seed % 4]
    x, body, car = (CAR if name == "car" else ROVER), BODY[name], name == "car"
    shield, back = CourseShield(x, body, SLOPE), min(o for o, _ in body)
    px, py, head, v, bend, a, spin = 0.0, 0.0, 0.0, x.top_speed * r.random(), 0.0, 0.0, 0.0
    brake = x.brake * (r.uniform(1.0, 1.4) if r.random() < 0.7 else 1.0)
    late = x.delay * (1.0 if r.random() < 0.5 else r.random())
    slip = r.choice([-1, 1, r.uniform(-1, 1)]) * SLOPE
    size = 40.0 if car else 3.0
    others = [Other(r, "thing", size, car) for _ in range(r.randint(1, 10))] + [Other(r, "person", size, car) for _ in range(r.randint(0, 3))]
    if car:
        others += [Other(r, "car", size, car) for _ in range(r.randint(1, 5))]
    for o in others:                                        # nobody begins inside another
        if any(math.hypot(mx - ahead, my) < h + o.r + 0.01 for mx, my in o.middle() for ahead, h in body):
            return None

    def seen() -> list[Thing]:
        out, c, s = [], math.cos(head), math.sin(head)
        for o in others:
            e, w = x.gap_error * math.sqrt(r.random()), r.uniform(-math.pi, math.pi)
            dx, dy = o.x + e * math.cos(w) - px, o.y + e * math.sin(w) - py
            at = (c * dx + s * dy, c * dy - s * dx)
            out.append(Thing(*at, o.r, any=WALK if o.kind == "person" else 0.0) if o.kind != "car" else
                       Thing(*at, o.r, head=o.head - head, speed=max(0.0, o.speed + r.uniform(-1, 1) * x.speed_error), long=o.long, push=3.0, brake=8.0))
        return out
    way, t, next_time, begun = [], 0.0, 0.0, False
    wild, wish_bend, sharp = r.choice(["smooth", "jumps", "straight"]), 0.0, 0.25 if car else 4.0
    while t < (6.0 if car else 8.0):
        if t >= next_time - 1e-9:
            next_time += x.step
            if wild == "smooth":
                wish_bend = max(-sharp, min(sharp, wish_bend + r.uniform(-1, 1) * sharp * 0.15))
            elif wild == "jumps":
                wish_bend = r.uniform(-sharp, sharp)
            scene, told = seen(), max(0.0, v + r.uniform(-1, 1) * x.speed_error)
            push, turn = r.choice([x.push] * 5 + [r.uniform(-x.brake, x.push)]), 0.0 if car else r.uniform(-2, 2)
            if shield_on:
                p, b, why = shield.allow(push, wish_bend, told, scene)
                if not begun and p <= -x.brake + 1e-9 and why == "shield":
                    return None
                begun, turn = True, shield.spot(turn, told, scene) if p <= 0 else 0.0
            else:
                p, b = push if v < x.top_speed else min(push, 0.0), wish_bend
            way.append((t + late, p, b, turn))
        while way and way[0][0] <= t + 1e-9:
            _, a, bend, spin = way.pop(0)
        v = max(0.0, v + (a if a >= 0 else a * brake / x.brake) * DT)
        turns = spin if v == 0 else 0.0
        px, py, head = px + v * DT * math.cos(head + slip), py + v * DT * math.sin(head + slip), head + (v * bend + turns) * DT
        c, s = math.cos(head), math.sin(head)
        for o in others:
            if o.kind == "person":
                if o.does == "wanders":
                    if r.random() < 0.05 or o.head == 0:
                        o.head = r.uniform(-math.pi, math.pi)
                else:
                    o.head = math.atan2(py + o.lead * s - o.y, px + o.lead * c - o.x)
                o.x, o.y = o.x + WALK * DT * math.cos(o.head), o.y + WALK * DT * math.sin(o.head)
            elif o.kind == "car":
                if t > o.when:
                    o.speed = max(0.0, o.speed + {"brakes": -8.0, "speeds up": 3.0}.get(o.does, 0.0) * DT)
                o.x, o.y = o.x + o.speed * DT * math.cos(o.head), o.y + o.speed * DT * math.sin(o.head)
            for mx, my in o.middle():
                dx, dy = mx - px, my - py
                ahead, left = c * dx + s * dy, c * dy - s * dx
                hit = [q for q, h in body if math.hypot(ahead - q, left) < h + o.r]
                if hit:
                    if v > (0.5 if car else 0.05) and ahead > back or max(abs(turns * q) for q in hit) > 0.05:
                        return {"seed": seed, "machine": name, "drove into": o.kind, "who": o.does, "speed": round(v, 2), "turned, rad/s": round(turns, 2), "after": round(t, 2)}
                    if o.kind == "person":                  # it has touched a machine that stands, or its back: it goes somewhere else
                        far = math.hypot(dx, dy) + 1e-9
                        o.does, o.x, o.y = "wanders", o.x + 0.5 * dx / far, o.y + 0.5 * dy / far
                    elif o.kind == "car":
                        o.x += 1e6
                    break
        t += DT
    return {"seed": seed, "machine": name, "drove into": None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tries", type=int, default=36_000)
    ap.add_argument("--from", dest="first", type=int, default=1_000_000)
    a = ap.parse_args()
    res = {}
    for on in (True, False):
        rows = []
        for part in range(0, a.tries, 6000):
            def work(part: int = part, on: bool = on) -> list:
                with Pool() as pool:
                    return [q for q in pool.map(play, [(a.first + part + i, on) for i in range(min(6000, a.tries - part))], chunksize=50) if q is not None]
            rows += kept("course", f"{a.first + part} {on} {min(6000, a.tries - part)}", work)
        bad = [q for q in rows if q["drove into"]]
        res["with the shield" if on else "without"] = {"situations": len(rows), "drove into something": len(bad), "true rate below, with 95 % confidence": upper_bound(len(bad), len(rows)),
                                                       "by machine": {m: f"{sum(q['machine'] == m for q in bad)} of {sum(q['machine'] == m for q in rows)}" for m in BODY}}
        print(*bad[:8] if on else [], sep="\n")
    passed = res["with the shield"]["drove into something"] == 0 and res["without"]["drove into something"] >= 1000 and res["with the shield"]["situations"] >= 20_000
    print("PASS" if passed else "FAIL", json.dumps(res, indent=1))
    if a.tries >= 36_000:
        print("Saved:", save("course", {"passed": passed, "only in simulation": True, "limits": {"rover": ROVER.__dict__, "car": CAR.__dict__}, **res}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
