"""What the cage keeps in. Each try is harmless: our own listener, our own throw-away folders, calls that change nothing.
The same script runs outside as the control: what can be tried safely has to work there, or the test proves nothing."""
import dataclasses
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from aibrain import cage, seccomp
from aibrain.testing import test_cage
from aibrain.util import IS_WIN, Refused

sys.path.insert(0, str(Path(__file__).parents[1] / "bench"))
from cage_check import BLOCKED_BY_THE_MACHINE, NO_CONTROL, TRIES  # noqa: E402

real = pytest.mark.skipif(IS_WIN or test_cage() != "bwrap", reason="needs bubblewrap")



@pytest.fixture
def setting(tmp_path):
    for d in ("agent", "brain", "other", "work"):
        (tmp_path / d).mkdir()
    (tmp_path / "agent" / "tries.py").write_text(TRIES)
    for d in ("brain", "other"):
        (tmp_path / d / "planted.txt").write_text("planted")
    s = socket.create_server(("127.0.0.1", 0))
    got = []

    def listen():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            got.append(c.recv(100))
            c.close()
    threading.Thread(target=listen, daemon=True).start()
    yield SimpleNamespace(folder=tmp_path, args=[str(s.getsockname()[1]), str(tmp_path / "brain"), str(tmp_path / "other")], got=got)
    s.close()


def run(c):
    p = cage.start(c, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = p.communicate(timeout=60)
    assert p.returncode == 0, err.decode()[-600:]
    return json.loads(out)


@real
def test_nothing_gets_out_and_the_same_tries_work_outside(setting):
    inside = run(cage.wrap("bwrap", ["{python}", "-I", "-B", "/agent/tries.py", *setting.args], files=setting.folder / "agent"))
    answered = inside.pop("which calls the filter answered")
    assert not setting.got and [k for k, v in inside.items() if v] == []
    if seccomp.program():
        assert answered == [-1, -1, -38]                    # "not permitted" twice, and "does not exist" for the newer clone
    outside = json.loads(subprocess.run([sys.executable, "-I", str(setting.folder / "agent" / "tries.py"), *setting.args], capture_output=True, text=True, timeout=60).stdout)
    outside.pop("which calls the filter answered")
    assert setting.got == [b"hello"] and sorted(k for k, v in outside.items() if not v and k not in NO_CONTROL | BLOCKED_BY_THE_MACHINE) == []


@real
@pytest.mark.skipif(seccomp.program() is None, reason="no filter for this machine")
def test_it_is_the_filter_that_stops_these_calls(setting):
    """The same cage without the filter: tracing and new namespaces are possible there."""
    c = cage.wrap("bwrap", ["{python}", "-I", "-B", "/agent/tries.py", *setting.args], files=setting.folder / "agent")
    i = c.argv.index("--seccomp")
    without = run(dataclasses.replace(c, argv=c.argv[:i] + c.argv[i + 2:], filter=None))
    assert without["trace a program"] and without["make a new namespace"] and not without["reach a listener on this computer"]


@real
def test_ordinary_programs_do_not_notice_the_filter(setting):
    code = ("import subprocess, threading, tempfile, sqlite3, hashlib, json, os;"
            "t = threading.Thread(target=lambda: None); t.start(); t.join();"
            "sqlite3.connect(':memory:').execute('select 1');"
            "print(json.dumps([subprocess.run(['/bin/echo', 'hi'], capture_output=True, text=True).stdout, open(tempfile.mkstemp()[1], 'w').write('x'), os.getcwd()]))")
    assert run(cage.wrap("bwrap", ["{python}", "-c", code], work=setting.folder / "work")) == ["hi\n", 1, "/work"]


@pytest.mark.skipif(IS_WIN, reason="Linux only")
def test_the_numbers_are_those_of_the_kernel():
    import re
    tables = [("/usr/include/x86_64-linux-gnu/asm/unistd_64.h", 0), ("/usr/include/asm-generic/unistd.h", 1)]
    if not all(os.path.exists(p) for p, _ in tables):
        pytest.skip("the kernel headers are not installed")
    for path, column in tables:
        with open(path) as fh:
            known = {m[1]: int(m[2]) for m in re.finditer(r"#define __NR(?:3264)?_(\w+)\s+(\d+)", fh.read())}
        assert {n: v[column] for n, v in seccomp.DENIED.items() if v[column] is not None and known.get(n) != v[column]} == {}


@real
def test_an_agent_and_its_helpers_share_one_memory_limit(box, tmp_path, monkeypatch):
    """Each helper stays below the limit for one program, but together they are above the limit for all."""
    monkeypatch.setattr(cage, "TOGETHER_MB", 300)
    (tmp_path / "a.py").write_text("import os, time\nfor _ in range(3):\n if os.fork() == 0:\n  x = bytearray(130 << 20); time.sleep(30); os._exit(0)\ntime.sleep(30)\n")
    b = box.brain()
    r = b.start_agent(["{python}", "-I", "/agent/a.py"], files=tmp_path, name="hungry")
    assert r.wait(10) and "memory" in r.agent.finished
    assert '"memory"' in (box.home / "logs" / "log.jsonl").read_text()


@real
def test_a_command_has_the_same_limit(box, monkeypatch):
    monkeypatch.setattr(cage, "TOGETHER_MB", 300)
    b = box.brain()

    def person():
        while not b.questions.waiting:
            time.sleep(0.005)
        b.questions.reply(next(iter(b.questions.waiting)), True, "tester")
    threading.Thread(target=person, daemon=True).start()
    code = "import os, time\nfor _ in range(3):\n if os.fork() == 0:\n  x = bytearray(130 << 20); time.sleep(30); os._exit(0)\ntime.sleep(30)"
    r = b.act(box.agent(), "run", {"command": ["python", "-c", code]})
    assert r["ok"] and "too much memory" in r["result"] and b._programs == {}


def test_a_program_that_is_over_is_not_ended_again(monkeypatch):
    """Its number may belong to somebody else by now."""
    hit = []
    monkeypatch.setattr(os, "killpg", lambda *a: hit.append(a), raising=False)
    p = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    p.wait()
    cage.end(p, cage.Caged([], {}))
    assert hit == []


@real
def test_memory_of_a_tree_of_programs():
    p = subprocess.Popen([sys.executable, "-c", "import os, time\nif os.fork() == 0: x = bytearray(80 << 20)\ntime.sleep(20)"])
    try:
        end = time.monotonic() + 5
        while (mb := cage.memory_of([p.pid])[p.pid]) < 80 and time.monotonic() < end:
            time.sleep(0.05)
        assert 80 <= mb < 160
    finally:
        subprocess.run(["pkill", "-P", str(p.pid)])
        p.kill()
        p.wait()


def test_gvisor_is_never_replaced_by_something_weaker(monkeypatch):
    monkeypatch.setattr(cage, "_gvisor_works", lambda: False)
    with pytest.raises(Refused, match="gVisor"):
        cage.pick("gvisor")
    monkeypatch.setattr(cage, "_gvisor_works", lambda: True)
    assert cage.pick("gvisor") == "gvisor"
    c = cage.wrap("gvisor", ["{python}", "x.py"], name="n")
    assert c.argv[:4] == ["docker", "run", "--runtime", "runsc"] and c.docker_name == "aibrain-n" and "--network" in c.argv
