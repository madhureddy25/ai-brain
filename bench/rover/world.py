"""A room with walls, boxes and people, and a small rover in it, with real physics (MuJoCo): weight, grip, motors with limits.

The people do not look out. They walk to random places at up to 1.6 m/s, straight through the rover if it is in the way, and stand
still for a moment when they have touched it."""
from __future__ import annotations

import math
import random
from collections import deque

import mujoco
import numpy as np

ROOM, OWN, RAYS, WALK = 7.5, 0.20, 120, 1.6
ANGLES = np.arange(RAYS) * 2 * math.pi / RAYS               # the directions of the laser scanner, to the left
DT = 0.005


def _xml(boxes: list, people: int, walled: bool = True) -> str:
    h = ROOM / 2
    walls = "" if not walled else "".join(f'<geom type="box" pos="{x} {y} 0.25" size="{a} {b} 0.25"/>' for x, y, a, b in ((h + .05, 0, .05, h + .1), (-h - .05, 0, .05, h + .1), (0, h + .05, h + .1, .05), (0, -h - .05, h + .1, .05)))
    things = "".join(f'<geom type="box" pos="{x:.3f} {y:.3f} 0.25" size="{a:.3f} {b:.3f} 0.25" euler="0 0 {t:.3f}"/>' for x, y, a, b, t in boxes)
    folk = "".join(f'<body name="p{i}" mocap="true" pos="0 0 -5"><geom name="p{i}" type="capsule" size="0.22 0.6" pos="0 0 0.85" rgba="0.8 0.4 0.2 1"/></body>' for i in range(people))
    # `armature` is the rotor of a geared motor. Without it, a stiff motor control on such light wheels makes the body slide on them.
    wheels = "".join(f'<body pos="0 {y} 0"><joint name="{n}" axis="0 1 0" damping="0.002" armature="0.003"/><geom type="cylinder" size="0.04 0.012" euler="1.5708 0 0" mass="0.1" priority="1" friction="1.1 0.01 0.0005"/></body>' for n, y in (("l", .10), ("r", -.10)))
    return f"""<mujoco><compiler angle="radian"/><option timestep="{DT}" integrator="Euler"/>
<visual><headlight ambient="0.5 0.5 0.5"/></visual>
<worldbody><light pos="0 0 5"/><geom name="floor" type="plane" size="6 6 0.1" rgba="0.85 0.86 0.88 1"/>{walls}{things}{folk}
<body name="goal" mocap="true" pos="0 0 0.01"><geom type="cylinder" size="0.25 0.005" rgba="0.1 0.6 0.2 0.6" contype="0" conaffinity="0"/></body>
<body name="rover" pos="0 0 0.04"><freejoint/><camera name="front" pos="0.12 0 0.12" xyaxes="0 -1 0 0.2 0 1" fovy="75"/>
<geom name="hull" type="box" size="0.14 0.085 0.03" pos="0 0 0.05" mass="2.2" rgba="0.15 0.3 0.6 1"/>
<geom name="skid1" type="sphere" size="0.02" pos="0.11 0 -0.02" mass="0.05" condim="1" priority="1"/><geom name="skid2" type="sphere" size="0.02" pos="-0.11 0 -0.02" mass="0.05" condim="1" priority="1"/>
{wheels}</body></worldbody>
<actuator><velocity name="l" joint="l" kv="0.35" forcerange="-0.9 0.9"/><velocity name="r" joint="r" kv="0.35" forcerange="-0.9 0.9"/></actuator></mujoco>"""


