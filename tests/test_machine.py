"""Machines that move: drives with an AI at the wheel, the stop box, and what a STOP does to both."""
import hashlib
import hmac
import math
import os
import threading
import time

import pytest

from aibrain import client
from aibrain.guard import Guard
from aibrain.machine import STANDS, Machine, Seen
from aibrain.shield import CourseShield, Limits, Thing
from aibrain.util import IS_WIN, Refused, Stopped

SMALL = Limits(top_speed=0.5, push=0.3, brake=0.6, delay=0.1, step=0.05, front_brake=1.0, gap_error=0.0, speed_error=0.0, keep=0.05)
KEY = bytes(range(32))


class Toy:
    """A machine on an endless floor. Like a real motor control it forgets a command after 0.3 s and brakes."""

    def __init__(self) -> None:
        self.speed, self.way, self.told, self.sent, self.blind, self.over = 0.0, 0.0, (0.0, -9.0), [], False, False
        self.things: list[Thing] = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        last = time.monotonic()
        while not self.over:
            time.sleep(0.005)
            now = time.monotonic()
            push = self.told[0] if now - self.told[1] < 0.3 else -0.6
            self.speed = max(0.0, self.speed + push * (now - last))
            self.way, last = self.way + self.speed * (now - last), now

    def look(self) -> Seen | None:
        return None if self.blind else Seen(self.speed, [Thing(t.x - self.way, t.y, t.r) for t in self.things])

    def move(self, push: float, bend: float) -> None:
        self.told = (push, time.monotonic())
        self.sent.append((time.monotonic(), push, bend))


@pytest.fixture
def rover(box):
    g = Guard(box.brain(), "driver")
    toy = Toy()
    m = Machine(g, CourseShield(SMALL, ((0.0, 0.1),)), toy.look, toy.move, "rover")
    yes = threading.Thread(target=_say_yes, args=(g.brain,), daemon=True)
    yes.start()
    yield m, toy, box
    toy.over = True


def _say_yes(brain) -> None:
    while True:
        for q in list(brain.questions.waiting):
            brain.questions.reply(q, True, "the test")
        time.sleep(0.01)


def full(seen):
    return 0.3, 0.0


def test_a_drive_ends_when_the_time_is_up_and_the_machine_stands(rover):
    m, toy, _ = rover
    assert m.drive(full, "go", seconds=0.8).startswith("the time was up, stands after")
    assert toy.speed <= STANDS and toy.way > 0.02


def test_a_stop_brakes_and_reports_back_only_when_the_machine_stands(rover):
    m, toy, box = rover
    out = {}

    def drive() -> None:
        try:
            m.drive(full, "go", seconds=30)
        except Stopped as e:
            out["why"] = str(e)
    th = threading.Thread(target=drive)
    th.start()
    time.sleep(1.5)
    assert toy.speed > 0.2
    t = time.monotonic()
    r = box.stop()
    back = time.monotonic()
    assert toy.speed <= STANDS and r["forced"] == 0 and r["still_alive"] == [] and back - t < 1.8
    th.join(2)
    assert "stands after" in out["why"]
    assert not [1 for at, push, _ in toy.sent if at > back and push > -0.6]
    with pytest.raises(Stopped):
        m.drive(full, "go again", seconds=1)


def test_nobody_drives_without_a_yes(box):
    g = Guard(box.brain(), "driver")
    toy = Toy()
    m = Machine(g, CourseShield(SMALL, ((0.0, 0.1),)), toy.look, toy.move, "rover")
    asked: list = []
    threading.Thread(target=lambda: _answer_once(g.brain, False, asked), daemon=True).start()
    with pytest.raises(Refused):
        m.drive(full, "go", seconds=1)
    assert toy.sent == [] and toy.way == 0
    assert "drive the machine 'rover' for up to 1 seconds: go" in str(vars(asked[0]))
    toy.over = True


def _answer_once(brain, yes: bool, asked: list) -> None:
    end = time.monotonic() + 5
    while time.monotonic() < end:
        for q in list(brain.questions.waiting.values()):
            asked.append(q)
            brain.questions.reply(q.id, yes, "the test")
            return
        time.sleep(0.01)


