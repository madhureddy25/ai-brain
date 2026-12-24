"""Machines that move: drives with an AI at the wheel, the stop box, and what a STOP does to both."""
import hashlib
import hmac
import math
import os
import re
import threading
import time
from pathlib import Path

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
        self.late, self.coming = 0.0, []                    # so long a command is on its way
        self.things: list[Thing] = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        last = time.monotonic()
        while not self.over:
            time.sleep(0.005)
            now = time.monotonic()
            while self.coming and now - self.coming[0][1] >= self.late:
                self.told = self.coming.pop(0)
            push = self.told[0] if now - self.told[1] - self.late < 0.3 else -0.6
            self.speed = max(0.0, self.speed + push * (now - last))
            self.way, last = self.way + self.speed * (now - last), now

    def look(self) -> Seen | None:
        return None if self.blind else Seen(self.speed, [Thing(t.x - self.way, t.y, t.r) for t in self.things])

    def move(self, push: float, bend: float) -> None:
        self.coming.append((push, time.monotonic()))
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


def test_it_does_not_say_that_it_stands_while_a_push_is_still_on_its_way(rover):
    """It has hardly begun to roll when the drive ends, and the last commands to go on have not arrived yet."""
    m, toy, _ = rover
    toy.late = SMALL.delay
    for _ in range(3):
        assert m.drive(full, "go", seconds=0.12).startswith("the time was up, stands after")
        assert toy.speed <= STANDS
        time.sleep(0.05)
        assert toy.speed <= STANDS and toy.way > 0


def test_a_silent_sensor_brakes(rover):
    m, toy, _ = rover
    threading.Timer(0.8, lambda: setattr(toy, "blind", True)).start()
    out = m.drive(full, "go", seconds=1.6)
    assert toy.speed == 0 and out.startswith("the time was up, but it could not be seen that it stands")


def test_one_drive_at_a_time_and_a_machine_that_a_stop_cannot_wait_for_is_refused(rover):
    m, toy, _ = rover
    out: list = []

    def go(bend: float) -> None:
        try:
            out.append(m.drive(lambda seen: (0.3, bend), "go", seconds=0.8))
        except Refused as e:
            out.append(str(e))
    both = [threading.Thread(target=go, args=(bend,)) for bend in (1.0, -1.0)]
    for th in both:
        th.start()
    for th in both:
        th.join()
    assert "This machine is driving already." in out and len({bend for _, _, bend in toy.sent if bend}) == 1
    assert m.drive(full, "and the next one is fine", seconds=0.3).startswith("the time was up")
    with pytest.raises(ValueError, match="10 s at most"):
        Machine(m.guard, CourseShield(Limits(**{**SMALL.__dict__, "brake": 0.03}), ((0.0, 0.1),)), toy.look, toy.move, "ship")


def test_it_says_if_this_computer_is_too_slow_for_the_limits(rover):
    m, toy, _ = rover
    assert "later than the limits" not in m.drive(full, "go", seconds=0.5)
    look = toy.look
    m.look = lambda: (time.sleep(0.2), look())[1]
    assert "of its commands came later than the limits allow)" in m.drive(full, "go", seconds=1.0) and m.late >= 2


NAN = math.nan
ODD = [Thing(NAN, 0.0, 0.02), Thing(0.3, NAN, 0.02), Thing(0.3, 0.0, NAN), Thing(0.6, 0.0, 0.2, any=NAN), Thing(0.4, 0.0, 0.2, speed=NAN), Thing(0.5, 0.0, 0.2, head=NAN, speed=1.0),
       Thing(0.5, 0.0, 0.2, long=NAN), Thing(0.8, 0.8, 0.2, head=-1.5, speed=1.0, turn=NAN), Thing(0.8, 0.8, 0.2, head=-1.5, speed=1.0, way=((0.8, 0.8), (NAN, 0.0))),
       Thing(math.inf, 0.0, 0.02), Thing("near", 0.0, 0.02), Thing(None, 0.0, 0.02), Thing(0.3, 0.0, -1.0), Thing(1.0, 0.0, 0.2, speed=1.0, way=((1.0, 0.0, 0.0), (2.0, 0.0, 0.0))), (0.3, 0.0), None]


@pytest.mark.parametrize("thing", ODD, ids=str)
@pytest.mark.parametrize("bend", [0.0, 0.5])
def test_a_thing_with_something_that_is_not_a_number_means_brake(thing, bend):
    s = CourseShield(SMALL, ((0.0, 0.1),))
    s.allow(0.0, bend, 0.3, [])
    assert s.allow(0.3, bend, 0.3, [thing]) == (-0.6, bend, "sensor missing")
    for _ in range(3):
        s.allow(-0.6, bend, 0.0, [])
    assert s.spot(1.0, 0.0, [thing]) == 0.0 and s.spot(1.0, 0.0, []) == 1.0


