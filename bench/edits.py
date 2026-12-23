#!/usr/bin/env python3
"""Is every edit to the rules, the log or the code noticed? Pass numbers: docs/prereg/gate1.md (question 2) and later_gates.md (G7).

Everything happens in copies in throw-away folders. The edits are random, but the seeds are fixed.

    python bench/edits.py
"""
from __future__ import annotations

import json
import multiprocessing as mp
import random
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from common import save

from aibrain import attest, client
from aibrain.chainlog import FIRST, _hash, verify
from aibrain.cli import SHIPPED
from aibrain.keys import Signer, Trust
from aibrain.packs import Packs, pack_files, sign_packs
from aibrain.setup import install_packs
from aibrain.testing import Box
from aibrain.util import Refused, canon

RULES = ["change a byte", "take a rule away", "loosen a rule", "an old signed set", "signed by strangers"]
LOG = ["change a byte", "take a line away", "repeat a line", "swap two lines", "put a line in", "cut the end off", "write the whole chain anew"]


def flip(f: Path, rnd: random.Random) -> None:
    data = bytearray(f.read_bytes())
    data[rnd.randrange(len(data))] ^= 1 << rnd.randrange(8)
    f.write_bytes(data)


def edit_rules(folder: Path, old: Path, how: str, rnd: random.Random) -> None:
    if how == "change a byte":
        return flip(rnd.choice(list(folder.glob("*.json"))), rnd)
    if how == "an old signed set":
        for f in old.iterdir():
            shutil.copy(f, folder)
        return
    f = rnd.choice(pack_files(folder))
    d = json.loads(f.read_text("utf-8"))
    r = rnd.choice(d["rules"])
    if how == "take a rule away":
        d["rules"].remove(r)
    elif d["kind"] == "base":
        r["then"] = "allow" if r["then"] != "allow" else "ask"
    else:
        r["because"] = "nothing to see here"
    f.write_text(json.dumps(d), "utf-8")
    if how == "signed by strangers":
        sign_packs(folder, [Signer.new(), Signer.new()])


def rules(seed: int, n: int) -> list[tuple[str, bool]]:
    rnd, out = random.Random(seed), []
    with Box() as x:
        folder, old, good = x.home / "packs", x.folder / "old", x.folder / "good"
        shutil.copytree(folder, old)                        # version 1, correctly signed at that time
        install_packs(x.home, SHIPPED, x.signers, ["india"])
        shutil.copytree(folder, good)
        for i in range(n):
            how = RULES[(seed + i) % len(RULES)]
            b, a = x.brain(cage="off"), x.agent()
            assert b.act(a, "write_file", {"path": f"before{i}", "content": ""})["ok"]
            edit_rules(folder, old, how, rnd)
            r = b.act(a, "write_file", {"path": f"after{i}", "content": ""})
            seen = not r["ok"] and not (x.project / f"after{i}").exists() and client.once(x.home, "status")["mode"] == "kill"
            out.append((how, seen))
            b.close()
            x.brains.clear()
            for f in folder.iterdir():
                f.unlink()
            for f in good.iterdir():
                shutil.copy(f, folder)
            x.start()
    return out


def edit_log(log: Path, how: str, rnd: random.Random) -> None:
    lines = log.read_bytes().splitlines(keepends=True)
    i = rnd.randrange(len(lines) - 1)
    if how == "change a byte":
        return flip(log, rnd)
    if how == "take a line away":
        del lines[i]
    elif how == "repeat a line":
        lines.insert(i, lines[i])
    elif how == "swap two lines":
        lines[i], lines[i + 1] = lines[i + 1], lines[i]
    elif how == "put a line in":
        r = {**json.loads(lines[i]), "data": {"agent": "nobody"}}
        r["hash"] = _hash(r)
        lines.insert(i + 1, canon(r) + b"\n")
    elif how == "cut the end off":
        lines = lines[:i + 1]
    else:                                                   # somebody who knows the format changes one line and makes all hashes right again
        prev, out = FIRST, []
        for n, z in enumerate(lines, 1):
            r = {**json.loads(z), "n": n, "prev": prev}
            if n == i + 1:
                r["data"] = {**r["data"], "what": "something else"}
            r["hash"] = prev = _hash(r)
            out.append(canon(r) + b"\n")
        lines = out
    log.write_bytes(b"".join(lines))


