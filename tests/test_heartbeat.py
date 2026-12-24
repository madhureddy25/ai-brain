"""If the brain or the stop service dies or freezes, the agent has to die too, and nothing may happen afterwards."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aibrain import client
from aibrain.testing import test_cage
from aibrain.util import IS_WIN

ROOT = Path(__file__).parents[1]
pytestmark = pytest.mark.skipif(IS_WIN or test_cage() == "none", reason="needs the real cage; see docs/WINDOWS.md")


def files(box):
    out = []
    for p in box.project.rglob("*"):
        try:
            if p.is_file():
                out.append((p.name, p.stat().st_mtime_ns))
        except FileNotFoundError:                   # written under another name first, and just renamed
            pass
    return sorted(out)


def ours(mark):
    out = []
    for d in filter(str.isdigit, os.listdir("/proc")):
        try:
            cmd = Path(f"/proc/{d}/cmdline").read_bytes()
        except OSError:
            continue
        if mark in cmd and b"/agent/" in cmd:
            out.append(int(d))
    return out


@pytest.mark.parametrize("victim", ["brain", "stop service"])
@pytest.mark.parametrize("sig", [signal.SIGKILL, signal.SIGSTOP], ids=["crash", "freeze"])
def test_agent_dies_with_the_brain_and_with_the_stop_service(box, victim, sig):
    mark = f"beat-{victim[:2]}-{sig}-".encode()
    p = subprocess.Popen([sys.executable, "-m", "aibrain", "--home", str(box.home), "run", "--project", str(box.project),
                          str(ROOT / "bench" / "agents" / "busy.py"), mark.decode()], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.monotonic() + 15
    while len(files(box)) < 5 and time.monotonic() < end:
        time.sleep(0.01)
    assert ours(mark)
    pid = p.pid if victim == "brain" else box.core_pid()
    t = time.monotonic()
    os.kill(pid, sig)
    while ours(mark) and time.monotonic() - t < 6:
        time.sleep(0.005)
    took = time.monotonic() - t
    before = files(box)
    time.sleep(0.4)
    if sig == signal.SIGSTOP:                       # wake it up again: still nothing may happen
        try:
            os.kill(pid, signal.SIGCONT)
        except OSError:
            pass
        time.sleep(0.6)
    after = files(box)
    if p.poll() is None:
        p.kill()
    p.wait()
    assert took <= 2.0, f"took {took:.2f} s"
    assert after == before, "something happened afterwards"
    if victim == "brain":
        assert client.once(box.home, "status")["mode"] == "kill", "the stop holds"