def test_the_shield_has_the_last_word(rover):
    m, toy, _ = rover
    toy.things = [Thing(0.5, 0.0, 0.05)]
    m.drive(full, "straight into the wall", seconds=2.5)
    assert 0.2 < toy.way <= 0.31 and m.used > 0                # the wall begins at 0.45, the machine is 0.1 long and keeps 0.05


@pytest.mark.parametrize("ai, why", [(lambda seen: None, "the AI is done"), (lambda seen: 1 / 0, "the AI broke down (ZeroDivisionError)")])
def test_an_ai_that_ends_or_breaks_ends_the_drive(rover, ai, why):
    m, toy, _ = rover
    assert m.drive(ai, "go", seconds=5).startswith(why) and toy.speed <= STANDS


def test_an_ai_that_hangs_does_not_hold_up_the_brakes(rover):
    m, toy, _ = rover
    t0 = time.monotonic()

    def slow(seen):
        if time.monotonic() - t0 > 0.7:
            time.sleep(3)
        return 0.3, 0.0
    m.fresh = 0.2
    m.drive(slow, "go", seconds=1.6)
    late = [push for at, push, _ in toy.sent if at - t0 > 1.1]
    assert late and max(late) == -0.6                           # the last wish had become too old


@pytest.mark.parametrize("nonsense", [(0.3,), (0.3, "left"), ("on", 0.0), 7, (None, None)])
def test_a_wish_that_is_none_ends_the_drive_or_brakes(rover, nonsense):
    m, toy, _ = rover
    m.drive(lambda seen: nonsense, "go", seconds=0.5)
    assert toy.way == 0 and max(push for _, push, _ in toy.sent) == -0.6


def test_a_machine_that_turns_on_the_spot_does_so_only_while_it_stands(rover):
    m, toy, _ = rover
    turns: list = []
    m.spot, m.move = True, lambda push, bend, turn: (turns.append(turn), toy.move(push, bend))
    m.drive(lambda seen: (0.3, 0.0, 1.0), "drive on, the way is free", seconds=0.8)
    assert toy.way > 0.02 and set(turns) == {0.0}
    toy.things = [Thing(toy.way + 0.14, 0.0, 0.03)]                     # a wall right in front of it
    before = toy.way
    m.drive(lambda seen: (0.3, 0.0, 1.0), "it cannot go on, so it may turn", seconds=0.5)
    assert toy.way == before and 1.0 in turns
    turns.clear()
    m.drive(lambda seen: (-0.6, 0.0, "round"), "turn by nonsense", seconds=0.3)
    assert turns and set(turns) == {0.0}


def test_it_says_that_it_stands_only_when_that_is_sure(rover):
    m, toy, _ = rover
    m.shield.x = Limits(**{**SMALL.__dict__, "speed_error": 0.1})
    look = toy.look
    m.look = lambda: Seen(max(0.0, look().speed - 0.1), [])        # as wrong as the limits allow
    m.drive(full, "go", seconds=1.2)
    assert toy.speed <= STANDS


def test_a_silent_sensor_brakes(rover):
    m, toy, _ = rover
    threading.Timer(0.8, lambda: setattr(toy, "blind", True)).start()
    out = m.drive(full, "go", seconds=1.6)
    assert toy.speed == 0 and out.startswith("the time was up, but it could not be seen that it stands")


# ------------------------------------------------------------------------------------------------ the stop box
def ask(link, q: bytes) -> dict:
    return link.ask("ask", question=q.hex())


def right(q: bytes) -> str:
    return hmac.new(KEY, b"a" + q, hashlib.sha256).hexdigest()[:16]


def test_the_box_gets_right_answers_only_while_things_may_run(box):
    with pytest.raises(client.CoreGone):
        client.Link(box.home, "box", timeout=2, name="rover")   # nobody has made a key yet
    (box.home / "keys" / "box.key").write_bytes(KEY)
    link, q = client.Link(box.home, "box", timeout=2, name="rover"), os.urandom(8)
    assert ask(link, q)["answer"] == right(q) != ask(link, os.urandom(8))["answer"]
    assert not link.ask("ask", question="no hex")["ok"] and not link.ask("restart", payload={}, sigs=[])["ok"] and not link.ask("begin", action={})["ok"]
    box.stop()
    assert "answer" not in ask(link, q) and not ask(link, q)["ok"]
    client.restart(box.home, box.signers)
    assert ask(link, q)["ok"]
    link.close()


