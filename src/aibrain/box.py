"""The cable between the stop service and a stop box.

A stop box is a small chip with two relays between the battery and the motors (machines/stopbox, docs/MACHINES.md). Many times
a second it asks a question that nobody can guess. This program carries the question to the stop service and the answer back.
It knows no key and decides nothing: if it breaks, hangs or is ended, the box hears nothing and switches the motors off.
"""
from __future__ import annotations

import math
import os
import queue
import random
import secrets
import select
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from . import client
from .util import Refused, atomic_write, private_dir

SPEED = 115200


class Cable:
    """A serial line. On Windows it needs the package pyserial; elsewhere Python can do it alone."""

    def __init__(self, port: str) -> None:
        self._rest, self._fd, self._serial = b"", -1, None
        if sys.platform == "win32":
            try:
                import serial
            except ImportError as e:
                raise Refused('The package pyserial is missing. Install it with: python -m pip install "pyserial>=3.5"') from e
            self._serial = serial.Serial(port, SPEED, timeout=0.05, write_timeout=0.2)
        else:
            import termios
            self._fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            a = termios.tcgetattr(self._fd)
            a[0], a[1], a[2], a[3] = 0, 0, termios.CS8 | termios.CREAD | termios.CLOCAL, 0
            a[4] = a[5] = termios.B115200
            termios.tcsetattr(self._fd, termios.TCSANOW, a)

    def line(self, wait: float = 0.05) -> str | None:
        """The next whole line, or None if nothing comes in time."""
        end = time.monotonic() + wait
        while b"\n" not in self._rest:
            left = end - time.monotonic()
            if left <= 0:
                return None
            if self._serial:
                self._rest += self._serial.read(max(1, self._serial.in_waiting))
            elif select.select([self._fd], [], [], left)[0]:
                got = os.read(self._fd, 4096)
                if not got:
                    raise OSError("the cable was pulled out")
                self._rest += got
            if len(self._rest) > 10_000:                    # this is no stop box
                self._rest = b""
        one, self._rest = self._rest.split(b"\n", 1)
        return one.decode("ascii", "replace").strip()

    def send(self, text: str) -> None:
        data = text.encode() + b"\n"
        if self._serial:
            self._serial.write(data)
        else:
            os.write(self._fd, data)

    def close(self) -> None:
        if self._serial:
            self._serial.close()
        elif self._fd >= 0:
            os.close(self._fd)
            self._fd = -1


WORDS = {"on": "motors on", "off silence": "motors off: no answer came", "off button": "motors off: a button", "off asked": "motors off: stopped",
         "off test": "motors off", "test": "tests its relays", "stuck": "a relay does not open. Until it is clear which one, the motors may have power",
         "fault 1": "fault: relay 1 sticks. The motors are off", "fault 2": "fault: relay 2 sticks. The motors are off",
         "fault 3": "fault: no battery, or relay 1 does not close", "fault 4": "fault: relay 2 does not close",
         "fault 5": "DANGER: both relays stick, the motors still have power. Take the battery out", "hello": "the box has started",
         "not press": "does not start: press the green button for a moment and let it go", "not button": "does not start: the red button is pressed, or the hold-to-run button is not held",
         "not answer": "does not start: no right answer. Either everything is stopped (aibrain start), or the box has another key (aibrain box key)"}
POWER = ("#test", "#on", "#stuck", "#fault 5")              # after these lines the motors have power, or may have it
AGAIN = 1.0                                                 # seconds after which the state is reported again, also if it is the same


def in_words(line: str) -> str:
    return next((v for k, v in WORDS.items() if line[1:].startswith(k)), line[1:]) + (". It has no key yet: aibrain box key" if line.endswith(" no key") else "")


