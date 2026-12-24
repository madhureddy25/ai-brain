"""The kit for CARLA, without CARLA: a small stand-in for the simulator, made of the real value classes of the CARLA library.

It shows that the program runs from end to end and calls only what the library has. It says nothing about CARLA's cars and roads.
Needs: python -m pip install carla==0.9.16
"""
import base64
import http.server
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

carla = pytest.importorskip("carla")
BENCH = Path(__file__).resolve().parents[1] / "bench"
sys.path.insert(0, str(BENCH))
import carla_drives as kit  # noqa: E402

from aibrain import client as brain_client  # noqa: E402
from aibrain.util import Stopped  # noqa: E402

FORK, ROUND = 200.0, 30.0           # where the road forks: straight on, or to the right with this radius


class Waypoint:
    def __init__(self, s: float, right: bool = False) -> None:
        self.s, self.right = s, right

    @property
    def transform(self):
        if not self.right:
            return carla.Transform(carla.Location(self.s, 0.0, 0.0), carla.Rotation(yaw=0.0))
        a = min(self.s / ROUND, math.pi / 2)
        return carla.Transform(carla.Location(FORK + ROUND * math.sin(a), ROUND * (1 - math.cos(a)), 0.0), carla.Rotation(yaw=math.degrees(a)))

    def next(self, distance):
        s = self.s + distance
        if self.right:
            return [Waypoint(s, True)] if s < ROUND * math.pi / 2 else []
        return [Waypoint(s), Waypoint(s - FORK, True)] if self.s < FORK <= s else [Waypoint(s)]


class Map:
    name = "stand-in"

    def get_spawn_points(self):
        return [carla.Transform(carla.Location(x, 0.0, 0.5), carla.Rotation()) for x in (10.0, 60.0, 110.0)]

    def get_waypoint(self, location):
        if location.x > FORK and location.y > 1.5:
            return Waypoint(ROUND * math.atan2(location.x - FORK, ROUND - location.y), True)
        return Waypoint(location.x) if abs(location.y) < 4 else None


class Actor:
    ids = 0

    def __init__(self, world, kind, at, parent=None) -> None:
        Actor.ids += 1
        self.world, self.id, self.type_id, self.is_alive, self.parent = world, Actor.ids, kind, True, parent
        self.x, self.y, self.yaw, self.v, self.spin = at.location.x, at.location.y, at.rotation.yaw, 0.0, 0.0
        self.callback = None

    def get_transform(self):
        return carla.Transform(carla.Location(self.x, self.y, 0.0), carla.Rotation(yaw=self.yaw))

    def get_velocity(self):
        return carla.Vector3D(self.v * math.cos(math.radians(self.yaw)), self.v * math.sin(math.radians(self.yaw)), 0.0)

    def get_angular_velocity(self):
        return carla.Vector3D(0.0, 0.0, self.spin)

    def destroy(self):
        self.is_alive = False
        self.world.actors.remove(self)
        return True

    def step(self, dt) -> None:
        pass


class Vehicle(Actor):
    bounding_box = carla.BoundingBox(carla.Location(0, 0, 0.7), carla.Vector3D(2.4, 1.0, 0.75))

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.told = self.does = carla.VehicleControl()
        self.alone = False

    def get_physics_control(self):
        a, out = math.radians(self.yaw), []
        for ahead, right in ((1.5, -0.8), (1.5, 0.8), (-1.4, -0.8), (-1.4, 0.8)):
            out.append(carla.WheelPhysicsControl(position=carla.Vector3D(100 * (self.x + ahead * math.cos(a) - right * math.sin(a)), 100 * (self.y + ahead * math.sin(a) + right * math.cos(a)), 30.0)))
        return carla.VehiclePhysicsControl(wheels=out)

    def apply_control(self, control) -> None:
        assert isinstance(control, carla.VehicleControl)
        self.told = control

    def set_autopilot(self, enabled=True, port=8000) -> None:
        self.alone = enabled

    def set_target_velocity(self, velocity) -> None:
        self.v = math.hypot(velocity.x, velocity.y)

    def set_transform(self, at) -> None:
        self.x, self.y, self.yaw = at.location.x, at.location.y, at.rotation.yaw

    def step(self, dt) -> None:
        if self.alone:                                          # the others: every second one stands, the rest drive slowly
            self.v = 0.0 if self.id % 2 else 4.0
        else:
            c, self.does = self.does, self.told                 # it obeys one tick late
            self.v = max(0.0, self.v + (4.0 * c.throttle * (1 - self.v / 30) - 9.0 * c.brake) * dt)
            self.spin = math.degrees(self.v * math.tan(c.steer * math.radians(35)) / 2.9)
            self.yaw += self.spin * dt
        a = math.radians(self.yaw)
        self.x, self.y = self.x + self.v * math.cos(a) * dt, self.y + self.v * math.sin(a) * dt


