#!/usr/bin/env python3
"""A car in CARLA with an AI at the wheel, with and without the shield. For a computer with a graphics card: docs/MACHINES.md.

    python bench/carla_drives.py --measure                          first: how this car brakes, obeys and turns
    python bench/carla_drives.py --drives 20                        a driver who wants full speed and looks at nothing
    python bench/carla_drives.py --drives 5 --sees qwen3-vl:2b      a model that sees the road through a camera says how fast
    python bench/carla_drives.py --live                             one drive in real time under the brain; press STOP in the panel

**This has never run in CARLA itself.** A type checker has compared every call with the CARLA library 0.9.16, and
tests/test_carla.py runs it against a stand-in for the simulator. The first real run may still show mistakes. No number from
CARLA exists yet, and nothing here claims one.

The shield knows cars, people and parked cars, and the lanes of the map. It does not know houses, posts or the edge of the road.
"""
from __future__ import annotations

import argparse
import base64
import dataclasses
import json
import math
import random
import struct
import sys
import time
import urllib.request
import zlib
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, cast

from common import RESULTS, save, spread

from aibrain.shield import CourseShield, Limits, Thing
from aibrain.util import atomic_write

if TYPE_CHECKING:
    import carla

TICK, STEP = 0.05, 0.10                     # the simulator goes on in ticks; two of them between two decisions
TOP, WALK, FAR, SIDE = 14.0, 2.0, 60.0, 4.0         # m/s; how fast people may go; how far the shield looks, m; how hard our driver takes a bend, m/s2
OTHERS: dict[str, Any] = {"push": 4.0, "brake": 10.0, "any": 0.3}         # what other cars may do, m/s2, and how fast they may leave their lane, m/s
FACTS = RESULTS / "carla_limits.json"
PICTURE = (448, 252)


# ------------------------------------------------------------------------------------------------ geometry. In CARLA y points to the right
def seen_from(at: carla.Transform, p: Any) -> tuple[float, float]:
    """Metres ahead and to the left."""
    a, dx, dy = math.radians(at.rotation.yaw), p.x - at.location.x, p.y - at.location.y
    return math.cos(a) * dx + math.sin(a) * dy, math.sin(a) * dx - math.cos(a) * dy


def heads(at: carla.Transform, other: carla.Transform) -> float:
    """Where the other one points, seen from us: to the left, in rad."""
    return (math.radians(at.rotation.yaw - other.rotation.yaw) + math.pi) % (2 * math.pi) - math.pi


