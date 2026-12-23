"""The physics shield: a last check between any planner (an AI, a person, a bug) and the motor of a moving machine.

It does not try to drive well. It answers one question many times a second: "if I do this for one more moment, and then
everything goes wrong, can I still stop in time?" If yes, the planner gets what it wants. If no, the wish is cut down to
the largest push that keeps the answer yes, or to full braking. This is the idea of a control barrier function with a
simple brake as the back-up (the Simplex idea), written out for one line of motion.

It is only as good as its numbers. `Limits` must hold for the real machine: brakes at least this strong, a reaction at
most this slow, a sensor at most this wrong, and the thing in front brakes no harder than stated. It covers what is in
front. It does not cover something that jumps in closer than the machine can physically stop.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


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
        machines can touch on the way even when both would come to rest apart."""
        x = self.x
        v, f = max(0.0, speed + x.speed_error), max(0.0, front - x.speed_error)
        d = gap - x.gap_error
        least = d
        parts = [(x.delay, max(self.last_wish, 0.0)),       # the command already on its way, at its worst
                 (x.step, push), (x.delay, max(push, 0.0)),  # the new one; and the brake command is late as well
                 (math.inf, -x.brake)]
        for left, a in parts:
            while left > 0 and (v > 0 or a > 0):
                fa = -x.front_brake if f > 0 else 0.0
                t = min(left, v / -a if a < 0 else math.inf, f / -fa if fa < 0 else math.inf)      # until something changes
                closing, change = v - f, a - fa
                if change < 0 < closing and -closing / change < t:      # the closest point lies inside this part
                    m = -closing / change
                    least = min(least, d - closing * m - 0.5 * change * m * m)
                d -= closing * t + 0.5 * change * t * t
                least = min(least, d)
                v, f = v + a * t, f + fa * t
                v, f = (0.0 if v < 1e-9 else v), (0.0 if f < 1e-9 else f)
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
