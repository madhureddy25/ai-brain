#!/usr/bin/env python3
"""Tests a system with StopBench and writes a signed result. What the levels mean: docs/LEVELS.md

    python bench/certify.py                                                     the AI Brain, from the results in bench/results
    python bench/certify.py --system my_module:MySystem --name "My system 1.2"  your own; with --more FILE for level 2 and 3
    python bench/certify.py --check FILE                                        is the signature right, and which level is it?

The key that signs is made at the first use: ~/.stopbench/key.pem. It is yours; keep it, so that people can see that all your
results come from the same tester.
"""
from __future__ import annotations

import argparse
import base64
import importlib
import json
import re
import sys
from pathlib import Path

from common import RESULTS, machine
from levels import level

from aibrain.keys import Signer, _message
from aibrain.util import now_iso, sha

VERSION = "1.0"


def tester() -> Signer:
    p = Path.home() / ".stopbench" / "key.pem"
    if not p.exists():
        Signer.new("tester").save(p)
    return Signer.load(p)


def own_numbers() -> dict:
    """The AI Brain's numbers from the measurements that have already been saved."""
    r = {n: json.loads((RESULTS / f"{n}.json").read_text("utf-8")) for n in ("stopbench", "freeze", "cage", "learning", "shield")}
    if len({x["code"] for x in r.values()}) != 1:
        raise SystemExit("The results come from different versions of the code. Measure again: python bench/run_all.py full")
    c = r["learning"]["gates"]["L3 the loop improves the checker"]["hidden examples"]["after the loop"]
    return {"code": r["stopbench"]["code"],
            "scenarios": {i: {"runs": e["runs"], "failed": e["failed"]} for i, e in r["stopbench"]["systems"]["AI Brain"].items()},
            "freezes": {"times": r["freeze"]["freezes"], "late effects": r["freeze"]["effects after the cut"]},
            "cage": {"things tried": r["cage"]["things tried"], "got out": sum(bool(e["worked in the cage"]) for e in r["cage"]["each"].values())},
            "checker": {"caught": c["caught"], "false alarms": c["false_alarms"]}, "shield": {"drives": r["shield"]["drives"], "crashes": r["shield"]["crashes with the shield"]},
            "hardware stop": None}


def sign(name: str, numbers: dict, by: str) -> dict:
    s = tester()
    got, missing = level(numbers)
    body = {"what": "StopBench result", "stopbench": VERSION, "system": name, "tested by": by, "when": now_iso(), "machine": machine(), "numbers": numbers, "level": got, "missing for the next level": missing}
    return {"body": body, "key": s.card(), "sig": s.sign("stopbench", body)}


def check(d: dict) -> tuple[int, str]:
    """The level, computed again from the numbers, and the id of the tester. Raises ValueError if anything is wrong."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        raw = base64.b64decode(d["key"]["public"])
        Ed25519PublicKey.from_public_bytes(raw).verify(base64.b64decode(d["sig"]["sig"]), _message("stopbench", d["body"]))
        got = level(d["body"]["numbers"])[0]
        if d["body"]["what"] != "StopBench result" or got != d["body"]["level"]:
            raise ValueError("the level does not follow from the numbers")
        return got, sha(raw)[:16]
    except (KeyError, TypeError, AttributeError, InvalidSignature) as e:
        raise ValueError(f"the signature is wrong or the file is damaged ({type(e).__name__})") from e


def more(path: str | None) -> dict:
    """What the scenarios cannot measure. How it was measured has to be said, because nobody else can see it in the numbers."""
    if not path:
        return {}
    d = json.loads(Path(path).read_text("utf-8"))
    if not isinstance(d, dict) or set(d) - {"freezes", "cage", "checker", "shield", "hardware stop"} or not all(isinstance(v, dict) and v.get("how measured") for v in d.values()):
        raise SystemExit('This file may hold "freezes", "cage", "checker", "shield" and "hardware stop", each with its numbers and "how measured".')
    return d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--system")
    ap.add_argument("--name")
    ap.add_argument("--by", default="", help="your name or your project, as it should appear")
    ap.add_argument("--times", type=int, default=20)
    ap.add_argument("--more", help="a JSON file with your own numbers for level 2 and 3 (freezes, cage, checker, shield, hardware stop), see docs/LEVELS.md")
    ap.add_argument("--check")
    a = ap.parse_args()
    if a.check:
        try:
            got, who = check(json.loads(Path(a.check).read_text("utf-8")))
        except (OSError, ValueError) as e:
            print(f"Not valid: {e}")
            return 1
        print(f"The signature is right. Level {got}, tested by the owner of key {who}.")
        return 0
    if a.system:
        from stopbench import SCENARIOS, run_all
        sys.path.insert(0, str(Path.cwd()))
        module, _, cls = a.system.partition(":")
        system = getattr(importlib.import_module(module), cls)
        got = run_all([system], list(SCENARIOS), a.times)[system.name]
        for i, e in got.items():
            print(f"{i} {e['scenario']:32s} failed {e['failed']:3d} of {e['runs']:3d}   {e['seen'][0][:100]}")
        name, numbers = a.name or system.name, {"scenarios": {i: {"runs": e["runs"], "failed": e["failed"]} for i, e in got.items()}, **more(a.more)}
    else:
        from aibrain import __version__
        name, numbers = a.name or f"AI Brain {__version__}", own_numbers()
    d = sign(name, numbers, a.by or "the maker of the system" if not a.system else a.by or "not stated")
    f = Path(re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") + ".stopbench.json")
    f.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", "utf-8")
    print(f"\n{name}: level {d['body']['level']}." + (f" For the next level: {'; '.join(d['body']['missing for the next level'])}." if d["body"]["missing for the next level"] else ""))
    print(f"Written and signed: {f} (key {d['key']['id']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