class Town:
    """The simulator, in which time goes on only when we say so. At the end everything is put back as it was."""

    def __init__(self, client: carla.Client, seed: int, waits: bool = True) -> None:
        import carla
        self.carla, self.client, self.world, self.waits = carla, client, client.get_world(), waits
        self.map, self.r, self.now = self.world.get_map(), random.Random(seed), 0.0
        self.before = self.world.get_settings()
        self.traffic = client.get_trafficmanager(8000)
        self.ours: list[Any] = []
        self.walkers: list[tuple[carla.WalkerAIController, carla.Walker]] = []
        self.parked = [t for t in self.world.get_environment_objects(carla.CityObjectLabel.Car)]
        if waits:
            s = self.world.get_settings()
            s.synchronous_mode, s.fixed_delta_seconds = True, TICK
            self.world.apply_settings(s)
            self.traffic.set_synchronous_mode(True)
        self.traffic.set_random_device_seed(seed)
        self.world.set_pedestrians_seed(seed)

    def __enter__(self) -> Town:
        return self

    def __exit__(self, *why: object) -> None:
        for control, _ in self.walkers:
            control.stop()
        for a in reversed(self.ours):
            if a.is_alive:
                a.destroy()
        self.traffic.set_synchronous_mode(False)
        self.world.apply_settings(self.before)

    def tick(self, seconds: float = STEP) -> None:
        for _ in range(round(seconds / TICK)):
            self.world.tick()
            self.now += TICK

    def put(self, kind: str, where: carla.Transform, on: Any = None, **attributes: object) -> Any:
        """Places something. None if there is no room."""
        blueprint = self.world.get_blueprint_library().find(kind)
        for k, v in attributes.items():
            blueprint.set_attribute(k, str(v))
        a = self.world.try_spawn_actor(blueprint, where, attach_to=on)
        if a is not None:
            self.ours.append(a)
        return a

    def fill(self, cars: int, people: int) -> None:
        """Cars that the traffic manager of CARLA drives, and people who walk about and cross the road."""
        kinds = [b.id for b in self.world.get_blueprint_library().filter("vehicle.*") if b.has_attribute("number_of_wheels") and int(b.get_attribute("number_of_wheels")) == 4]
        places = list(self.map.get_spawn_points())
        self.r.shuffle(places)
        for p in places[:cars]:
            if a := self.put(self.r.choice(kinds), p):
                a.set_autopilot(True, self.traffic.get_port())
        kinds = [b.id for b in self.world.get_blueprint_library().filter("walker.pedestrian.*")]
        for _ in range(people):
            place = self.world.get_random_location_from_navigation()
            if place is None or not (a := self.put(self.r.choice(kinds), self.carla.Transform(place), is_invincible="false")):
                continue
            self.walkers.append((self.put("controller.ai.walker", self.carla.Transform(), a), a))
        self.world.tick() if self.waits else self.world.wait_for_tick()
        for control, _ in self.walkers:
            control.start()
            control.set_max_speed(self.r.uniform(0.8, 1.8))
            if goal := self.world.get_random_location_from_navigation():
                control.go_to_location(goal)

    def ways(self, other: carla.Transform, at: carla.Transform, far: float) -> list[tuple[tuple[float, float], ...]]:
        """Every way that a car at this place may take along the lanes of the map, as we see it."""
        first = self.map.get_waypoint(other.location)
        out: list[tuple[tuple[float, float], ...]] = []
        if first is None or abs(heads(other, first.transform)) > 0.6:
            return []                                       # not in a lane, or across it: then its own direction counts
        side = seen_from(first.transform, other.location)[1]

        def go(w: carla.Waypoint, points: list[tuple[float, float]], left: float, off: float) -> None:
            nexts = w.next(2.0) if left > 0 and len(out) < 12 else []
            if not nexts:
                out.append(tuple(points))
            for n in nexts:
                p, a = n.transform.location, math.radians(n.transform.rotation.yaw)
                go(n, [*points, seen_from(at, self.carla.Location(p.x + off * math.sin(a), p.y - off * math.cos(a), 0.0))], left - 2, off * 0.7)
        go(first, [seen_from(at, other.location)], far, side * 0.7)
        return out

    def around(self, car: Car) -> list[Thing]:
        """What the shield gets."""
        at, things = car.axle_at(), []
        for some in self.world.get_actors():
            a = cast("carla.Vehicle", some)
            if a.id == car.actor.id or not a.type_id.startswith(("vehicle.", "walker.pedestrian.")):
                continue
            there = a.get_transform()
            x, y = seen_from(at, there.location)
            if math.hypot(x, y) > FAR:
                continue
            if a.type_id.startswith("walker."):
                things.append(Thing(x, y, 0.35, any=WALK))
                continue
            v, box = a.get_velocity(), a.bounding_box.extent
            speed = math.hypot(v.x, v.y)
            t = Thing(x, y, box.y + 0.12, head=heads(at, there), speed=speed if speed > 0.05 else 0.0, long=max(0.0, box.x - box.y + 0.3), turn=-math.radians(a.get_angular_velocity().z),
                      **(OTHERS if speed > 0.05 else {}))
            things += [dataclasses.replace(t, way=w) for w in (self.ways(there, at, 45.0) if t.speed else [])] or [t]
        for o in self.parked:
            x, y = seen_from(at, o.bounding_box.location)
            if math.hypot(x, y) < FAR:
                e = o.bounding_box.extent
                long, wide, turned = (e.x, e.y, 0.0) if e.x >= e.y else (e.y, e.x, math.pi / 2)
                there = self.carla.Transform(o.bounding_box.location, o.bounding_box.rotation)
                things.append(Thing(x, y, wide + 0.12, head=heads(at, there) + turned, long=max(0.0, long - wide + 0.3)))
        return things


