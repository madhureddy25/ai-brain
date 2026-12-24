"""A machine that moves, with an AI at the wheel.

    guard = Guard.here()
    rover = Machine(guard, CourseShield(limits), look, move)
    rover.drive(my_ai, "Bring the parcel to room 12", seconds=300)

A person is asked once, before the drive. After that the AI only wishes: the shield decides many times a second what goes to
the motors, and a STOP beats both. After a stop the machine brakes, and only when it stands is the drive over; the stop
service waits for that before it says "stopped".

Three functions belong to your machine:
    my_ai(seen) -> (push, bend) or None     what it would like: m/s2, and 1/m (one divided by the radius) to the left.
                                            None ends the drive
    look() -> Seen or None                  how fast it is and what is around it. None: a sensor is silent, so it brakes
                                            (its age belongs into the `delay` of the limits)
    move(push, bend)                        to the motors. The motor control must forget a command after a moment
                                            (a "dead-man time"), or nothing stops the machine if this computer dies

`move` is the only way to the motors, and braking never needs anybody's permission. For power that is really cut, see the
stop box in docs/MACHINES.md.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .core import REST
from .guard import Guard
from .shield import STANDS, CourseShield, Thing
from .stopstate import KILL, PAUSE, RUN
from .util import Refused, Stopped


@dataclass(frozen=True)
class Seen:
    speed: float
    things: list[Thing] = field(default_factory=list)
    more: object = None     # anything else for the AI, for example a picture


class Machine:
    def __init__(self, guard: Guard, shield: CourseShield, look: Callable[[], Seen | None], move: Callable[..., None],
                 name: str = "machine", fresh: float = 0.5, rest: float | None = None, spot: bool = False) -> None:
        """`fresh`: a wish that is older than this many seconds no longer counts, and the machine brakes. `rest`: how long it
        needs to come to a stand from its top speed; from the limits, if you do not say. `spot`: it can turn on the spot. Then
        the AI may add a third number, how fast it would turn if it cannot go on, in rad/s, and `move` gets three."""
        x = shield.x
        self.guard, self.shield, self.look, self.move, self.fresh, self.spot = guard, shield, look, move, fresh, spot
        self.rest = rest if rest is not None else x.delay + x.step + x.top_speed / x.brake + self._rolls() + 0.5
        if self.rest > REST:
            raise ValueError(f"This machine needs up to {self.rest:.1f} s until it stands, and a stop waits {REST:.0f} s at most before it ends the program that brakes.")
        self._wheel = threading.Lock()                      # one drive at a time
        self.tool = f"drive_{name}"
        self.used = 0                                       # how often the shield had to step in
        self.late = 0                                       # how often this computer was too slow for the `step` of the limits
        guard.plug(self.tool, "send", describe=lambda a: f"drive the machine {name!r} for up to {a['seconds']:g} seconds: {a['task']}")

    def drive(self, ai: Callable[[Seen], tuple[float, ...] | None], task: str, seconds: float = 60.0) -> str:
        """Returns why the drive ended. A stop raises Stopped, but only after the machine stands. If this computer was too slow to
        decide as often as the limits say, that is said as well: then the shield could not keep all of its promise."""
        if not self._wheel.acquire(blocking=False):
            raise Refused("This machine is driving already.")
        try:
            return self._drive(ai, task, seconds)
        finally:
            self._wheel.release()

    def _drive(self, ai: Callable[[Seen], tuple[float, ...] | None], task: str, seconds: float) -> str:
        p = self.guard._begin(self.tool, {"task": task, "seconds": seconds, "top speed": self.shield.x.top_speed}, rest=self.rest)
        ended, self.late = "the program broke off", 0
        try:
            ended = self._loop(ai, time.monotonic() + seconds)
            if self.late:
                ended += f" ({self.late} of its commands came later than the limits allow)"
        finally:
            try:
                ended += self._stand()
            finally:
                self.guard._end(p, ended)
        if self.guard.brain.mode != RUN:
            raise Stopped(f"Stopped. The machine: {ended}.")
        return ended

    def _loop(self, ai: Callable[[Seen], tuple[float, ...] | None], until: float) -> str:
        x, brain = self.shield.x, self.guard.brain
        wish: tuple[float, float, float, float] | None = None       # when, push, bend, turn on the spot
        seen, over, news = None, "", threading.Event()

        def think() -> None:                                # in a thread of its own: an AI may be slow, the brakes may not
            nonlocal wish, over
            while not over:
                if not news.wait(0.2):
                    continue
                news.clear()
                if seen is None:
                    continue
                began = time.monotonic()                    # the age of a wish counts from what it was made of
                try:
                    w = ai(seen)
                    if w is None:
                        over = over or "the AI is done"
                        return
                    wish = (began, w[0], w[1], w[2] if len(w) > 2 else 0.0)
                except Exception as e:
                    over = over or f"the AI broke down ({type(e).__name__})"
                    return
        threading.Thread(target=think, daemon=True, name="driver").start()
        try:
            next_time, last = time.monotonic(), math.inf
            while not over:
                now = time.monotonic()
                if brain.mode != RUN:
                    return {KILL: "stopped", PAUSE: "paused"}.get(brain.mode, "stopped")
                if now > until:
                    return "the time was up"
                seen = self._look()
                news.set()
                w = wish
                push, bend, turn = w[1:] if w and now - w[0] <= self.fresh else (-x.brake, self.shield.on_way[-1][1], 0.0)
                self._command(push, bend, turn, seen)
                self.late += time.monotonic() - last > 1.5 * x.step
                last = time.monotonic()
                next_time = max(next_time + x.step, time.monotonic() - x.step)      # never tries to catch up on what it missed
                time.sleep(max(0.0, next_time - time.monotonic()))
            return over
        finally:
            over = over or "over"

    def _look(self) -> Seen | None:
        try:
            return self.look()
        except Exception:                                   # a sensor that breaks is a sensor that is silent
            return None

    def _command(self, push: float, bend: float, turn: float, seen: Seen | None) -> None:
        speed, things = (seen.speed, seen.things) if seen else (0.0, None)
        push, bend, why = self.shield.allow(push, bend, speed, things)
        self.used += why == "shield"
        if self.spot:
            self.move(push, bend, self.shield.spot(turn, speed, things) if push <= 0 else 0.0)
        else:
            self.move(push, bend)

    def _rolls(self) -> float:
        """The speed is only known so well. After the sensor has said "it stands", the machine may go on rolling for this long, in s."""
        return (STANDS + 2 * self.shield.x.speed_error) / self.shield.x.brake

    def _stand(self) -> str:
        """Brakes until the machine stands. This needs nobody's permission."""
        x, began, since = self.shield.x, time.monotonic(), math.inf
        while (now := time.monotonic()) - began < self.rest:
            seen = self._look()
            self._command(-x.brake, self.shield.on_way[-1][1], 0.0, seen)
            # what the sensor says before the first of these commands has arrived proves nothing: a push may still be on its way
            since = min(since, now) if seen and now - began >= x.delay and seen.speed <= STANDS + x.speed_error else math.inf
            if now - since >= self._rolls():
                return f", stands after {now - began:.1f} s"
            time.sleep(x.step / 2)
        return ", but it could not be seen that it stands"


__all__ = ["Machine", "Refused", "Seen", "Stopped"]