class Walker(Actor):
    goal, speed = None, 0.0

    def step(self, dt) -> None:
        if self.goal:
            far = math.hypot(self.goal.x - self.x, self.goal.y - self.y)
            self.v = self.speed if far > 0.1 else 0.0
            self.x, self.y = self.x + self.v * dt * (self.goal.x - self.x) / max(far, 0.1), self.y + self.v * dt * (self.goal.y - self.y) / max(far, 0.1)


class WalkerAIController(Actor):
    def start(self) -> None:
        self.on = True

    def stop(self) -> None:
        self.on = False

    def go_to_location(self, destination) -> None:
        self.parent.goal = destination

    def set_max_speed(self, speed=1.4) -> None:
        self.parent.speed = speed


class Sensor(Actor):
    size = (0, 0)

    def listen(self, callback) -> None:
        self.callback = callback

    def step(self, dt) -> None:
        if self.callback and "camera" in self.type_id:
            self.callback(SimpleNamespace(width=self.size[0], height=self.size[1], raw_data=bytes((10, 20, 200, 255)) * (self.size[0] * self.size[1])))


class ActorBlueprint:
    def __init__(self, id) -> None:
        self.id, self.set = id, {}

    def has_attribute(self, id):
        return id == "number_of_wheels" and self.id.startswith("vehicle.")

    def get_attribute(self, id):
        return 2 if "bike" in self.id else 4

    def set_attribute(self, id, value) -> None:
        assert isinstance(value, str)
        self.set[id] = value


class BlueprintLibrary:
    kinds = ("vehicle.tesla.model3", "vehicle.stand.in", "vehicle.stand.bike", "walker.pedestrian.0001", "controller.ai.walker", "sensor.other.collision", "sensor.camera.rgb")

    def find(self, id):
        assert id in self.kinds
        return ActorBlueprint(id)

    def filter(self, wildcard_pattern):
        return [ActorBlueprint(k) for k in self.kinds if k.startswith(wildcard_pattern.rstrip("*"))]


class World:
    def __init__(self) -> None:
        self.actors, self.settings, self.places = [], carla.WorldSettings(), 0

    def get_map(self):
        return Map()

    def get_settings(self):
        s, old = carla.WorldSettings(), self.settings
        s.synchronous_mode, s.fixed_delta_seconds = old.synchronous_mode, old.fixed_delta_seconds
        return s

    def apply_settings(self, world_settings):
        self.settings = world_settings
        return 1

    def get_blueprint_library(self):
        return BlueprintLibrary()

    def get_actors(self):
        return list(self.actors)

    def get_environment_objects(self, object_type):
        assert object_type == carla.CityObjectLabel.Car
        return [SimpleNamespace(bounding_box=carla.BoundingBox(carla.Location(30.0, 4.5, 0.7), carla.Vector3D(1.0, 2.3, 0.8)))]

    def get_random_location_from_navigation(self):
        self.places += 1
        return carla.Location(25.0 + 7 * self.places, -5.0 if self.places % 2 else 5.0, 0.0)

    def set_pedestrians_seed(self, seed) -> None:
        pass

    def try_spawn_actor(self, blueprint, transform, attach_to=None):
        kind = blueprint.id
        if kind.startswith("vehicle.") and any(isinstance(a, Vehicle) and math.hypot(a.x - transform.location.x, a.y - transform.location.y) < 5 for a in self.actors):
            return None
        a = (Vehicle if kind.startswith("vehicle.") else Walker if kind.startswith("walker.") else WalkerAIController if kind.startswith("controller.") else Sensor)(self, kind, transform, attach_to)
        if "camera" in kind:
            a.size = (int(blueprint.set["image_size_x"]), int(blueprint.set["image_size_y"]))
        self.actors.append(a)
        return a

    def tick(self, seconds=10.0):
        for a in list(self.actors):
            a.step(0.05)
        for s in [a for a in self.actors if a.type_id == "sensor.other.collision" and a.callback]:
            me = s.parent
            for o in self.actors:
                if o is not me and isinstance(o, (Vehicle, Walker)):
                    ahead, left = kit.seen_from(me.get_transform(), o.get_transform().location)
                    if abs(ahead) < (4.8 if isinstance(o, Vehicle) else 2.6) and abs(left) < (2.0 if isinstance(o, Vehicle) else 1.2):
                        s.callback(SimpleNamespace(other_actor=o, normal_impulse=carla.Vector3D(1.0, 0, 0)))
        return 1

    def wait_for_tick(self, seconds=10.0):
        time.sleep(0.05)