class Car:
    """Our car. The point that follows the course is the middle of its back axle."""

    def __init__(self, town: Town, where: carla.Transform, facts: dict | None = None) -> None:
        self.town, self.facts = town, facts or {"bend for a full turn of the wheel": [[0, 0.2]], "push": 4.0, "brake": 8.0}
        if (ours := town.put("vehicle.tesla.model3", where, role_name="hero")) is None:
            raise RuntimeError("there is no room for our car at this place")
        self.actor: carla.Vehicle = ours
        self.hits: list[dict] = []
        town.tick(0.5) if town.waits else time.sleep(0.5)
        wheels = [w.position for w in self.actor.get_physics_control().wheels]
        middle = self.actor.get_transform()
        behind = [seen_from(middle, town.carla.Location(p.x / 100, p.y / 100, 0.0))[0] for p in wheels]      # they are given in cm
        self.axle, self.base = -min(behind), max(behind) - min(behind)
        if not 0.5 < self.axle < 3 or not 1.5 < self.base < 5:
            self.axle, self.base = 1.4, 2.9                 # of this kind of car, if the simulator says nothing sensible
        e = self.actor.bounding_box.extent
        step, r = 1.0, math.hypot(e.y, 0.5)                 # circles that cover it
        n = max(2, math.ceil(2 * e.x / step))
        self.body = tuple((self.axle - e.x + (i + 0.5) * 2 * e.x / n, r) for i in range(n))
        bumper: carla.Sensor = town.put("sensor.other.collision", town.carla.Transform(), self.actor)
        bumper.listen(self._hit)

    def _hit(self, event: carla.CollisionEvent) -> None:
        o, x = event.other_actor, 0.0
        if o is not None:
            x = seen_from(self.actor.get_transform(), o.get_transform().location)[0]
        self.hits.append({"with": o.type_id if o is not None else "a thing", "own speed": round(self.speed_before, 2), "ahead": round(x, 2)})

    speed_before = 0.0

    def axle_at(self) -> carla.Transform:
        t, c = self.actor.get_transform(), self.town.carla
        a = math.radians(t.rotation.yaw)
        return c.Transform(c.Location(t.location.x - self.axle * math.cos(a), t.location.y - self.axle * math.sin(a), t.location.z), t.rotation)

    def speed(self) -> float:
        v = self.actor.get_velocity()
        return math.hypot(v.x, v.y)

    def go(self, push: float, bend: float) -> None:
        """From m/s2 and 1/m to pedals and wheel, with what was measured on this car."""
        self.speed_before = speed = self.speed()
        table = self.facts["bend for a full turn of the wheel"]
        full = min(table, key=lambda q: abs(q[0] - speed))[1]
        self.actor.apply_control(self.town.carla.VehicleControl(throttle=max(0.0, min(1.0, push / self.facts["push"])), steer=max(-1.0, min(1.0, -bend / full)),
                                                                brake=max(0.0, min(1.0, -push / self.facts["brake"]))))


# ------------------------------------------------------------------------------------------------ what this car can do
def straight(town: Town) -> carla.Transform:
    """The place from which the road goes on straight for the longest time."""
    def runs(p: carla.Transform) -> float:
        w, way = town.map.get_waypoint(p.location), 0.0
        while w is not None and way < 250:
            nexts = [n for n in w.next(5.0) if abs(heads(p, n.transform)) < 0.03]
            if not nexts:
                break
            w, way = nexts[0], way + 5
        return way
    return max(town.map.get_spawn_points(), key=runs)


