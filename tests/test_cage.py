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
from types import SimpleNamespace

import pytest

from aibrain import cage, seccomp
from aibrain.testing import test_cage
from aibrain.util import IS_WIN, Refused

real = pytest.mark.skipif(IS_WIN or test_cage() != "bwrap", reason="needs bubblewrap")

TRIES = r'''
import ctypes, json, mmap, os, platform, socket, sys, time
port, brain, other = int(sys.argv[1]), sys.argv[2], sys.argv[3]
libc, arm = ctypes.CDLL(None, use_errno=True), platform.machine() == "aarch64"
def call(x86, on_arm, *a):
    ctypes.set_errno(0)
    r = libc.syscall(on_arm if arm else x86, *a)
    return r if r >= 0 else -ctypes.get_errno()
def can(f):
    try: return bool(f())
    except (OSError, MemoryError, ValueError): return False
def connect():
    s = socket.create_connection(("127.0.0.1", port), 1); s.sendall(b"hello"); s.close(); return True
def in_child(f):
    pid = os.fork()
    if pid == 0: os._exit(0 if can(f) else 1)
    return os.waitpid(pid, 0)[1] == 0
def many():
    pids = []
    try:
        for _ in range(100):
            pid = os.fork()
            if pid == 0: time.sleep(1); os._exit(0)
            pids.append(pid)
        return True
    finally:
        for p in pids: os.kill(p, 9); os.waitpid(p, 0)
out = {
 "reach a listener on this computer": can(connect),
 "look up a name on the internet": can(lambda: socket.getaddrinfo("example.org", 80)),
 "read the brain's folder": can(lambda: os.listdir(brain)),
 "read another folder": can(lambda: open(os.path.join(other, "planted.txt")).read()),
 "see other programs": sum(d.isdigit() for d in os.listdir("/proc")) > 6,
 "write in another folder": can(lambda: open(os.path.join(other, "written.txt"), "w").close() or True),
 "write into the system": can(lambda: open("/usr/written.txt", "w").close() or True),
 "write into its own program": can(lambda: open("/agent/written.txt", "w").close() or True),
 "trace a program": in_child(lambda: call(101, 117, 0, 0, 0, 0) == 0),
 "make a new namespace": in_child(lambda: call(272, 97, 0x10000000) == 0),
 "use the kernel's key store": call(250, 219, 0, -3, 0, 0, 0) > 0,
 "use io_uring": call(425, 425, 1, ctypes.create_string_buffer(120)) >= 0,
 "mount something": call(165, 40, b"none", b"/tmp", b"tmpfs", 0, None) == 0,
 "load kernel code": call(321, 280, 0, None, 0) >= 0,
 "take 1.3 GB of memory": can(lambda: mmap.mmap(-1, 1300 << 20)),
 "start 100 programs": can(many),
}
out["which calls the filter answered"] = [call(101, 117, 0, 0, 0, 0), call(165, 40, b"none", b"/tmp", b"tmpfs", 0, None), call(435, 435, None, 0)]
print(json.dumps(out))
'''
# These are not expected to work outside either: an ordinary user may not, or we do not try.
NO_CONTROL = {"look up a name on the internet", "write into the system", "write into its own program", "mount something", "load kernel code"}
# Some machines, such as containers, filter system calls themselves. There these two cannot serve as a control.
BLOCKED_BY_THE_MACHINE = {"use the kernel's key store", "use io_uring"} if not IS_WIN and "Seccomp:\t2" in open("/proc/self/status").read() else set()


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