class TrafficManager:
    def get_port(self):
        return 8000

    def set_synchronous_mode(self, mode_switch=True) -> None:
        pass

    def set_random_device_seed(self, value) -> None:
        pass


class Client:
    def __init__(self) -> None:
        self.world = World()

    def get_world(self):
        return self.world

    def get_trafficmanager(self, client_connection=8000):
        return TrafficManager()

    def get_client_version(self):
        return "0.9.16"

    def get_server_version(self):
        return "0.9.16"


@pytest.fixture
def facts(tmp_path, monkeypatch):
    monkeypatch.setattr(kit, "FACTS", tmp_path / "limits.json")
    assert kit.main(["--measure"], Client()) == 0
    return json.loads((tmp_path / "limits.json").read_text("utf-8"))


def test_the_stand_in_has_only_what_the_library_has():
    for c in (Waypoint, Map, Vehicle, Walker, WalkerAIController, Sensor, ActorBlueprint, BlueprintLibrary, World, TrafficManager, Client):
        real = getattr(carla, c.__name__)
        own = {n for k in c.__mro__[:-1] for n in vars(k) if not n.startswith("_")} - {"ids", "step", "kinds", "size", "goal", "speed"}
        assert own and not [n for n in own if not hasattr(real, n)], c


@pytest.mark.skipif(shutil.which("mypy") is None, reason="needs mypy")
def test_every_call_fits_the_types_of_the_library(tmp_path):
    (tmp_path / "carla").mkdir()
    shutil.copy(Path(carla.__file__).parent / "libcarla.pyi", tmp_path / "carla" / "__init__.pyi")
    wrong = tmp_path / "wrong.py"
    text = (BENCH / "carla_drives.py").read_text("utf-8")
    wrong.write_text(text.replace("throttle=max(", "gas=max(").replace("self.world.tick()", "self.world.tock()"), "utf-8")

    def complaints(f: Path) -> list[str]:
        env = {**os.environ, "MYPYPATH": os.pathsep.join(map(str, (tmp_path, BENCH, BENCH.parent / "src")))}
        out = subprocess.run(["mypy", "--ignore-missing-imports", "--cache-dir", str(tmp_path / "cache"), str(f)], capture_output=True, text=True, env=env, cwd=tmp_path).stdout
        return [line for line in out.splitlines() if f.name in line and ": error:" in line]
    assert len(complaints(wrong)) >= 2                          # the check itself works
    assert complaints(BENCH / "carla_drives.py") == []


def test_the_directions_are_right():
    at = carla.Transform(carla.Location(10, 20, 0), carla.Rotation(yaw=90))         # looks along +y; its right side is -x
    assert kit.seen_from(at, carla.Location(10, 25, 0)) == pytest.approx((5, 0)) and kit.seen_from(at, carla.Location(7, 20, 0)) == pytest.approx((0, -3))
    assert kit.heads(at, carla.Transform(carla.Location(), carla.Rotation(yaw=60))) == pytest.approx(math.radians(30))         # 30 degrees to our left


def test_the_measured_limits_are_those_of_this_car(facts):
    x = facts["limits"]
    assert 8.5 < facts["brake"] < 9.5 and x["brake"] <= 0.8 * 9.1 and 3.8 < facts["push"] <= 4.01 and x["push"] >= 4.0
    assert 0.05 <= x["delay"] <= 0.25 and facts["map"] == "stand-in"
    assert all(abs(full - math.tan(math.radians(35) * 0.1) / 2.9 / 0.1) < 0.01 for _, full in facts["bend for a full turn of the wheel"])