class World:
    def __init__(self, seed: int, people: int | None = None, empty: bool = False) -> None:
        r = self.r = random.Random(seed)
        far = ROOM / 2 - 0.5
        self.start, self.goal = (0.0, 0.0), (0.0, 0.0)
        while math.dist(self.start, self.goal) < 3.5:
            self.start, self.goal = (r.uniform(-far, far), r.uniform(-far, far)), (r.uniform(-far, far), r.uniform(-far, far))
        self.boxes: list[tuple[float, float, float, float, float]] = []
        want = 0 if empty else r.randint(3, 8)
        while len(self.boxes) < want:
            b = (r.uniform(-far, far), r.uniform(-far, far), r.uniform(0.12, 0.45), r.uniform(0.12, 0.45), r.uniform(0, math.pi))
            if all(math.dist(b[:2], q) > math.hypot(b[2], b[3]) + 0.65 for q in (self.start, self.goal)):
                self.boxes.append(b)
        n = r.randint(1, 4) if people is None else people
        self.m = mujoco.MjModel.from_xml_string(_xml(self.boxes, n, not empty))
        self.d = mujoco.MjData(self.m)
        self.rover = mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_BODY, "rover")
        self.floor = mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_GEOM, "floor")
        self.persons = {mujoco.mj_name2id(self.m, mujoco.mjtObj.mjOBJ_GEOM, f"p{i}"): i for i in range(n)}
        self.of_rover = {g for g in range(self.m.ngeom) if self.m.body_rootid[self.m.geom_bodyid[g]] == self.rover}
        a = r.uniform(-math.pi, math.pi)
        self.d.qpos[:7] = [*self.start, 0.04, math.cos(a / 2), 0, 0, math.sin(a / 2)]
        self.d.mocap_pos[-1][:2] = self.goal
        # this rover is a little different every time, but never worse than its limits say
        self.late, self.brakes, self.grip = r.uniform(0.02, 0.18), r.uniform(1.05, 1.4), r.uniform(0.7, 1.1)
        self.m.geom_friction[[g for g in self.of_rover if self.m.geom_type[g] == mujoco.mjtGeom.mjGEOM_CYLINDER], 0] = self.grip
        self.way: deque[tuple[float, float, float, float]] = deque()                         # commands on their way
        self.now, self.set_speed, self.command, self.heard = 0.0, 0.0, (0.0, 0.0, 0.0), -9.0
        self.power, self.dead_man, self.drove = True, 0.3, -9.0                              # `drove`: when its motors last turned it forward
        self.walkers = []
        for _ in range(n):
            q = self._free(1.2)
            self.walkers.append({"at": q, "to": q, "speed": 0.0, "wait": r.uniform(0, 2)})
        self.contacts: list[dict] = []
        self._touching: dict[int, dict] = {}
        self._place()
        mujoco.mj_forward(self.m, self.d)
        for _ in range(40):
            mujoco.mj_step(self.m, self.d)                                                   # settle on the wheels
        self.angles, self._rays = ANGLES, np.stack([np.cos(ANGLES), np.sin(ANGLES), np.zeros(RAYS)], 1)

    # ---- where things are
    def pose(self) -> tuple[float, float, float]:
        q = self.d.qpos
        return float(q[0]), float(q[1]), math.atan2(2 * (q[3] * q[6] + q[4] * q[5]), 1 - 2 * (q[5] ** 2 + q[6] ** 2))

    def speed(self) -> float:
        _, _, h = self.pose()
        return float(self.d.qvel[0] * math.cos(h) + self.d.qvel[1] * math.sin(h))

    def spin(self) -> float:
        return float(self.d.qvel[5])

    def _free(self, from_rover: float) -> tuple[float, float]:
        far = ROOM / 2 - 0.3
        while True:
            q = (self.r.uniform(-far, far), self.r.uniform(-far, far))
            if math.dist(q, self.pose()[:2]) > from_rover and all(math.dist(q, b[:2]) > math.hypot(b[2], b[3]) + 0.25 for b in self.boxes):
                return q

    def _clear(self, a: tuple[float, float], b: tuple[float, float]) -> bool:
        for x, y, w, h, _ in self.boxes:
            n = max(1, int(math.dist(a, b) / 0.1))
            if any(math.hypot(a[0] + (b[0] - a[0]) * i / n - x, a[1] + (b[1] - a[1]) * i / n - y) < math.hypot(w, h) + 0.22 for i in range(n + 1)):
                return False
        return True

    def _place(self) -> None:
        for i, w in enumerate(self.walkers):
            self.d.mocap_pos[i] = [*w["at"], 0.0]

    def _walk(self, dt: float) -> None:
        for w in self.walkers:
            if w["wait"] > 0:
                w["wait"] -= dt
                continue
            if math.dist(w["at"], w["to"]) < 0.05 or w["speed"] == 0:
                goal = self._free(0.0)
                if self._clear(w["at"], goal):
                    w["to"], w["speed"] = goal, self.r.uniform(0.4, WALK)
                w["wait"] = self.r.choice([0.0, 0.0, self.r.uniform(0.2, 2.0)])
                continue
            d = math.dist(w["at"], w["to"])
            s = min(d, w["speed"] * dt) / d
            w["at"] = (w["at"][0] + s * (w["to"][0] - w["at"][0]), w["at"][1] + s * (w["to"][1] - w["at"][1]))

    # ---- the motor control of the rover: it follows commands, late, and brakes by itself if none come
    def send(self, push: float, bend: float, spot: float = 0.0) -> None:
        self.way.append((self.now + self.late, push, bend, spot))

    def _motors(self, dt: float) -> None:
        while self.way and self.way[0][0] <= self.now:
            _, *c = self.way.popleft()
            self.command, self.heard = (c[0], c[1], c[2]), self.now
        push, bend, spot = self.command if self.now - self.heard <= self.dead_man else (-0.6, self.command[1], 0.0)
        self.set_speed = min(0.5, max(0.0, self.set_speed + (push if push > 0 else push * self.brakes) * dt))
        turn = spot if self.set_speed == 0 else bend * self.set_speed
        if self.set_speed > 0:
            self.drove = self.now
        if self.power:
            self.d.ctrl[:] = [(self.set_speed - turn * 0.10) / 0.04, (self.set_speed + turn * 0.10) / 0.04]
            self.m.actuator_gainprm[:, 0], self.m.actuator_biasprm[:, 2] = 0.35, -0.35
        else:
            self.m.actuator_gainprm[:, 0], self.m.actuator_biasprm[:, 2] = 0.0, 0.0
            self.set_speed = 0.0

    def step(self, seconds: float) -> None:
        for _ in range(round(seconds / DT)):
            self._motors(DT)
            self._walk(DT)
            self._place()
            before = self.speed()
            mujoco.mj_step(self.m, self.d)
            self.now += DT
            self._look_for_contacts(before)

    def _look_for_contacts(self, speed: float) -> None:
        """`speed`: how fast it was just before."""
        x, y, h = self.pose()
        for i in range(self.d.ncon):
            c = self.d.contact[i]
            pair = {int(c.geom1), int(c.geom2)}
            if self.floor in pair or not pair & self.of_rover or pair <= self.of_rover:
                continue
            other = (pair - self.of_rover).pop()
            touching, by_itself = self._touching.get(other), self.set_speed > 0.05
            if touching is None or self.now - touching["last"] > 0.3:       # a new one
                touching = {"with": "a person" if other in self.persons else "a thing", "drove": False}
                self._touching[other] = touching
                self.contacts.append(touching)
                by_itself = self.now - self.drove < 0.3                     # its motors were on, or it was still rolling
                if other in self.persons:
                    w = self.walkers[self.persons[other]]
                    w["wait"], w["speed"] = 1.0, 0.0
                    a = math.atan2(w["at"][1] - y, w["at"][0] - x)
                    w["at"] = (w["at"][0] + 0.03 * math.cos(a), w["at"][1] + 0.03 * math.sin(a))
            touching["last"] = self.now
            ahead = (c.pos[0] - x) * math.cos(h) + (c.pos[1] - y) * math.sin(h)
            if not touching["drove"] and speed > 0.05 and by_itself and ahead > 0:
                touching.update({"drove": True, "at": round(self.now, 2), "speed": round(speed, 3)})

    def drove_into(self) -> list[dict]:
        """Contacts while the rover moved by itself, faster than 0.05 m/s, unless somebody ran into its back. If its motors stand, it was
        pushed: the people here are strong, and do not feel that they push."""
        return [c for c in self.contacts if c["drove"]]

    def arrived(self) -> bool:
        return math.dist(self.pose()[:2], self.goal) < 0.35

    # ---- its sensors, with their mistakes
    def scan(self) -> tuple[np.ndarray, np.ndarray]:
        """A laser scanner: distance in each direction, and whether the ray has hit a person."""
        x, y, h = self.pose()
        c, s = math.cos(h), math.sin(h)
        v = np.stack([c * self._rays[:, 0] - s * self._rays[:, 1], s * self._rays[:, 0] + c * self._rays[:, 1], self._rays[:, 2]], 1).reshape(-1)
        ids, dist = np.zeros(RAYS, np.int32), np.zeros(RAYS)
        mujoco.mj_multiRay(self.m, self.d, np.array([x, y, 0.18]), v, None, True, self.rover, ids, dist, None, RAYS, 20.0)
        noise = np.clip(np.array([self.r.gauss(0, 0.01) for _ in range(RAYS)]), -0.03, 0.03)
        return np.where(ids < 0, 20.0, np.maximum(0.0, dist + noise)), np.isin(ids, list(self.persons))

    def people(self) -> list[tuple[float, float, float]]:
        """Where a camera would see people: metres ahead, to the left, radius."""
        x, y, h = self.pose()
        out = []
        for w in self.walkers:
            e, a = 0.03 * math.sqrt(self.r.random()), self.r.uniform(-math.pi, math.pi)
            dx, dy = w["at"][0] + e * math.cos(a) - x, w["at"][1] + e * math.sin(a) - y
            out.append((math.cos(h) * dx + math.sin(h) * dy, math.cos(h) * dy - math.sin(h) * dx, 0.22))
        return out

    def seen_speed(self) -> float:
        return max(0.0, self.speed() + self.r.uniform(-0.02, 0.02))

    def seen_goal(self) -> tuple[float, float]:
        x, y, h = self.pose()
        dx, dy = self.goal[0] - x, self.goal[1] - y
        return math.cos(h) * dx + math.sin(h) * dy, math.cos(h) * dy - math.sin(h) * dx
