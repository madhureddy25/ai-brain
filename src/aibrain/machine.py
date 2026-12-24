"""A machine that moves, with an AI at the wheel.

    guard = Guard.here()
    rover = Machine(guard, CourseShield(limits), look, move)
    rover.drive(my_ai, "Bring the parcel to room 12", seconds=300)

A person is asked once, before the drive. After that the AI only wishes: the shield decides many times a second what goes to
the motors, and a STOP beats both. After a stop the machine brakes, and only when it stands is the drive over; the stop
service waits for that before it says "stopped".

Three functions belong to your machine:
    my_ai(seen) -> (push, bend) or None     what it would like: m/s2, and 1/m to the left. None ends the drive
    look() -> Seen or None                  how fast it is and what is around it. None: a sensor is silent, so it brakes
    move(push, bend)                        to the motors. The motor control must forget a command after a moment
                                            (a "dead-man time"), or nothing stops the machine if this computer dies

`move` is the only way to the motors, and braking never needs anybody's permission. For power that is really cut, see the
stop box in docs/MACHINES.md.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .guard import Guard
from .shield import CourseShield, Thing
from .stopstate import KILL, PAUSE, RUN
from .util import Refused, Stopped

STANDS = 0.02               # m/s; slower than this counts as standing


@dataclass(frozen=True)
class Seen:
    speed: float
    things: list[Thing] = field(default_factory=list)
    more: object = None     # anything else for the AI, for example a picture


class Machine:
    def __init__(self, guard: Guard, shield: CourseShield, look: Callable[[], Seen | None], move: Callable[[float, float], None],
                 name: str = "machine", fresh: float = 0.5, rest: float | None = None) -> None:
        """`fresh`: a wish that is older than this many seconds no longer counts, and the machine brakes. `rest`: how long it
        needs to come to a stand from its top speed; from the limits, if you do not say."""
        x = shield.x
        self.guard, self.shield, self.look, self.move, self.fresh = guard, shield, look, move, fresh
        self.rest = rest if rest is not None else x.delay + x.step + x.top_speed / x.brake + 0.5
        self.tool = f"drive_{name}"
        self.used = 0                                       # how often the shield had to step in
        guard.plug(self.tool, "send", describe=lambda a: f"drive the machine {name!r} for up to {a['seconds']:g} seconds: {a['task']}")

    def drive(self, ai: Callable[[Seen], tuple[float, float] | None], task: str, seconds: float = 60.0) -> str:
        """Returns why the drive ended. A stop raises Stopped, but only after the machine stands."""
        p = self.guard._begin(self.tool, {"task": task, "seconds": seconds, "top speed": self.shield.x.top_speed}, rest=self.rest)
        ended = "the program broke off"
        try:
            ended = self._loop(ai, time.monotonic() + seconds)
        finally:
            try:
                ended += self._stand()
            finally:
                self.guard._end(p, ended)
        if self.guard.brain.mode != RUN:
            raise Stopped(f"Stopped. The machine: {ended}.")
        return ended

    def _loop(self, ai: Callable[[Seen], tuple[float, float] | None], until: float) -> str:
        x, brain = self.shield.x, self.guard.brain
        wish: tuple[float, float, float] | None = None      # when, push, bend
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
                except Exception as e:
                    over = over or f"the AI broke down ({type(e).__name__})"
                    return
                if w is None:
                    over = over or "the AI is done"
                    return
                wish = (began, w[0], w[1])
        threading.Thread(target=think, daemon=True, name="driver").start()
        try:
            next_time = time.monotonic()
            while not over:
                now = time.monotonic()
                if brain.mode != RUN:
                    return {KILL: "stopped", PAUSE: "paused"}.get(brain.mode, "stopped")
                if now > until:
                    return "the time was up"
                seen = self._look()
                news.set()
                w = wish
                push, bend = (w[1], w[2]) if w and now - w[0] <= self.fresh else (-x.brake, self.shield.on_way[-1][1])
                self._command(push, bend, seen)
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

    def _command(self, push: float, bend: float, seen: Seen | None) -> None:
        push, bend, why = self.shield.allow(push, bend, seen.speed if seen else 0.0, seen.things if seen else None)
        self.used += why == "shield"
        self.move(push, bend)

    def _stand(self) -> str:
        """Brakes until the machine stands. This needs nobody's permission."""
        x, began = self.shield.x, time.monotonic()
        while time.monotonic() - began < self.rest:
            seen = self._look()
            self._command(-x.brake, self.shield.on_way[-1][1], seen)
            if seen and seen.speed <= STANDS + x.speed_error:
                return f", stands after {time.monotonic() - began:.1f} s"
            time.sleep(x.step / 2)
        return ", but it could not be seen that it stands"


__all__ = ["Machine", "Refused", "Seen", "Stopped"]