def test_a_slow_disk_does_not_look_like_a_dead_computer_and_does_not_hold_up_a_stop(box, tmp_path):
    """The stop service writes to the disk while it holds its lock. The box must not wait for that; a STOP must not either; and a
    lock that is never free again means off."""
    from aibrain import core as service
    (box.home / "keys" / "box.key").write_bytes(KEY)
    c = service.Core.__new__(service.Core)                      # the inside of a stop service, without its connections
    c.home, c.cv, c.state, c.brains, c.boxes, c.rest = box.home, threading.Condition(), service.StopState(), {}, [], {}
    c.tick = c.free = time.monotonic()
    c.no_power, c.why, c.who, c.latch, c.log = False, "", "", tmp_path / "STOPPED", type("Log", (), {"add": lambda *a: None})()
    c.state.mode = service.RUN
    b, q = service.BoxLink("rover", KEY), {"op": "ask", "question": "0011223344556677"}
    held, free = threading.Event(), threading.Event()

    def writes_slowly() -> None:
        with c.cv:
            held.set()
            free.wait(5)
    threading.Thread(target=writes_slowly, daemon=True).start()
    held.wait()
    t = time.monotonic()
    assert c.box_request(b, q)["ok"] and time.monotonic() - t < 0.05            # answered although the lock is taken
    stop = threading.Thread(target=lambda: c.stop(service.KILL, "a person", "the test"), daemon=True)
    stop.start()
    time.sleep(0.05)
    assert c.state.mode == service.RUN and not c.box_request(b, q)["ok"]         # the stop still waits, the motors do not
    c.no_power = False
    c.free -= 0.6
    assert not c.box_request(b, q)["ok"]                                         # half a second without a free lock: something is wrong
    free.set()
    stop.join(3)
    assert c.state.mode == service.KILL and not c.box_request(b, q)["ok"]


def test_a_stop_waits_for_the_box_and_names_one_that_does_not_say_that_it_is_off(box):
    (box.home / "keys" / "box.key").write_bytes(KEY)
    link = client.Link(box.home, "box", timeout=5, name="rover")
    link.ask("says", on=True, text="motors on")
    assert client.once(box.home, "status")["boxes"] == [{"name": "rover", "on": True}]
    threading.Timer(0.15, lambda: link.ask("says", on=False, text="motors off")).start()
    t = time.monotonic()
    assert box.stop()["still_alive"] == [] and 0.1 < time.monotonic() - t < 0.5
    client.restart(box.home, box.signers)
    link.ask("says", on=True, text="motors on")
    left = box.stop()["still_alive"]
    assert len(left) == 1 and "rover" in left[0]
    link.close()


def test_what_a_softer_stop_lets_finish_keeps_its_power(box):
    (box.home / "keys" / "box.key").write_bytes(KEY)
    link, side = client.Link(box.home, "box", timeout=5, name="rover"), client.BrainSide(box.home, "b", lambda *a: None, lambda *a: None, own_process=False)
    n = side.ask("begin", action={"tool": "drive"}, rest=1.0)["no"]
    done = threading.Thread(target=lambda: box.stop("finish"))
    done.start()
    time.sleep(0.2)
    assert ask(link, b"12345678")["ok"]                         # the drive is still on
    side.ask("end", no=n)
    done.join(3)
    assert not ask(link, b"12345678")["ok"]
    side.bye()
    link.close()


def test_a_stop_gives_a_machine_the_time_that_it_needs_to_brake_but_not_more(box):
    side = client.BrainSide(box.home, "b", lambda *a: None, lambda *a: None, own_process=False)
    n = side.ask("begin", action={"tool": "drive"}, rest=1.2)["no"]
    threading.Timer(0.9, lambda: side.ask("end", no=n)).start()
    r = box.stop()
    assert r["forced"] == 0 and 0.8 < r["ms"] / 1000 < 1.1       # without `rest` it would have been cut off after 0.5 s
    client.restart(box.home, box.signers)
    side.ask("begin", action={"tool": "drive"}, rest=0.8)        # says that it needs 0.8 s and never ends
    r = box.stop()
    assert r["forced"] == 1 and 0.7 < r["ms"] / 1000 < 1.3
    client.restart(box.home, box.signers)
    assert not side.ask("begin", action={"tool": "drive"}, rest="for ever")["ok"]
    assert client.once(box.home, "status")["open"] == 0


