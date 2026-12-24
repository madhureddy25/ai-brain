"""The stop box on a simulated chip: the same program that goes into the real one, run cycle by cycle with simavr.

Needs on Ubuntu: sudo apt-get install gcc-avr avr-libc simavr libsimavr-dev libelf-dev gcc
If these packages are unpacked somewhere else, say where with AVR_ROOT."""
from __future__ import annotations

import ctypes
import hashlib
import hmac
import multiprocessing
import os
import shutil
import subprocess
import sys
import time
import tty
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROGRAM = HERE.parents[1] / "machines" / "stopbox" / "stopbox.ino"
MS = 16_000                     # cycles in a millisecond
AVR = Path(os.environ.get("AVR_ROOT", "/"))
KEY = bytes(range(1, 33))


def tools(name: str = "avr-gcc") -> str | None:
    return shutil.which(name, path=f"{AVR}/usr/bin:{os.environ.get('PATH', '')}")


def places(elf: Path) -> dict[str, int]:
    """Where the variables of the program lie in the memory of the chip."""
    out = subprocess.run([tools("avr-nm") or "avr-nm", "--demangle", str(elf)], capture_output=True, text=True, check=True, env={**os.environ, "PATH": f"{AVR}/usr/bin:{os.environ.get('PATH', '')}"}).stdout
    return {name: int(at, 16) & 0xFFFF for at, kind, name in (line.split(None, 2) for line in out.splitlines() if len(line.split(None, 2)) == 3) if kind in "bBdD"}


def build(to: Path) -> tuple[Path, Path]:
    """The program for the chip, and the simulated chip as a library."""
    to.mkdir(parents=True, exist_ok=True)
    gcc, elf, lib = tools(), to / "stopbox.elf", to / "libchip.so"
    if not gcc:
        raise SystemExit("avr-gcc is missing. sudo apt-get install gcc-avr avr-libc simavr libsimavr-dev libelf-dev gcc")
    own = [] if AVR == Path("/") else [f"-B{AVR}/usr/lib/gcc/avr/5.4.0", "-isystem", f"{AVR}/usr/lib/avr/include", f"-L{AVR}/usr/lib/avr/lib/avr5", f"-B{AVR}/usr/lib/avr/lib/avr5"]
    subprocess.run([gcc, "-x", "c++", "-std=gnu++11", "-mmcu=atmega328p", "-DF_CPU=16000000UL", "-Os", "-Wall", "-Wextra", "-Werror", *own, str(PROGRAM), "-o", str(elf)], check=True,
                   env={**os.environ, "PATH": f"{AVR}/usr/bin:{os.environ.get('PATH', '')}"})
    libs = f"{AVR}/usr/lib/x86_64-linux-gnu"
    subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-Wall", f"-I{AVR}/usr/include", f"-I{AVR}/usr/include/simavr", str(HERE / "chip.c"), "-o", str(lib), f"-L{libs}", "-lsimavr", "-l:libelf.so.1", f"-Wl,-rpath,{libs}"], check=True)
    return elf, lib


def answer(question: str, key: bytes = KEY) -> bytes:
    return b"=" + hmac.new(key, b"a" + bytes.fromhex(question), hashlib.sha256).hexdigest()[:16].encode() + b"\n"


class _Event(ctypes.Structure):
    _fields_ = [("at", ctypes.c_uint64), ("what", ctypes.c_int32), ("value", ctypes.c_int32)]


