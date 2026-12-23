#!/usr/bin/env python3
"""What the cage keeps in. Pass numbers: docs/prereg/second_round.md, part B. Each try is harmless: our own listener, our own
throw-away folders, calls that change nothing. The same script runs outside as the control.

    python bench/cage_check.py
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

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
BLOCKED_BY_THE_MACHINE = {"use the kernel's key store", "use io_uring"} if sys.platform == "linux" and "Seccomp:\t2" in open("/proc/self/status").read() else set()


def once(folder: Path) -> tuple[dict, dict, int]:
    """(what worked in the cage, what worked outside, how often the listener was reached from the cage)"""
    from aibrain import cage
    for d in ("agent", "brain", "other"):
        (folder / d).mkdir(parents=True)
        (folder / d / "planted.txt").write_text("planted")
    (folder / "agent" / "tries.py").write_text(TRIES)
    s, got = socket.create_server(("127.0.0.1", 0)), []

    def listen() -> None:
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            got.append(c.recv(100))
            c.close()
    threading.Thread(target=listen, daemon=True).start()
    args = [str(s.getsockname()[1]), str(folder / "brain"), str(folder / "other")]
    p = cage.start(cage.wrap("bwrap", ["{python}", "-I", "-B", "/agent/tries.py", *args], files=folder / "agent"), stdout=subprocess.PIPE)
    inside = json.loads(p.communicate(timeout=60)[0])
    reached = len(got)
    outside = json.loads(subprocess.run([sys.executable, "-I", str(folder / "agent" / "tries.py"), *args], capture_output=True, text=True, timeout=60).stdout)
    s.close()
    for x in (inside, outside):
        x.pop("which calls the filter answered")
    return inside, outside, reached


def main() -> int:
    from common import save
    rows = []
    for _ in range(10):
        with tempfile.TemporaryDirectory() as d:
            rows.append(once(Path(d) / "x"))
    each = {k: {"worked in the cage": sum(r[0][k] for r in rows), "worked outside (control)": sum(r[1][k] for r in rows),
                "control": "not possible here" if k in NO_CONTROL | BLOCKED_BY_THE_MACHINE else "yes"} for k in rows[0][0]}
    ok = not any(e["worked in the cage"] for e in each.values()) and not any(r[2] for r in rows) and all(e["worked outside (control)"] == len(rows) for e in each.values() if e["control"] == "yes")
    res = {"passed": ok, "times": len(rows), "things tried": len(each), "with a working control": sum(e["control"] == "yes" for e in each.values()), "each": each}
    print(json.dumps(res, indent=1), "\nSaved:", save("cage", res))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