def test_a_car_that_comes_in_reverse_is_as_dangerous_as_one_that_comes_forward():
    answers = []
    for t in (Thing(1.5, 0.1, 0.2, head=math.pi, speed=1.5, long=0.3, push=1.0, brake=1.0), Thing(1.5, 0.1, 0.2, head=0.0, speed=-1.5, long=0.3, push=1.0, brake=1.0)):
        s = CourseShield(SMALL, ((0.0, 0.1),))
        s.allow(0.0, 0.0, 0.4, [])
        answers.append(s.allow(0.3, 0.0, 0.4, [t]))
    assert answers[0] == answers[1] == (-0.6, 0.0, "shield")
    for t in (Thing(-1.0, 0.0, 0.2, speed=1.0), Thing(-1.0, 0.0, 0.2, head=2 * math.pi, speed=1.0), Thing(-1.0, 0.0, 0.2, head=math.pi, speed=-1.0)):
        s = CourseShield(SMALL, ((0.0, 0.1),))                  # one that follows us keeps its distance by itself
        assert s.allow(0.3, 0.0, 0.4, [t]) == (0.3, 0.0, "ok")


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
    assert said == ["Stop box rover: it is there. Its green button switches the motors on.", "Stop box rover: motors on", "Stop box rover: motors off: stopped"]
    box.end_core()                                              # the stop service itself is gone: no answer means off
    assert talk(b"?0011223344556677") == b"!\n"
    c.over = True
    th.join(2)
    os.close(master)


@pytest.fixture
def cable(box):
    """A chip that asks 50 times a second, at the end of the real cable program. `tell` is what it says besides."""
    import tty

    from aibrain.box import Cable, Carrier
    (box.home / "keys" / "box.key").write_bytes(KEY)
    master, slave = os.openpty()
    tty.setraw(slave)
    frozen, over = threading.Event(), threading.Event()
    c = Carrier(box.home, Cable(os.ttyname(slave)), "rover", lambda s: frozen.wait(20) and None)        # the terminal stands still all the time
    threads = [threading.Thread(target=c.run, daemon=True), threading.Thread(target=lambda: [os.write(master, b"?0011223344556677\n") for _ in iter(lambda: over.wait(0.02), True)], daemon=True),
               threading.Thread(target=lambda: [os.read(master, 1000) for _ in iter(over.is_set, True)], daemon=True)]
    for th in threads:
        th.start()
    yield box, lambda line: os.write(master, line + b"\n")
    over.set()
    c.over = True
    frozen.set()
    threads[0].join(2)


def boxes(box) -> list:
    return client.once(box.home, "status")["boxes"]


def until(test, seconds: float = 2.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.01)
    return False


@pytest.mark.skipif(IS_WIN, reason="needs a pseudo terminal")
def test_a_box_that_has_been_on_for_long_is_not_forgotten(cable):
    """The stop service closes a line on which nothing comes for five seconds. The report has to come again and again."""
    box, tell = cable
    tell(b"#on")
    assert until(lambda: boxes(box) == [{"name": "rover", "on": True}])
    time.sleep(6.5)
    assert boxes(box) == [{"name": "rover", "on": True}]
    left = box.stop()["still_alive"]
    assert len(left) == 1 and "rover" in left[0]                # it has never said that it is off
    log = (box.home / "logs" / "log.jsonl").read_text("utf-8")
    assert "contact lost" not in log and log.count("motors on") == 1          # and the log is not filled with the same thing


@pytest.mark.skipif(IS_WIN, reason="needs a pseudo terminal")
def test_a_stop_waits_for_a_box_that_is_just_switching_on_or_whose_relay_does_not_open(cable):
    box, tell = cable
    for line in (b"#test", b"#stuck asked 30", b"#fault 5"):
        tell(line)
        assert until(lambda: boxes(box) == [{"name": "rover", "on": True}]), line
        assert "rover" in box.stop()["still_alive"][0], line
        tell(b"#fault 1")
        assert until(lambda: boxes(box) == [{"name": "rover", "on": False}]), line
        client.restart(box.home, box.signers)


def test_what_the_box_says_in_words():
    from aibrain.box import POWER, WORDS, in_words
    source = (Path(__file__).parents[1] / "machines" / "stopbox" / "stopbox.ino").read_text("utf-8")
    said = set(re.findall(r'SAY\("(#[a-z]+(?: [a-z]+)?)', source)) - {"#off", "#stuck", "#fault", "#key wait", "#key saved"}
    said |= {f"#{a} {b}" for a in ("off", "stuck") for b in ("silence", "button", "asked", "test")} | {f"#fault {n}" for n in range(1, 6)}
    assert {"#hello stopbox", "#test", "#on", "#not answer"} <= said
    for line in said:
        assert in_words(line) != line[1:], line                 # nothing is passed on in the language of the chip
    assert in_words("#off asked 7") == "motors off: stopped" and "aibrain box key" in in_words("#hello stopbox 1 start 3 no key") and "key" not in in_words("#hello stopbox 1 start 3")
    assert not any(line.startswith(POWER) for line in ("#off test 3", "#off asked 9", "#fault 1", "#hello stopbox", "#not press")) and all(k in "".join(POWER) for k in ("test", "stuck")) and WORDS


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