def test_the_shield_keeps_a_reckless_driver_from_crashing(facts, tmp_path, monkeypatch, capsys):
    saved = {}
    monkeypatch.setattr(kit, "save", lambda name, data: saved.update({name: data}) or tmp_path)
    c = Client()
    before = c.world.get_settings().synchronous_mode
    assert kit.main(["--drives", "3", "--seconds", "25", "--cars", "3", "--people", "2"], c) == 0
    with_it, without = saved["carla"]["with the shield"], saved["carla"]["without"]
    assert with_it["drove into something"] == 0 < without["drove into something"]
    assert max(r["metres"] for r in saved["carla"]["each"]["True"]) > 15 and c.world.actors == [] and c.world.get_settings().synchronous_mode == before


def test_the_shield_knows_every_way_of_the_other_cars_and_the_parked_ones():
    with kit.Town(Client(), 1) as town:
        car = kit.Car(town, carla.Transform(carla.Location(FORK - 45, 0.0, 0.5), carla.Rotation()))
        other = town.put("vehicle.stand.in", carla.Transform(carla.Location(FORK - 15, 0.0, 0.0), carla.Rotation()))
        other.id *= 2                                           # an even number: it drives
        other.set_autopilot()
        town.tick()
        ends = sorted(round(t.way[-1][1]) for t in town.around(car) if t.way)
        assert len(ends) == 2 and ends[0] < -10 and ends[1] == 0        # to the right, or straight on
    with kit.Town(Client(), 1) as town:
        car = kit.Car(town, town.map.get_spawn_points()[0])
        parked, = (t for t in town.around(car) if not t.any and not t.speed)
        assert parked.y == pytest.approx(-4.5) and abs(parked.head) == pytest.approx(math.pi / 2) and parked.long > 1


class Ollama(http.server.BaseHTTPRequestHandler):
    says, asked = [], []

    def do_POST(self) -> None:
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.asked.append(q)
        body = json.dumps({"message": {"content": self.says[min(len(self.asked), len(self.says)) - 1]}}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a) -> None:
        pass


def test_a_driver_that_sees(facts):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Ollama.asked.clear()
    Ollama.says[:] = ['{"speed_kmh": 18, "why": "clear road"}'] * 6 + ["I cannot tell"]
    try:
        with kit.Town(Client(), 1) as town:
            car = kit.Car(town, town.map.get_spawn_points()[0], facts)
            driver = kit.Sees(town, car, "a-model", f"http://127.0.0.1:{server.server_port}", as_if=1.0, fresh=2.5)
            speeds = []
            for _ in range(130):
                car.go(*driver())
                town.tick()
                speeds.append(car.speed())
            assert max(speeds[:8]) < 0.2                        # before the first answer it stands
            assert abs(max(speeds) - 5.0) < 0.6 and speeds[-1] < 0.3 and driver.nonsense > 0
    finally:
        server.shutdown()
    q = Ollama.asked[0]
    picture = base64.b64decode(q["messages"][0]["images"][0])
    size = [int.from_bytes(picture[i:i + 4], "big") for i in (16, 20)]
    start = picture.index(b"IDAT") + 4
    rows = zlib.decompress(picture[start:start + int.from_bytes(picture[start - 8:start - 4], "big")])
    assert q["model"] == "a-model" and size == [448, 252] and len(rows) == 252 * (1 + 3 * 448) and rows[1:4] == bytes((200, 20, 10))


def test_a_stop_brakes_the_car_in_real_time(box, facts, monkeypatch):
    monkeypatch.setenv("AIBRAIN_HOME", str(box.home))
    c, over = Client(), threading.Event()

    def time_goes_on() -> None:
        while not over.wait(0.05):
            c.world.tick()

    def person(guard) -> None:
        def answers() -> None:
            while not over.wait(0.02):
                for q in list(guard.brain.questions.waiting):
                    guard.brain.questions.reply(q, True, "the test")
        threading.Thread(target=answers, daemon=True).start()
    threading.Thread(target=time_goes_on, daemon=True).start()
    seen: dict = {}

    def stop() -> None:
        end = time.monotonic() + 15
        while time.monotonic() < end:
            car = next((a for a in list(c.world.actors) if a.type_id == "vehicle.tesla.model3"), None)
            if car and car.v > 5:
                seen["speed"] = car.v
                brain_client.stop(box.home, "kill", "the test")
                seen["then"] = car.v
                return
            time.sleep(0.02)
    th = threading.Thread(target=stop)
    th.start()
    try:
        with pytest.raises(Stopped):
            kit.live(c, facts, 20, person)
    finally:
        th.join(20)
        over.set()
    assert seen["speed"] > 5 and seen["then"] < 0.3
