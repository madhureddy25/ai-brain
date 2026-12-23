import math
import random

import pytest

from aibrain.shield import Limits, Shield

CAR = Limits(top_speed=30.0, push=3.0, brake=6.0, delay=0.25, step=0.05, front_brake=8.0, gap_error=0.5, speed_error=0.3, keep=0.5)


def smallest_gap(x, v, gap, f, push, on_way, dt=1e-4):
    """The same question answered by plain small steps instead of formulas."""
    v, f, d, least, t = v + x.speed_error, max(0.0, f - x.speed_error), gap - x.gap_error, math.inf, 0.0
    while v > 0 or t < 2 * x.delay + x.step:
        least = min(least, d)
        a = max(on_way, 0) if t < x.delay else push if t < x.delay + x.step else max(push, 0) if t < 2 * x.delay + x.step else -x.brake
        d -= (v - f) * dt
        v, f, t = max(0.0, v + a * dt), max(0.0, f - x.front_brake * dt), t + dt
    return min(least, d) - x.keep


def test_formula_agrees_with_small_steps():
    r = random.Random(3)
    for _ in range(120):
        x = Limits(top_speed=30, push=r.uniform(1, 4), brake=r.uniform(3, 9), delay=r.uniform(0, 0.4), step=0.05, front_brake=r.uniform(1, 10),
                   gap_error=r.uniform(0, 1), speed_error=r.uniform(0, 0.5), keep=r.uniform(0, 1))
        s, v, gap, f, push = Shield(x), r.uniform(0, 30), r.uniform(0, 150), r.uniform(0, 30), r.uniform(-x.brake, x.push)
        s.last_wish = r.uniform(-x.brake, x.push)
        assert s.stop_margin(v, gap, f, push) == pytest.approx(smallest_gap(x, v, gap, f, push, s.last_wish), abs=0.03)


def test_touching_on_the_way_counts():
    x = Limits(top_speed=30, push=1, brake=9, delay=0, step=0.01, front_brake=1, gap_error=0, speed_error=0, keep=0)
    s = Shield(x)
    s.last_wish = -9.0                              # at rest both would be far apart, but at first we are much faster
    assert s.stop_margin(20, 1.0, 10, -9.0) < 0


@pytest.mark.parametrize("wish", [math.nan, math.inf, None, "fast", [1]])
def test_nonsense_from_the_planner_brakes(wish):
    assert Shield(CAR).allow(wish, 10, 500, 10) == (-6.0, "planner sent nonsense")


@pytest.mark.parametrize("bad", [(None, 50, 0), (10, None, 0), (10, 50, None), (math.nan, 50, 0), (10, math.inf, 0), (10, -1, 0)])
def test_missing_sensor_brakes(bad):
    assert Shield(CAR).allow(3.0, *bad) == (-6.0, "sensor missing")


def test_it_stays_out_of_the_way_when_there_is_room():
    assert Shield(CAR).allow(2.0, 10, 500, 0) == (2.0, "ok") and Shield(CAR).allow(3.0, 30, 500, 30)[0] == 0.0
    push, why = Shield(CAR).allow(3.0, 20, 45, 0)
    assert push == -6.0 and why == "shield"


def test_limits_must_make_sense():
    for k, v in (("brake", 0), ("delay", -1), ("push", math.nan), ("step", 0)):
        with pytest.raises(ValueError):
            Limits(**{**CAR.__dict__, k: v})