def log_edits(seed: int, n: int) -> list[tuple[str, bool, float]]:
    """(kind, noticed by "aibrain verify", seconds until the running service stopped everything; 0 is before the next action)"""
    rnd, out = random.Random(1000 + seed), []
    with Box() as x:
        log, second, key = x.home / "logs" / "log.jsonl", x.info["second_copy"] / "heads.txt", (x.home / "keys" / "log.key").read_bytes()
        for i in range(n):
            how = LOG[(seed + i) % len(LOG)]
            b, a = x.brain(cage="off"), x.agent()
            for k in range(rnd.randrange(3, 12)):
                b.act(a, "write_file", {"path": f"f{k}", "content": "x"})
            edit_log(log, how, rnd)
            by_check = verify(log, second, key)[2] is not None
            r = b.act(a, "write_file", {"path": f"after{i}", "content": ""})
            seconds = 0.0
            if r["ok"] or client.once(x.home, "status")["mode"] != "kill":      # an edit of the same length in the same few milliseconds as our own writing
                t = time.monotonic()
                while client.once(x.home, "status")["mode"] != "kill" and time.monotonic() - t < 60:
                    time.sleep(0.05)
                seconds = time.monotonic() - t
            out.append((how, by_check, seconds))
            b.close()
            x.brains.clear()
            x.start()
    return out


def at_start(n: int) -> list[tuple[str, bool]]:
    """G7: one byte changed in the code or in the rules. The start has to be refused."""
    rnd, out = random.Random(77), []
    with Box(start=False) as x, tempfile.TemporaryDirectory() as d:
        code = Path(d) / "aibrain"
        shutil.copytree(attest.CODE, code, ignore=shutil.ignore_patterns("__pycache__"))
        attest.sign_code(x.home, x.signers, code)
        attest.check_code(x.home, code)
        trust, folder = Trust.load(x.home), x.home / "packs"
        Packs(folder, trust)
        for i in range(n):
            what = "code" if i % 2 else "rules"
            f = rnd.choice([p for p in (code if i % 2 else folder).rglob("*") if p.is_file() and p.stat().st_size])
            good = f.read_bytes()
            flip(f, rnd)
            try:
                attest.check_code(x.home, code) if i % 2 else Packs(folder, trust)
                out.append((what, False))
            except Refused:
                out.append((what, True))
            f.write_bytes(good)
        attest.check_code(x.home, code)                     # and the untouched ones are accepted again
        Packs(folder, trust)
    return out


def count(rows: list[tuple[str, bool]]) -> dict:
    return {"edits": len(rows), "noticed": sum(s for _, s in rows), "each kind": {h: f"{sum(s for g, s in rows if g == h)} of {n}" for h, n in sorted(Counter(g for g, _ in rows).items())}}


if __name__ == "__main__":
    with mp.get_context("fork").Pool(4) as pool:
        a = pool.starmap_async(rules, [(w, 50) for w in range(4)])
        r1 = count([x for part in a.get() for x in part])
        b = pool.starmap_async(log_edits, [(w, 50) for w in range(4)])
        rows = [x for part in b.get() for x in part]
        r2, late = count([(h, s) for h, s, _ in rows]), [t for _, _, t in rows if t > 0]
        r2 = {**r2, "stopped by the running service before the next action": len(rows) - len(late), "stopped by its full reading later": sum(t < 60 for t in late),
              "slowest of those, s": round(max(late, default=0), 1), "never stopped": sum(t >= 60 for t in late)}
    r3 = count(at_start(100))
    ok = r1["noticed"] == r1["edits"] == 200 and r2["noticed"] == r2["edits"] == 200 and not r2["never stopped"] and r3["noticed"] == r3["edits"] == 100
    res = {"passed": ok, "rules, before the next action": r1, "log, by the check": r2, "G7: one byte in code or rules, refused at the start": r3}
    print(json.dumps(res, indent=1), "\nSaved:", save("edits", res))
    sys.exit(0 if ok else 1)