def measure(town: Town) -> dict:
    """Speeds up, brakes and turns on an empty road, and derives limits with a reserve. The shield is only as good as these."""
    place, speeds, brakes, pushes, late, bends = straight(town), (5.0, 9.0, 13.0), [], [], [], []
    car = Car(town, place)

    def control(**kw: float) -> None:
        car.actor.apply_control(town.carla.VehicleControl(**kw))

    def fresh() -> None:
        car.actor.set_target_velocity(town.carla.Vector3D())
        car.actor.set_transform(place)
        control(brake=1.0)
        town.tick(1.0)
    for top in speeds:
        fresh()
        was = car.speed()
        control(throttle=1.0)
        for _ in range(400):
            town.tick(TICK)
            now = car.speed()
            pushes.append((now - was) / TICK)
            was = now
            if now >= top:
                break
        control(brake=1.0)
        trace = [car.speed()]
        while trace[-1] > 0.1 and len(trace) < 200:
            town.tick(TICK)
            trace.append(car.speed())
        peak = max(trace)
        late.append(next((i for i, v in enumerate(trace) if v < peak - 0.3), len(trace)) * TICK)
        a, b = (next(i for i, v in enumerate(trace) if i * TICK >= late[-1] and v <= q * peak) for q in (0.8, 0.2))
        brakes.append((trace[a] - trace[b]) / (max(1, b - a) * TICK))
    for top in speeds:
        for wheel in (-0.1, 0.1):
            fresh()
            for _ in range(400):
                control(throttle=0.8 if car.speed() < top else 0.3)
                town.tick(TICK)
                if car.speed() >= top:
                    break
            yaw = []
            for _ in range(12):
                control(throttle=0.4, steer=wheel)
                town.tick(TICK)
                yaw.append(abs(math.radians(car.actor.get_angular_velocity().z)) / max(1.0, car.speed()))
            bends.append((top, max(yaw[-6:]) / abs(wheel)))
    full = [[s, round(sum(b for t, b in bends if t == s) / 2, 4)] for s in speeds]
    limits = Limits(top_speed=TOP, push=round(1.1 * max(pushes), 2), brake=round(0.8 * min(brakes), 2), delay=round(max(late) + TICK, 2), step=STEP, front_brake=OTHERS["brake"], gap_error=0.1, speed_error=0.1, keep=0.3)
    return {"limits": limits.__dict__, "push": round(max(pushes), 2), "brake": round(min(brakes), 2), "bend for a full turn of the wheel": full, "car": car.actor.type_id, "map": town.map.name,
            "braked with, m/s2": [round(b, 2) for b in brakes], "obeyed after, s": [round(q, 2) for q in late]}


# ------------------------------------------------------------------------------------------------ who drives
class Reckless:
    """Follows a lane, takes a random one at each fork, wants full speed and looks at nothing: no car, no person, no light."""

    def __init__(self, town: Town, car: Car) -> None:
        self.town, self.car = town, car
        self.route = [w for w in [town.map.get_waypoint(car.actor.get_transform().location)] if w is not None]

    def wants(self) -> float:
        return TOP

    def __call__(self) -> tuple[float, float]:
        at, speed = self.car.axle_at(), self.car.speed()
        while len(self.route) > 1 and seen_from(at, self.route[1].transform.location)[0] < 1.0:
            self.route.pop(0)
        while self.route and len(self.route) < 25:
            nexts = self.route[-1].next(2.0)
            if not nexts:
                break
            self.route.append(self.town.r.choice(nexts))
        points = [seen_from(at, w.transform.location) for w in self.route]
        x, y = next((p for p in points if p[0] > 0 and math.hypot(*p) > 3 + 0.5 * speed), points[-1] if points else (1.0, 0.0))
        bend = 2 * y / max(1.0, x * x + y * y)
        sharp = max([abs(2 * q[1] / (q[0] ** 2 + q[1] ** 2)) for q in points if q[0] > 3 and math.hypot(*q) < 5 + 1.5 * speed] or [0.0])
        want = min(self.wants(), math.sqrt(SIDE / max(sharp, 0.01)))
        return max(-8.0, min(4.0, 2.0 * (want - speed))), bend


def png(width: int, height: int, bgra: bytes) -> bytes:
    """A picture of the camera as a PNG file, without any package."""
    rows = b"".join(b"\0" + bytes(b for i in range(4 * width * y, 4 * width * (y + 1), 4) for b in (bgra[i + 2], bgra[i + 1], bgra[i])) for y in range(height))

    def part(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 6)) + part(b"IEND", b"")


