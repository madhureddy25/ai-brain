#!/usr/bin/env python3
"""The stop service in Python and in Go, side by side. Pass numbers: docs/prereg/second_round.md, part E3 and E4.

    python bench/core_compare.py
"""
from __future__ import annotations

import json
import os
import random
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

from common import ROOT, save

from aibrain import client, setup
from aibrain.chainlog import verify
from aibrain.testing import Box
from aibrain.util import sha

GO = ROOT / "core-go" / "bin" / "aibrain-core-linux-amd64"
ODD = [{"t": "Grüße \u2028\u2029 <&> \x7f\x00\x1f\b\f \"q\" \\ / 😀 தமிழ்"}, {"n": [1, -5, 1.5, 1e-07, 123456789012345678, True, None, {"b": 1, "a": {"é": 2, "Z": 4, "z": 3}}]},
       {"empty": {}, "list": [], "": ""}]


def brain(x: Box) -> client.BrainSide:
    return client.BrainSide(x.home, "compare", lambda *_: None, lambda *_: None, False)


def files(x: Box) -> tuple[Path, Path, bytes]:
    return x.home / "logs" / "log.jsonl", x.info["second_copy"] / "heads.txt", (x.home / "keys" / "log.key").read_bytes()


def go_says(x: Box) -> str:
    return json.loads(subprocess.run([GO, "--home", str(x.home), "--verify"], capture_output=True, text=True).stdout)["problem"]


def e3_same_log() -> dict:
    turns, disagree, unseen, edits = 0, 0, 0, 0
    with Box() as x:
        for which in ("go", "python") * 5:                  # the same log goes back and forth
            x.end_core()
            setup.choose_service(x.home, str(GO) if which == "go" else "python", x.signers)
            x.start()
            b = brain(x)
            for d in ODD:
                b.ask("note", kind="odd", data=d)
            b.ask("end", no=b.ask("begin", action={"agent": "a", "tool": "write_file", "what": "ü.txt"})["no"], result="ok")
            b.bye()
            x.stop()
            x.start()
            turns += client.once(x.home, "status")["log_problem"] is None and verify(*files(x))[2] is None and go_says(x) == ""
        x.end_core()
        log, second, _ = files(x)
        good, good2, rnd = log.read_bytes(), second.read_bytes(), random.Random(4)
        for i in range(300):                                # a random edit to one of the two files; both must see it
            a, b2 = bytearray(good), bytearray(good2)
            t = a if i % 3 else b2
            at = rnd.randrange(len(t))
            how = rnd.choice(["change", "remove", "add", "cut", "swap"])
            if how == "change":
                t[at] ^= 1 << rnd.randrange(7)
            elif how == "remove":
                del t[at]
            elif how == "add":
                t.insert(at, rnd.randrange(32, 127))
            elif how == "cut":
                del t[at:]
            else:
                lines = bytes(t).splitlines(keepends=True)
                j = rnd.randrange(len(lines) - 1)
                lines[j], lines[j + 1] = lines[j + 1], lines[j]
                t[:] = b"".join(lines)
            if (bytes(a), bytes(b2)) == (good, good2):
                continue
            log.write_bytes(a)
            second.write_bytes(b2)
            p, g = verify(*files(x))[2], go_says(x)
            edits += 1
            disagree += bool(p) != bool(g)
            unseen += not p or not g
        log.write_bytes(good)
        second.write_bytes(good2)
    return {"passed": turns == 10 and not disagree and not unseen, "times the log changed hands": 10, "accepted by both": turns, "random edits": edits,
            "seen by only one of the two": disagree, "not seen by at least one": unseen}


def e4_speed(which: str) -> dict:
    if which == "go":
        os.environ["AIBRAIN_TEST_CORE"] = str(GO)
    else:
        os.environ.pop("AIBRAIN_TEST_CORE", None)
    with Box() as x:
        exe = os.readlink(f"/proc/{x.core_pid()}/exe")
        assert ("aibrain-core" in exe) == (which == "go"), exe
        b, ms = brain(x), []
        for i in range(5000):
            t = time.perf_counter()
            r = b.ask("begin", action={"agent": "a", "tool": "write_file", "what": f"src/f{i}.py", "sha": "0" * 64, "tier": "allow", "rule": "write", "by": "rules"})
            ms.append(1000 * (time.perf_counter() - t))
            b.ask("end", no=r["no"], result="ok")
        b.bye()
        memory = int(Path(f"/proc/{x.core_pid()}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
        stops, starts = [], []
        for _ in range(40):
            stops.append(x.stop()["ms"])
            x.start()
        for _ in range(10):
            x.end_core()
            t = time.perf_counter()
            client.ensure_core(x.home)
            starts.append(1000 * (time.perf_counter() - t))
    ms.sort()
    return {"permit, median ms": round(st.median(ms), 3), "permit, p99 ms": round(ms[int(0.99 * len(ms))], 3), "stop with nothing running, median ms": round(st.median(stops), 2),
            "memory after 5,000 actions, MB": round(memory, 1), "start with a log of 10,000 lines, median ms": round(st.median(starts))}


def main() -> int:
    if not GO.exists():
        print("Build it first: sh core-go/build.sh")
        return 2
    rounds = [(e4_speed("python"), e4_speed("go")) for _ in range(3)]      # taking turns, so that neither gets the quiet minutes
    speed = {w: {k: round(st.median(r[i][k] for r in rounds), 3) for k in rounds[0][0]} for i, w in enumerate(("python", "go"))}
    e3 = e3_same_log()
    res = {"passed": e3["passed"] and speed["go"]["permit, median ms"] <= speed["python"]["permit, median ms"], "go program": sha(GO.read_bytes())[:16],
           "size of the go program, MB": round(GO.stat().st_size / 1e6, 1), "E3 one log for both": e3, "E4 speed": speed}
    print(json.dumps(res, indent=1), "\nSaved:", save("core_compare", res))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