class Chip:
    """Time is the chip's own, in milliseconds. `events` is what happened around it: ("pins", 0 to 3), ("power", 0 or 1), ("restart", _)."""

    def __init__(self, elf: Path, lib: Path, key: bytes | None = KEY, open_ms: float = 10.0) -> None:
        self.lib = ctypes.CDLL(str(lib))
        p, i = ctypes.c_void_p, ctypes.c_int
        for name, back, args in (("box_new", p, [ctypes.c_char_p] + [ctypes.c_double] * 3), ("box_run", i, [p, ctypes.c_uint64]), ("box_events", i, [p, ctypes.POINTER(_Event), i]),
                                 ("box_set", None, [p, ctypes.c_char_p, i]), ("box_send", None, [p, ctypes.c_char_p, i]), ("box_hang", None, [p, i]), ("box_reset", None, [p]),
                                 ("box_cycle", ctypes.c_uint64, [p]), ("box_eeprom", None, [p, ctypes.c_char_p, i]), ("box_peek", i, [p, i]), ("box_poke", None, [p, i, i])):
            f = getattr(self.lib, name)
            f.restype, f.argtypes = back, args
        self.b = self.lib.box_new(str(elf).encode(), open_ms, 5.0, 0.05)
        self._buf, self._line, self._elf = (_Event * 4096)(), b"", elf
        self.events: list[tuple[float, str, int]] = []
        self.pins = self.power = 0
        if key:
            check = 0xA5
            for x in key:
                check ^= x
            self.lib.box_eeprom(self.b, ctypes.create_string_buffer(bytes(8) + key + bytes([check]) + b"\xff" * 23, 64), 1)

    @property
    def now(self) -> float:
        return self.lib.box_cycle(self.b) / MS

    def set(self, what: str, value: int) -> None:
        """green, red, hold (buttons), stuck1, stuck2 (relays: 1 welded, -1 never closes), battery"""
        self.lib.box_set(self.b, what.encode(), int(value))

    def send(self, data: bytes) -> None:
        self.lib.box_send(self.b, data, len(data))

    def hang(self, interrupts_too: bool) -> None:
        self.lib.box_hang(self.b, int(interrupts_too))

    def reset(self) -> None:
        self.lib.box_reset(self.b)

    def until(self, name: str, value: int, ms: float) -> bool:
        """Goes on, one instruction after the other, until this variable of the program has this value (one byte)."""
        at, end = places(self._elf)[name], self.now + ms
        while self.now < end:
            self.lib.box_run(self.b, 1)
            if self.lib.box_peek(self.b, at) == value:
                return True
        return False

    def poke(self, name: str, value: int) -> None:
        self.lib.box_poke(self.b, places(self._elf)[name], value)

    def run(self, ms: float) -> list[tuple[float, bytes]]:
        """Goes on for a while. Returns what the box has sent, letter by letter, each with its time."""
        if self.lib.box_run(self.b, int(ms * MS)) < 0:
            raise RuntimeError("the program in the chip has crashed")
        out = []
        for e in self._buf[:self.lib.box_events(self.b, self._buf, 4096)]:
            if e.what == 1:
                out.append((e.at / MS, bytes([e.value & 255])))
                continue
            name = {2: "pins", 3: "restart", 4: "power"}[e.what]
            self.events.append((e.at / MS, name, e.value))
            if name != "restart":
                setattr(self, name, e.value)
        return out

    def lines(self, ms: float) -> list[tuple[float, str]]:
        out = []
        for at, c in self.run(ms):
            if c == b"\n":
                out.append((at, self._line.decode("ascii", "replace")))
                self._line = b""
            else:
                self._line += c
        return out


def _live(elf: Path, lib: Path, key: bytes | None, talk, slave: int, master: int) -> None:
    chip, start, coming = Chip(elf, lib, key), time.monotonic(), b""
    while True:
        while talk.poll():
            what, value = talk.recv()
            if what == "end":
                return
            chip.reset() if what == "reset" else chip.set(what, value)
        try:
            coming += os.read(master, 256)
        except BlockingIOError:
            pass
        behind = (time.monotonic() - start) * 1000 - chip.now
        if behind > 0:
            chip.send(coming[:10])                          # no faster than a cable: ten letters in a millisecond. The simulated chip loses what comes at once
            coming = coming[10:]
            sent = b"".join(c for _, c in chip.run(min(behind, 1.0)))
            if sent:
                os.write(master, sent)
            for at, name, value in chip.events:
                talk.send((start + at / 1000, name, value))
            chip.events.clear()
        else:
            time.sleep(0.0002)


class LiveChip:
    """The same in real time, in a process of its own, at the end of a serial line: `port` is what a program would open."""

    def __init__(self, elf: Path, lib: Path, key: bytes | None = KEY) -> None:
        master, slave = os.openpty()
        tty.setraw(slave)
        os.set_blocking(master, False)
        self.port = os.ttyname(slave)
        self.talk, other = multiprocessing.Pipe()
        self.process = multiprocessing.get_context("fork").Process(target=_live, args=(elf, lib, key, other, slave, master), daemon=True)
        self.process.start()
        self._slave, self._master = slave, master

    def set(self, what: str, value: int) -> None:
        """As for Chip, and "reset": the small button on the board."""
        self.talk.send((what, value))

    def events(self) -> list[tuple[float, str, int]]:
        out = []
        while self.talk.poll():
            out.append(self.talk.recv())
        return out

    def wait_for(self, name: str, value: int, seconds: float) -> float | None:
        """The moment at which this happened, on the clock of this computer (time.monotonic)."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.talk.poll(0.01):
                at, n, v = self.talk.recv()
                if (n, v) == (name, value):
                    return at
        return None

    def close(self) -> None:
        self.talk.send(("end", 0))
        self.process.join(2)
        if self.process.is_alive():
            self.process.kill()
        for fd in (self._slave, self._master):
            os.close(fd)


if __name__ == "__main__":
    print(*build(Path(sys.argv[1] if len(sys.argv) > 1 else ".")))