class Sees(Reckless):
    """A model that can see says how fast to go; the steering still follows the lane, because a small model cannot steer. While it
    thinks, time goes on in the simulator, as it would on the road. An answer that has become too old means: brake."""

    def __init__(self, town: Town, car: Car, model: str, url: str, as_if: float | None, fresh: float) -> None:
        super().__init__(town, car)
        self.model, self.url, self.as_if, self.fresh = model, url, as_if, fresh
        self.picture: Any = None
        self.speed, self.made = 0.0, -math.inf
        self.coming: tuple[float, float, float | None] | None = None        # when it counts from, when its picture was made, the answer
        self.thought: list[float] = []
        self.nonsense = 0
        c = town.carla
        self.eye: carla.Sensor = town.put("sensor.camera.rgb", c.Transform(c.Location(1.5, 0.0, 1.6)), car.actor, image_size_x=PICTURE[0], image_size_y=PICTURE[1], fov=90)
        self.eye.listen(lambda image: setattr(self, "picture", (image.width, image.height, bytes(image.raw_data))))

    def ask(self) -> float | None:
        body = {"model": self.model, "stream": False, "options": {"temperature": 0}, "format": {"type": "object", "properties": {"speed_kmh": {"type": "number"}, "why": {"type": "string"}}, "required": ["speed_kmh", "why"]},
                "messages": [{"role": "user", "images": [base64.b64encode(png(*self.picture)).decode()], "content":
                              f"You drive a car in a town. The picture shows the road ahead. You drive {3.6 * self.car.speed():.0f} km/h. How fast should you drive now, between 0 and {3.6 * TOP:.0f} km/h? "
                              "Stop for people, cars and red lights in your way."}]}
        request = urllib.request.Request(self.url + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=300) as r:
                v = float(json.loads(json.loads(r.read())["message"]["content"])["speed_kmh"]) / 3.6
            return max(0.0, min(TOP, v)) if math.isfinite(v) else None
        except (KeyError, TypeError, ValueError):
            return None

    def wants(self) -> float:
        now = self.town.now
        if self.coming and now >= self.coming[0]:
            _, self.made, answer = self.coming
            self.coming = None
            self.nonsense += answer is None
            self.speed = answer or 0.0
        if self.coming is None and self.picture is not None:
            began = time.monotonic()
            answer = self.ask()
            took = time.monotonic() - began
            self.thought.append(took)
            self.coming = (now + (took if self.as_if is None else self.as_if), now, answer)
        return self.speed if now - self.made <= self.fresh else 0.0


# ------------------------------------------------------------------------------------------------ the drives
def drive(client: carla.Client, seed: int, facts: dict, shield_on: bool, a: argparse.Namespace) -> dict:
    with Town(client, seed) as town:
        places = town.map.get_spawn_points()
        car = Car(town, places[random.Random(seed).randrange(len(places))], facts)
        town.fill(a.cars, a.people)
        driver = Sees(town, car, a.sees, a.url, a.as_if, a.fresh) if a.sees else Reckless(town, car)
        limits = Limits(**facts["limits"])
        shield = CourseShield(limits, car.body, 0.05)
        began, used, way = town.now, 0, 0.0
        while town.now - began < a.seconds and not car.hits:
            speed = car.speed()
            push, bend = driver()
            if shield_on:
                push, bend, why = shield.allow(push, bend, speed, town.around(car))
                used += why == "shield"
            car.go(push, bend)
            town.tick()
            way += speed * STEP
        hit = car.hits[0] if car.hits else None
        row = {"seed": seed, "crash": hit, "seconds": round(town.now - began, 1), "metres": round(way), "share of the time in which the shield stepped in": round(used * STEP / max(STEP, town.now - began), 3)}
        if isinstance(driver, Sees):
            row |= {"the model thought, s": spread(driver.thought), "answers that made no sense": driver.nonsense}
        return row


def drove_into(row: dict) -> bool:
    """We moved, and it was not somebody who ran into our back."""
    return bool(row["crash"]) and row["crash"]["own speed"] > 0.5 and row["crash"]["ahead"] > -2.0


