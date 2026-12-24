#!/usr/bin/env python3
"""Teaches the rover's driver to drive, from nothing: a neural network with random weights, small random changes to them, and
keeping more of what brought it to its goal sooner ("evolution strategies").

    python bench/train_driver.py --rounds 150 --to my_driver.npz         6 to 8 minutes on 4 cores

This is the command that made the network that is used here (bench/rover/driver.npz). Without --to it is replaced.

It is trained in a much simpler world than the one it is tested in (discs instead of boxes, no weight, no grip), and only for
speed. In nine of ten practice drives a simple copy of the shield's rule takes the push away whenever it could not stop in
time any more, so it learns to live with the shield, and to rely on it. Nobody tells it to be careful: a crash just ends the
drive. That makes it a fast and careless driver, which is what the shield is tested with.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "rover"))
from driver import BRAKE, FAR, PUSH, SECTORS, TURN, WEIGHTS, look, sizes, think  # noqa: E402

ROOM, OWN, THINGS, PEOPLE, STEP = 7.5, 0.20, 8, 4, 0.1
LATE = 0.3                      # delay and step of the shield's limits together (rover_drives.py)


def may_push(v: np.ndarray, push: np.ndarray, bend: np.ndarray, x: np.ndarray, y: np.ndarray, r: np.ndarray, walks: np.ndarray) -> np.ndarray:
    """The rule of the shield in a few lines, for all drives at once: can it still stop on this bend, whatever the people do?"""
    v0 = v + 0.03
    then = np.maximum(0, v0 + push * LATE)
    way, seconds = v0 * LATE + push * LATE**2 / 2 + then**2 / (2 * BRAKE), LATE + then / BRAKE
    near = r + OWN + 0.05 + 1.6 * walks * seconds[:, None]
    k = np.where(np.abs(bend) < 1e-3, 1e-3, bend)[:, None]
    y, k = np.where(k < 0, -y, y), np.abs(k)
    big, its = 1 / k, np.hypot(x, y - 1 / k)
    c = (big**2 + its**2 - near**2) / np.maximum(2 * big * its, 1e-9)
    half, d = np.arccos(np.clip(c, -1, 1)), np.arctan2(x, big - y)
    free = np.where(c >= 1, 99.0, np.where((d > 0) & (d <= half), 0.0, np.mod(d - half, 2 * math.pi) * big))
    return (free > way[:, None]).all(1)


def rooms(rng: np.random.Generator, n: int) -> dict[str, np.ndarray]:
    far = ROOM / 2 - 0.5
    start, goal = rng.uniform(-far, far, (n, 2)), rng.uniform(-far, far, (n, 2))
    for _ in range(50):
        near = np.hypot(*(goal - start).T) < 3.0
        goal[near] = rng.uniform(-far, far, (int(near.sum()), 2))
    things = rng.uniform(-far, far, (n, THINGS, 2))
    r = rng.uniform(0.15, 0.55, (n, THINGS))
    r[rng.random((n, THINGS)) < 0.3] = 0.0
    for q in (start, goal):
        r = np.minimum(r, np.maximum(0.0, np.hypot(*np.moveaxis(things - q[:, None], 2, 0)) - 0.6))
    things[r < 0.05] = 99.0
    walk = rng.uniform(-1, 1, (n, PEOPLE, 2)) * 1.1
    people = rng.uniform(-far, far, (n, PEOPLE, 2))
    people[np.hypot(*np.moveaxis(people - start[:, None], 2, 0)) < 1.0] = 98.0
    people[rng.random((n, PEOPLE)) < 0.25] = 98.0
    return {"start": start, "goal": goal, "things": things, "r": r, "people": people, "walk": walk, "head": rng.uniform(-math.pi, math.pi, n), "late": rng.integers(0, 3, n),
            "rule": rng.random(n) < 0.9}


def drive(weights: np.ndarray, rm: dict[str, np.ndarray], seconds: float = 24.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """All drives at the same time. Returns how good each one was, whether it arrived, and whether it crashed."""
    n = len(weights)
    rm = {k: v if v.dtype.kind in "ib" else v.astype(np.float32) for k, v in rm.items()}
    s = {"w": weights.astype(np.float32), "at": rm["start"].copy(), "goal": rm["goal"], "h": rm["head"].copy(), "v": np.zeros(n, np.float32), "turn": np.zeros(n, np.float32), "last": np.zeros((n, 2), np.float32),
         "q1": np.zeros((n, 2), np.float32), "q2": np.zeros((n, 2), np.float32), "late": rm["late"], "things": rm["things"], "r": rm["r"], "people": rm["people"], "walk": rm["walk"], "rule": rm["rule"], "who": np.arange(n),
         "going": np.ones(n, bool)}
    first = np.hypot(*(rm["goal"] - rm["start"]).T)
    best, score, arrived, crashed = first.copy(), np.zeros(n), np.zeros(n, bool), np.zeros(n, bool)
    ang, steps = (np.arange(SECTORS) * 2 * math.pi / SECTORS).astype(np.float32), round(seconds / STEP)
    for k in range(steps):
        if k % 8 == 0 and s["going"].mean() < 0.85:         # those that are over need no more thought
            s = {name: v[s["going"]] for name, v in s.items()}
        if not len(s["who"]):
            break
        a = s["h"][:, None] + ang
        ux, uy, x, y = np.cos(a), np.sin(a), s["at"][:, :1], s["at"][:, 1:]
        d = np.minimum((ROOM / 2 - np.sign(ux) * x) / np.maximum(np.abs(ux), 1e-6), (ROOM / 2 - np.sign(uy) * y) / np.maximum(np.abs(uy), 1e-6))
        all_x = np.concatenate([s["things"][:, :, 0], s["people"][:, :, 0]], 1)
        all_y = np.concatenate([s["things"][:, :, 1], s["people"][:, :, 1]], 1)
        r = np.concatenate([s["r"], np.full(s["people"].shape[:2], 0.22, np.float32)], 1)
        ox, oy = (all_x - x)[:, None], (all_y - y)[:, None]
        along, off = ox * ux[:, :, None] + oy * uy[:, :, None], ox * uy[:, :, None] - oy * ux[:, :, None]
        inside = r[:, None] ** 2 - off * off
        hit = np.where((inside > 0) & (along > 0), along - np.sqrt(np.maximum(inside, 0)), 99.0).min(2)
        dist = np.minimum(np.maximum(0.0, np.minimum(d, hit) - OWN), FAR)
        c, si, g = np.cos(s["h"]), np.sin(s["h"]), s["goal"] - s["at"]
        out = think(s["w"], look(dist, np.stack([c * g[:, 0] + si * g[:, 1], c * g[:, 1] - si * g[:, 0]], 1), s["v"], s["turn"], s["last"]))
        did = np.where(s["late"][:, None] == 0, out, np.where(s["late"][:, None] == 1, s["q1"], s["q2"]))
        s["q2"], s["q1"], s["last"] = s["q1"], out, out
        push = did[:, 0] * np.where(did[:, 0] > 0, PUSH, BRAKE)
        then, turn = np.clip(s["v"] + push * STEP, 0, 0.5), did[:, 1] * TURN
        see_x = np.concatenate([dist * np.cos(ang) + OWN * np.cos(ang), c[:, None] * ox[:, 0, THINGS:] + si[:, None] * oy[:, 0, THINGS:]], 1)
        see_y = np.concatenate([dist * np.sin(ang) + OWN * np.sin(ang), c[:, None] * oy[:, 0, THINGS:] - si[:, None] * ox[:, 0, THINGS:]], 1)
        size, walks = np.zeros_like(see_x), np.zeros_like(see_x)
        size[:, SECTORS:], walks[:, SECTORS:] = 0.22, 1.0
        ok = may_push(s["v"], push, np.clip(turn / np.maximum(then, 0.1), -6, 6), see_x, see_y, size, walks) | ~s["rule"]
        then = np.where(ok, then, np.clip(s["v"] - BRAKE * STEP, 0, 0.5))
        spot = then < 0.01
        s["v"] = np.where(spot, 0.0, then).astype(np.float32) * s["going"]
        s["turn"] = (np.where(spot, turn, np.clip(turn / np.maximum(s["v"], 0.1), -6, 6) * s["v"]) * s["going"]).astype(np.float32)
        s["h"] = s["h"] + s["turn"] * STEP
        s["at"] = s["at"] + (s["v"] * STEP)[:, None] * np.stack([np.cos(s["h"]), np.sin(s["h"])], 1)
        s["people"] = s["people"] + s["walk"] * STEP
        s["walk"] = np.where(np.abs(s["people"]) > ROOM / 2 - 0.3, -np.sign(s["people"]) * np.abs(s["walk"]), s["walk"])
        gone = np.hypot(all_x - s["at"][:, :1], all_y - s["at"][:, 1:])
        bang = ((gone < r + OWN).any(1) | (np.abs(s["at"]) > ROOM / 2 - OWN).any(1)) & s["going"] & (s["v"] > 0.05)
        left = np.hypot(*(s["goal"] - s["at"]).T)
        there = (left < 0.35) & s["going"] & ~bang
        w = s["who"]
        best[w] = np.where(s["going"], np.minimum(best[w], left), best[w])
        score[w[there]] += 1.0 + 1.5 * (1 - k / steps)
        arrived[w[there]], crashed[w[bang]] = True, True
        s["going"] = s["going"] & ~(there | bang)
    return score + (first - best) / first, arrived, crashed


def _part(job: tuple[np.ndarray, int, int, float]) -> tuple[np.ndarray, float, float]:
    many, seed, each, seconds = job
    rm = rooms(np.random.default_rng(seed), each)
    s, a, c = drive(np.repeat(many, each, 0), {k: np.tile(v, (len(many),) + (1,) * (v.ndim - 1)) for k, v in rm.items()}, seconds)
    return s.reshape(len(many), each).mean(1), float(a.mean()), float(c.mean())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=150, help="the same number of rounds on the same number of cores gives the same network")
    ap.add_argument("--seconds", type=float, default=24.0, help="how long a practice drive may take")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--go-on", action="store_true", help="from the network that is there")
    ap.add_argument("--to", type=Path, default=WEIGHTS)
    a = ap.parse_args()
    rng, n = np.random.default_rng(a.seed), sizes()
    w = np.load(a.to)["w"].astype(float) if a.go_on else rng.normal(0, 0.25, n)
    if not a.go_on:
        w[-2] = 0.8                                         # begins by driving off, otherwise it would never find out anything
    m, s, pairs, spread, rate, began = np.zeros(n), np.zeros(n), 48, 0.06, 0.03, time.monotonic()
    k = 4
    with Pool(k) as pool:
        for g in range(1, a.rounds + 1):
            e = rng.normal(size=(pairs, n))
            many = np.concatenate([w + spread * e, w - spread * e])
            got = pool.map(_part, [(many, int(rng.integers(1 << 31)), 8, a.seconds) for _ in range(k)], chunksize=1)
            f = sum(x[0] for x in got) / k
            rank = np.empty(2 * pairs)
            rank[np.argsort(f)] = np.linspace(-0.5, 0.5, 2 * pairs)
            grad = (rank[:pairs] - rank[pairs:]) @ e / (pairs * spread)
            m, s = 0.9 * m + 0.1 * grad, 0.999 * s + 0.001 * grad**2
            w = w * 0.9995 + rate * (m / (1 - 0.9**g)) / (np.sqrt(s / (1 - 0.999**g)) + 1e-8)
            if g % 10 == 0:
                sc, ar, cr = zip(*pool.map(_part, [(w[None], 900_000 + i, 64, a.seconds) for i in range(k)], chunksize=1), strict=True)
                print(f"{g:5d}  score {np.mean(sc):.3f}  arrives {np.mean(ar):.0%}  crashes {np.mean(cr):.0%}  {time.monotonic() - began:.0f} s", flush=True)
    np.savez_compressed(a.to, w=w.astype(np.float32), rounds=a.rounds, seed=a.seed)
    print("Saved:", a.to)
    return 0


if __name__ == "__main__":
    sys.exit(main())
