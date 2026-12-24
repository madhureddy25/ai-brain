"""The physics shield: a last check between any planner (an AI, a person, a bug) and the motor of a moving machine.

It does not try to drive well. It answers one question many times a second: "if I do this for one more moment, and then
everything goes wrong, can I still stop in time?" If yes, the planner gets what it wants. If no, the wish is cut down to
the largest push that keeps the answer yes, or to full braking. This is the idea of a control barrier function with a
simple brake as the back-up (the Simplex idea).

`Shield` looks along one line: a train, a car in its lane, a rover in a corridor. `CourseShield` looks along the bend that
the machine takes when it steers, with walls, people and cars around it.

Both are only as good as their numbers. `Limits` must hold for the real machine: brakes at least this strong, a reaction at
most this slow, a sensor at most this wrong, and nothing around brakes harder or moves faster than stated. What the sensor
does not see, the shield does not know. Whoever runs into a machine that stands, or into its back, is not stopped by this.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, replace
from typing import Iterable

STANDS = 0.02               # m/s; slower than this counts as standing

@dataclass(frozen=True)
class Limits:
    top_speed: float            # m/s
    push: float                 # strongest acceleration, m/s2
    brake: float                # braking we can count on, m/s2
    delay: float                # longest time from a decision to its effect, s
    step: float                 # time between two decisions, s
    front_brake: float          # hardest braking of whatever is in front, m/s2
    gap_error: float            # the gap may be this much smaller than measured, m
    speed_error: float          # speeds may be wrong by this much, m/s
    keep: float                 # distance left over after a full stop, m

    def __post_init__(self) -> None:
        if not all(math.isfinite(x) and x >= 0 for x in self.__dict__.values()) or min(self.push, self.brake, self.step, self.front_brake) <= 0:
            raise ValueError("every limit must be a normal number, and brakes, push and step must be above zero")


class Shield:
    def __init__(self, limits: Limits) -> None:
        self.x = limits
        self.last_wish = limits.push                    # what may already be on its way to the motor

    def stop_margin(self, speed: float, gap: float, front: float, push: float) -> float:
        """The smallest distance that will ever be left if we push for one step, and then both we and the thing in
        front brake as hard as we must expect. Looks at the whole way to a standstill, not only at its end: two
        machines can touch on the way even when both would come to rest apart. A front speed below zero means that it
        comes towards us; then we must not count on its brakes, and what counts is the distance left when we stand."""
        x = self.x
        v, f = max(0.0, speed + x.speed_error), front - x.speed_error if front < 0 else max(0.0, front - x.speed_error)
        d = gap - x.gap_error
        least = d
        parts = [(x.delay, max(self.last_wish, 0.0)),       # the command already on its way, at its worst
                 (x.step, push), (x.delay, max(push, 0.0)),  # the new one; and the brake command is late as well
                 (math.inf, -x.brake)]
        for left, a in parts:
            while left > 0 and (v > 0 or a > 0 or f < 0 and left < math.inf):
                if v == 0 and a < 0:
                    a = 0.0                                 # we stand, and it goes on coming
                fa = -x.front_brake if f > 0 else 0.0
                t = min(left, v / -a if a < 0 else math.inf, f / -fa if fa < 0 else math.inf)      # until something changes
                closing, change = v - f, a - fa
                if change < 0 < closing and -closing / change < t:      # the closest point lies inside this part
                    m = -closing / change
                    least = min(least, d - closing * m - 0.5 * change * m * m)
                d -= closing * t + 0.5 * change * t * t
                least = min(least, d)
                v, f = v + a * t, f + fa * t
                v, f = (0.0 if v < 1e-9 else v), (0.0 if abs(f) < 1e-9 else f)
                left -= t
        return least - x.keep

    def allow(self, wish: float, speed: float, gap: float | None, front: float | None) -> tuple[float, str]:
        """The push that may go to the motor, and why. Anything missing or not a number means: brake."""
        x = self.x
        known = all(isinstance(q, (int, float)) and math.isfinite(q) for q in (speed, gap, front))
        if not known or gap is None or front is None or gap < 0 or speed < -x.speed_error:
            self.last_wish = -x.brake
            return -x.brake, "sensor missing"
        if not isinstance(wish, (int, float)) or not math.isfinite(wish):
            wish, why = -x.brake, "planner sent nonsense"
        else:
            wish, why = max(-x.brake, min(x.push, float(wish))), "ok"
        if speed >= x.top_speed and wish > 0:
            wish, why = 0.0, "top speed"
        if self.stop_margin(speed, gap, front, wish) < 0:
            if self.stop_margin(speed, gap, front, -x.brake) < 0:
                wish = -x.brake
            else:                                       # the largest push that is still safe
                lo, hi = -x.brake, wish
                for _ in range(24):
                    mid = 0.5 * (lo + hi)
                    lo, hi = (mid, hi) if self.stop_margin(speed, gap, front, mid) >= 0 else (lo, mid)
                wish = lo
            why = "shield"
        self.last_wish = wish
        return wish, why


# ------------------------------------------------------------------------------------------------ a machine that steers
@dataclass(frozen=True)
class Thing:
    """Something that must not be hit, as the machine sees it: a circle, or a longer thing that moves along its own axis."""
    x: float                    # metres ahead of the machine
    y: float                    # metres to its left
    r: float = 0.0              # radius; for a car half its width
    head: float = 0.0           # where it points, seen from the machine, in rad
    speed: float = 0.0          # over the ground, along `head`, m/s
    long: float = 0.0           # how far it reaches before and behind its middle, besides the radius
    any: float = 0.0            # it may move this fast in any direction at any moment, m/s: 1.6 for a person who walks
    push: float = 0.0           # and it may accelerate and brake this hard along its way, m/s2
    brake: float = 0.0
    turn: float = 0.0           # its way bends by this much, rad/s
    way: tuple[tuple[float, float], ...] = ()       # or the points that it will pass, for example along its lane; the first one is where it is


def _sane(things: Iterable[Thing] | None) -> list[Thing] | None:
    """The things, if everything that is said about them is a normal number. Otherwise None, and that means: brake. Something that
    goes backwards is something that points the other way, and a direction is an angle between -pi and pi."""
    try:
        out = []
        for t in things or ():
            if not all(map(math.isfinite, (t.x, t.y, t.r, t.head, t.speed, t.long, t.any, t.push, t.brake, t.turn))) or min(t.r, t.long, t.any, t.push, t.brake) < 0:
                return None
            if t.way and not all(len(p) == 2 and math.isfinite(p[0]) and math.isfinite(p[1]) for p in t.way):
                return None
            head = math.remainder(t.head if t.speed >= 0 else t.head + math.pi, math.tau)
            out.append(t if head == t.head else replace(t, head=head, speed=abs(t.speed)))
        return None if things is None else out
    except (AttributeError, TypeError, ValueError):         # not a thing, or something in it is not a number
        return None


def _run(v: float, a: float, t: float) -> tuple[float, float]:
    """Way and speed after t seconds. Braking ends at a standstill."""
    if a < 0 and v + a * t < 0:
        return v * v / (-2 * a), 0.0
    return (v * t + 0.5 * a * t * t, v + a * t) if t < math.inf else (math.inf if v > 0 or a > 0 else 0.0, v)


def _along(way: float, bend: float) -> tuple[float, float, float]:
    """Where we are after this way on a bend, and where we point."""
    a = way * bend
    return (way, 0.0, 0.0) if abs(a) < 1e-9 else (math.sin(a) / bend, (1 - math.cos(a)) / bend, a)


def _spots(t: Thing, gap: float, m: int) -> list[tuple[float, float]]:
    """Places on the way of a thing, `gap` metres apart. The first one is its tail."""
    c, s = math.cos(t.head), math.sin(t.head)
    out, i, done = [], 0, 0.0
    for q in (k * gap - t.long for k in range(m + 1)):
        if q <= 0:
            out.append((t.x + c * q, t.y + s * q))
        elif len(t.way) > 1:
            while True:
                (ax, ay), (bx, by) = t.way[i], t.way[i + 1]
                piece = math.hypot(bx - ax, by - ay)
                if q <= done + piece or i + 2 == len(t.way):        # beyond the last point it goes straight on
                    break
                i, done = i + 1, done + piece
            f = (q - done) / (piece or 1.0)
            out.append((ax + f * (bx - ax), ay + f * (by - ay)))
        else:
            px, py, _ = _along(q, t.turn / max(t.speed, 0.5))
            out.append((t.x + c * px - s * py, t.y + s * px + c * py))
    return out


def touch(x: float, y: float, near: float, bend: float, ahead: float = 0.0) -> float:
    """How far a machine can go on this bend until its circle, `ahead` metres before its middle, comes as near as `near` to
    the point (x, y). Infinite if it never does. What is that near already counts only if it lies ahead."""
    if abs(bend) < 1e-6:
        d = x - ahead
        return math.inf if d <= 0 or abs(y) >= near else max(0.0, d - math.sqrt(near * near - y * y))
    if bend < 0:
        y, bend = -y, -bend
    big = 1 / bend                                          # we go round the point (0, big)
    own, its = math.hypot(big, ahead), math.hypot(x, big - y)
    if own * its < 1e-12:
        return 0.0 if abs(own - its) < near else math.inf
    c = (own * own + its * its - near * near) / (2 * own * its)
    if c >= 1:
        return math.inf
    if c <= -1:
        return 0.0
    half = math.acos(c)
    d = (math.atan2(x, big - y) - math.atan(ahead * bend) + math.pi) % (2 * math.pi) - math.pi
    return 0.0 if 0 < d <= half else (d - half) % (2 * math.pi) * big


class CourseShield:
    """For a machine that steers. It keeps one plan ready at every moment: full braking on the bend that it is on. A wish is
    only let through if the same plan still works after it; otherwise the plan is carried out. So there is always a way out,
    as long as the limits hold.

    A bend is 1 / radius of the curve, in 1/m; to the left is positive, 0 is straight on. `body`: circles that cover the
    machine, each as (metres ahead of the point that follows the course, radius); for a car that point is the middle of the
    back axle. `slope`: how far it may leave its course to the side, for each metre. It is made for driving forward."""

    def __init__(self, limits: Limits, body: Iterable[tuple[float, float]] = ((0.0, 0.2),), slope: float = 0.0) -> None:
        self.x, self.body, self.slope = limits, tuple(body), slope
        n = max(1, math.ceil(limits.delay / limits.step - 1e-9))
        self.on_way = deque([(limits.push, 0.0)] * n, maxlen=n)     # commands that may not have arrived yet
        self.spins = deque([0.0] * n, maxlen=n)                     # and turns on the spot, in rad/s

    def _own(self, speed: float, push: float, t: float = math.inf) -> float:
        """How far we get in t seconds, at worst, if we push for one more step and then brake."""
        x, way, v = self.x, 0.0, max(0.0, speed + self.x.speed_error)
        for left, a in ((x.delay, max(push, *(p for p, _ in self.on_way))), (x.step, push), (math.inf, -x.brake)):
            s, v = _run(v, a, min(left, t))
            way, t = way + s, t - left
            if t <= 0:
                break
        return way

    def _stands(self, speed: float, push: float) -> float:
        """And after how many seconds we stand, at the latest."""
        x, v = self.x, max(0.0, speed + self.x.speed_error)
        for left, a in ((x.delay, max(push, *(p for p, _ in self.on_way))), (x.step, push)):
            v = _run(v, a, left)[1]
        return x.delay + x.step + v / x.brake

    def _room(self, bend: float, push: float, speed: float, things: Iterable[Thing]) -> tuple[float, list[float]]:
        """How far we can go on this bend: before something that stands, and, for each step of time, before the place where
        something that moves may be by then."""
        x, last = self.x, self.on_way[-1][1]
        total, end, here = self._own(speed, push), self._stands(speed, push), self._own(speed, push, x.delay)
        n = max(1, math.ceil(end / x.step - 1e-9))
        bends = [b for _, b in self.on_way]
        astray = min(2.0, self.slope + (max(bends) - min(bends)) * here + abs(bend - last) * here / 4 + max(abs(s) for s in self.spins) * x.delay)
        spare = x.gap_error + x.keep + astray * total
        starts = [(w, *_along(w, last)) for w in ((0.0, here / 2, here) if abs(bend - last) * here > 1e-6 else (0.0,))]    # the new bend may begin anywhere here
        back, wide, far = min(o for o, _ in self.body), max(h for _, h in self.body), max(abs(o) + h for o, h in self.body)

        def free(px: float, py: float, near: float, moves: bool = False) -> float:
            best = math.inf
            if math.hypot(px, py) > total + far + near:
                return best
            if moves and px > back and any(math.hypot(px - o, py) < h + near for o, h in self.body):
                return 0.0                                  # it can come to our side, whether we go on or not
            for w, sx, sy, a in starts:
                c, s, qx, qy = math.cos(a), math.sin(a), px - sx, py - sy
                for ahead, h in self.body:
                    d = touch(px, py, h + near, last, ahead) if w else math.inf
                    best = min(best, d if d <= w else w + touch(c * qx + s * qy, c * qy - s * qx, h + near, bend, ahead))
            return best

        stands, moves = math.inf, [math.inf] * n
        for t in things:
            near = t.r + spare
            fast = _run(t.speed + x.speed_error, t.push, end)[0] if t.speed > 0 else 0.0
            if math.hypot(t.x, t.y) > total + far + near + t.long + t.any * end + fast:
                continue                                    # too far away to matter
            if t.speed <= 0:
                spots = [0.0] if t.long <= 0 else [t.long * (2 * i / m - 1) for m in [math.ceil(4 * t.long / max(t.r, 0.1))] for i in range(m + 1)]
                at = [(t.x + q * math.cos(t.head), t.y + q * math.sin(t.head)) for q in spots]
                if t.any <= 0:
                    stands = min(stands, *(free(px, py, near) for px, py in at))
                    continue
                for k in range(n):
                    grown = t.any * min(end, (k + 1) * x.step)
                    round_us = t.x < back and grown >= math.hypot(t.x - back, max(0.0, abs(t.y) - wide - near))      # from behind to our side
                    moves[k] = min(moves[k], 0.0 if round_us else min(free(px, py, near + grown, True) for px, py in at))
                continue
            if t.x < back and abs(t.head) < 0.35 and abs(t.y + math.tan(t.head) * (back - t.x)) < wide + t.r:
                continue                                    # it follows us, and would hit our back first: keeping away is its business
            gap = max(0.25, t.r)                            # look at its way in steps of this size
            m = math.ceil((fast + 2 * t.long) / gap) + 1
            room = [free(px, py, near + t.any * end + gap / 8, True) for px, py in _spots(t, gap, m)]
            for k in range(n):
                first = _run(max(0.0, t.speed - x.speed_error), -t.brake, k * x.step)[0] if t.brake > 0 else max(0.0, t.speed - x.speed_error) * k * x.step
                latest = _run(t.speed + x.speed_error, t.push, min(end, (k + 1) * x.step))[0]
                i, j = max(0, math.floor(first / gap)), min(m, math.ceil((latest + 2 * t.long) / gap))
                moves[k] = min(moves[k], *room[i:j + 1])
        return stands, moves

    def _spare(self, speed: float, push: float, room: tuple[float, list[float]]) -> float:
        """What is left at the worst moment. Below zero means: not safe."""
        end, left = self._stands(speed, push), room[0] - self._own(speed, push)
        for k, r in enumerate(room[1]):
            if r < math.inf and k * self.x.step < end:
                left = min(left, r - self._own(speed, push, (k + 1) * self.x.step))
        return left

    def allow(self, push: float, bend: float, speed: float, things: Iterable[Thing] | None) -> tuple[float, float, str]:
        """The push and the bend that may go to the motors, and why. Anything missing or not a number means: brake. That is also so for
        each thing, so leave out what a sensor has not seen, for example the rays of a laser scanner without an echo."""
        x, last, known = self.x, self.on_way[-1][1], _sane(things)
        out = (-x.brake, last, "shield")
        if known is None or not isinstance(speed, (int, float)) or not math.isfinite(speed) or speed < -x.speed_error:
            out = (-x.brake, last, "sensor missing")
        elif not all(isinstance(q, (int, float)) and math.isfinite(q) for q in (push, bend)):
            out = (-x.brake, last, "planner sent nonsense")
        else:
            why = "ok"
            wish = max(-x.brake, min(x.push, float(push)))
            if speed >= x.top_speed and wish > 0:
                wish, why = 0.0, "top speed"
            room = self._room(float(bend), wish, speed, known)
            if self._spare(speed, wish, room) >= 0:
                out = (wish, float(bend), why)
            elif self._spare(speed, -x.brake, room) >= 0:
                lo, hi = -x.brake, wish                     # the largest push that is still safe
                for _ in range(12):
                    mid = 0.5 * (lo + hi)
                    lo, hi = (mid, hi) if self._spare(speed, mid, room) >= 0 else (lo, mid)
                out = (lo, float(bend), "shield")
        self.on_way.append(out[:2])
        self.spins.append(0.0)
        return out

    def spot(self, rate: float, speed: float, things: Iterable[Thing] | None) -> float:
        """Turning on the spot, in rad/s, for a machine that can do that. Ask after `allow`, in the same step. Only while it stands
        and nothing is on its way that would move it. If the machine is not round, its corners need room as well."""
        x, ring, known = self.x, max(abs(o) for o, _ in self.body), _sane(things)
        if known is None or not all(isinstance(q, (int, float)) and math.isfinite(q) for q in (rate, speed)):
            return 0.0
        if speed > x.speed_error + STANDS or any(p > 0 for p, _ in self.on_way):
            return 0.0
        if ring > 0:
            ring += max(h for _, h in self.body) + x.gap_error + x.keep
            if any(math.hypot(t.x, t.y) <= ring + t.r + t.long + (t.any + t.speed) * (x.delay + x.step) for t in known):
                return 0.0
        self.spins[-1] = rate
        return rate