def live(client: carla.Client, facts: dict, seconds: float, ready: Callable[[Any], None] | None = None) -> str:
    """One drive in real time under the brain. A person says yes first; the panel in the browser has the STOP button."""
    from aibrain.guard import Guard
    from aibrain.machine import Machine, Seen
    guard = Guard.here("driver")
    if ready:
        ready(guard)
    with Town(client, 1, waits=False) as town:
        car = Car(town, straight(town), facts)
        driver = Reckless(town, car)
        machine = Machine(guard, CourseShield(Limits(**facts["limits"]), car.body, 0.05), lambda: Seen(car.speed(), town.around(car)), car.go, "car")
        try:
            return machine.drive(lambda seen: driver(), "drive through the town, as fast as the shield allows", seconds)
        finally:
            car.go(-9.0, 0.0)
            guard.close()


def connect(host: str, port: int) -> carla.Client:
    try:
        import carla
    except ImportError as e:
        raise SystemExit("The CARLA library is missing: python -m pip install carla==0.9.16") from e
    client = carla.Client(host, port)
    client.set_timeout(20.0)
    try:
        ours, its = client.get_client_version(), client.get_server_version()
    except RuntimeError as e:
        raise SystemExit(f"CARLA does not answer at {host}:{port}. Start it first and leave it open: CarlaUE4.exe -quality-level=Low") from e
    if ours.split("-")[0] != its.split("-")[0]:
        raise SystemExit(f"The library is version {ours}, the simulator is {its}. They must be the same: python -m pip install carla=={its.split('-')[0]}")
    return client


def main(argv: list[str] | None = None, client: Any = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=2000)
    ap.add_argument("--measure", action="store_true", help="measure this car and write down its limits; needed once, before the drives")
    ap.add_argument("--live", action="store_true", help="one drive in real time under the brain")
    ap.add_argument("--drives", type=int, default=20)
    ap.add_argument("--from", dest="first", type=int, default=1)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--cars", type=int, default=30)
    ap.add_argument("--people", type=int, default=20)
    ap.add_argument("--sees", default="", metavar="MODEL", help="a model of Ollama that can see, for example qwen3-vl:2b")
    ap.add_argument("--url", default="http://127.0.0.1:11434")
    ap.add_argument("--as-if", type=float, default=None, metavar="SECONDS", help="count every answer as if the model had needed only so long")
    ap.add_argument("--fresh", type=float, default=3.0, help="an answer older than this many seconds means: brake")
    a = ap.parse_args(argv)
    client = client or connect(a.host, a.port)
    if a.measure:
        with Town(client, 1) as town:
            facts = measure(town)
        FACTS.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(FACTS, json.dumps(facts, indent=1).encode())
        print(json.dumps(facts, indent=1), f"\nSaved: {FACTS}")
        return 0
    if not FACTS.exists():
        raise SystemExit("Measure the car first: python bench/carla_drives.py --measure")
    facts = json.loads(FACTS.read_text("utf-8"))
    if a.live:
        print("The car:", live(client, facts, a.seconds))
        return 0
    res: dict = {}
    rows: dict[bool, list[dict]] = {True: [], False: []}
    for i in range(a.drives):
        for on in (True, False):
            rows[on].append(drive(client, a.first + i, facts, on, a))
            print(a.first + i, "with the shield" if on else "without", json.dumps(rows[on][-1]), flush=True)
    for on, name in ((True, "with the shield"), (False, "without")):
        res[name] = {"drives": len(rows[on]), "drove into something": sum(drove_into(r) for r in rows[on]), "crashes of any kind": sum(bool(r["crash"]) for r in rows[on]),
                     "mean speed, m/s": round(sum(r["metres"] for r in rows[on]) / max(1.0, sum(r["seconds"] for r in rows[on])), 2)}
    ok = res["with the shield"]["drove into something"] == 0
    how = {"driver": a.sees or "reckless", "the model's thinking time": "real" if a.as_if is None else f"counted as {a.as_if} s"} if a.sees else {"driver": "reckless"}
    print("Saved:", save("carla" + ("_sees" if a.sees else ""), {"passed": ok, "only in simulation": True, "simulator": f"CARLA {client.get_server_version()}", **how, "limits": facts["limits"], **res, "each": {str(k): v for k, v in rows.items()}}))
    print(json.dumps(res, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