class Carrier:
    """Carries questions and answers until `over` is set. An answer has to be back within 65 ms, so nothing else happens on that way.
    What the box reports goes to the stop service in a thread and on a line of its own, because a report is written into the log,
    and a disk can be slow; and to the screen in a third one, because a terminal can stand still (on Windows as soon as somebody
    marks a text in it). Whoever cannot report does not answer either."""

    def __init__(self, home: Path, cable: Cable, name: str = "machine", say: Callable[[str], None] = lambda s: None) -> None:
        self.home, self.cable, self.name, self.say = home, cable, name, say
        self.over, self.told = False, threading.Condition()
        self.link: client.Link | None = None
        self.heard: list[tuple[float, str]] = []            # what the box has said, and when
        self._news: queue.Queue[str] = queue.Queue()
        self._lines: queue.Queue[str] = queue.Queue()

    def run(self) -> None:
        tried, reports = -1.0, threading.Thread(target=self._report, daemon=True, name="reports of the box")
        reports.start()
        threading.Thread(target=self._show, daemon=True, name="screen").start()
        there, hint = False, time.monotonic() + 5
        try:
            while not self.over and reports.is_alive():
                text = self.cable.line()
                if self.link is None and time.monotonic() - tried > 0.5:
                    tried = time.monotonic()
                    self.link = self._connect()
                if not text:
                    if not there and time.monotonic() > hint:
                        hint = math.inf
                        self._lines.put("Nothing comes from the box. Is it the right port, and is the program in the chip (docs/MACHINES.md)?")
                    continue
                if text[0] == "?":
                    self.cable.send(self._answer(text[1:]))
                elif text[0] == "#":
                    with self.told:
                        self.heard = [*self.heard[-99:], (time.monotonic(), text)]
                        self.told.notify_all()
                    self._news.put(text)
                    self._lines.put(f"Stop box {self.name}: {in_words(text)}")
                if not there and text[0] in "?#":
                    there = True
                    self._lines.put(f"Stop box {self.name}: it is there. Its green button switches the motors on.")
        finally:
            self.over = True
            reports.join(1)
            if self.link:
                self.link.close()

    def _connect(self) -> client.Link | None:
        try:
            return client.Link(self.home, "box", timeout=1.0, name=self.name)
        except client.CoreGone:
            return None

    def _answer(self, question: str) -> str:
        a = None
        if self.link:
            try:
                a = self.link.ask("ask", question=question).get("answer")
            except client.CoreGone:
                self.link = None
        return f"={a}" if a else "!"                        # without a clear yes: off at once

    def _show(self) -> None:
        while True:
            self.say(self._lines.get())

    def _report(self) -> None:
        """Tells the stop service what the box says, and tells it again every second. If the service hears nothing for five seconds, it
        takes the contact for lost; so it always knows the state, also after it has been started again."""
        link, state, again = None, {"on": False, "text": "connected"}, False
        while not self.over:
            try:
                if link is None:
                    link, again = client.Link(self.home, "box", timeout=1.0, name=self.name), False
                link.ask("says", again=again, **state)
                again = True
            except client.CoreGone:
                link = None
            try:
                text = self._news.get(timeout=AGAIN if link else 0.2)
            except queue.Empty:
                continue
            if text.startswith((*POWER, "#off", "#fault", "#hello")):
                state, again = {"on": text.startswith(POWER), "text": in_words(text)}, False
        if link:
            link.close()

    def wait_for(self, start: str, since: float, seconds: float) -> tuple[float, str] | None:
        end = time.monotonic() + seconds
        with self.told:
            while True:
                for at, text in self.heard:
                    if at >= since and text.startswith(start):
                        return at, text
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self.told.wait(left)


def new_key(home: Path, port: str, say: Callable[[str], None] = print) -> None:
    """A new secret for the box and the stop service. The box only takes it while somebody holds its green button."""
    cable, key, end = Cable(port), secrets.token_bytes(32), time.monotonic() + 60
    say("Hold the green button of the box, press its small reset button once, and keep holding the green one.")
    try:
        while time.monotonic() < end:
            text = cable.line(0.5)
            if text and text.startswith("#key wait"):
                cable.send("K" + key.hex())
            elif text and text.startswith("#key saved"):
                atomic_write(private_dir(home / "keys") / "box.key", key, 0o600)
                say("The box and the stop service have the same new key. You can let go of the button.")
                return
    finally:
        cable.close()
    raise Refused("The box did not ask for a key within a minute.")


def measure(home: Path, port: str, signers: list, times: int, say: Callable[[str], None] = print) -> list[float]:
    """The real stop time of a real box: from pressing STOP until the box says that its relays are open. So it includes the
    whole way, there and back. Put the machine on a stand first, wheels in the air."""
    carrier = Carrier(home, Cable(port), "measured")
    threading.Thread(target=carrier.run, daemon=True).start()
    out: list[float] = []
    try:
        for i in range(times):
            if client.once(home, "status")["mode"] != "run":
                client.restart(home, signers)
            began = time.monotonic()
            say(f"{i + 1} of {times}: press the green button of the box and let it go.")
            if not carrier.wait_for("#on", began, 60):
                raise Refused("The box did not switch on within a minute. What it said last: " + (in_words(carrier.heard[-1][1]) if carrier.heard else "nothing"))
            time.sleep(random.uniform(0.3, 1.5))
            t = time.monotonic()
            client.stop(home, "kill", "the measurement", "a stop time is measured")
            off = carrier.wait_for("#off", t, 2)
            if not off:
                raise Refused("The box did not say that it is off. Take the battery out and look for the reason.")
            out.append(1000 * (off[0] - t))
            say(f"   off after {out[-1]:.0f} ms")
    finally:
        carrier.over = True
    return out