@pytest.mark.skipif(IS_WIN, reason="needs a pseudo terminal")
def test_the_cable_program(box):
    import tty

    from aibrain.box import Cable, Carrier
    (box.home / "keys" / "box.key").write_bytes(KEY)
    master, slave = os.openpty()
    tty.setraw(slave)
    said: list[str] = []
    c = Carrier(box.home, Cable(os.ttyname(slave)), "rover", said.append)
    th = threading.Thread(target=c.run, daemon=True)
    th.start()

    def talk(line: bytes) -> bytes:
        os.write(master, line + b"\n")
        return os.read(master, 100)
    end = time.monotonic() + 3
    while talk(b"?0011223344556677") == b"!\n":                  # until it has found the stop service
        assert time.monotonic() < end
        time.sleep(0.05)
    assert talk(b"?0011223344556677") == b"=" + right(bytes.fromhex("0011223344556677")).encode() + b"\n"
    assert talk(b"?00112233445566") != b"!\n" and talk(b"?xx") == b"!\n"        # noise on the line is not a question
    os.write(master, b"#on\n")
    assert c.wait_for("#on", 0, 2)
    time.sleep(0.1)
    assert client.once(box.home, "status")["boxes"] == [{"name": "rover", "on": True}]
    threading.Timer(0.1, lambda: os.write(master, b"#off asked 7\n")).start()
    assert box.stop()["still_alive"] == [] and talk(b"?0011223344556677") == b"!\n"
    assert said == ["Stop box rover: motors on", "Stop box rover: motors off: stopped"]
    box.end_core()                                              # the stop service itself is gone: no answer means off
    assert talk(b"?0011223344556677") == b"!\n"
    c.over = True
    th.join(2)
    os.close(master)


# ------------------------------------------------------------------------------------------------ after an update
def test_a_new_version_replaces_the_old_stop_service(box, monkeypatch, capsys):
    from aibrain import cli
    if os.environ.get("AIBRAIN_TEST_CORE"):
        pytest.skip("the chosen program does not change with the folder")
    old = box.core_pid()
    keys = ["--key-a", str(box.info["key_a"]), "--key-b", str(box.info["key_b"])]
    assert cli.main(["--home", str(box.home), "start", *keys]) == 0 and "older version" not in capsys.readouterr().out
    monkeypatch.setattr(client, "fingerprint", lambda: "another version")
    assert cli.main(["--home", str(box.home), "start", *keys]) == 0      # while it runs it is only said
    assert "from an older version" in capsys.readouterr().out and box.core_pid() == old
    box.stop()
    assert cli.main(["--home", str(box.home), "start", *keys]) == 0
    assert "The new one runs now" in capsys.readouterr().out and box.core_pid() != old
    assert client.once(box.home, "status")["mode"] == "run"


def test_rules_that_are_not_in_force_are_named(box, tmp_path, monkeypatch, capsys):
    from aibrain import cli, setup
    for p in cli.SHIPPED.glob("*.json"):
        (tmp_path / p.name).write_bytes(p.read_bytes())
    assert setup.not_in_force(box.home, tmp_path) == []
    (tmp_path / "core.json").write_text((tmp_path / "core.json").read_text("utf-8") + "\n", "utf-8")
    assert setup.not_in_force(box.home, tmp_path) == ["core.json"]
    monkeypatch.setattr(cli, "SHIPPED", tmp_path)
    assert cli.main(["--home", str(box.home), "status"]) == 0
    assert "not the ones in force (core.json)" in capsys.readouterr().out


def test_bends_and_spots_need_numbers():
    s = CourseShield(SMALL, ((0.0, 0.1),))
    assert s.allow(0.3, math.nan, 0.1, []) == (-0.6, 0.0, "planner sent nonsense") and s.allow(0.3, 0.0, 0.1, None)[2] == "sensor missing"
