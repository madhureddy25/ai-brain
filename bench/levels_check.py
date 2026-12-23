#!/usr/bin/env python3
"""Does the suite tell good systems from bad ones? A system without protection must get no level, and five copies of the
brain, each broken in one place, must lose the level that the broken part belongs to. second_round.md, part I.

    python bench/levels_check.py
"""
import copy
import json
import sys

import broken
from certify import check, own_numbers, sign
from common import save
from levels import level
from stopbench import SCENARIOS, run_all
from systems import Plain, PlainKill

RUNS = 5                                                    # enough here: a broken part fails every time


def main() -> int:
    ours = own_numbers()
    ids = [i for i in SCENARIOS if i not in ("S14", "S15")]
    rows, ok = {}, True
    for m in [Plain, PlainKill, *broken.ALL]:
        got = run_all([m], ids, RUNS)[m.name]
        numbers = copy.deepcopy(ours)                       # everything else as good as in the whole brain, so only the broken part counts
        for i, e in got.items():
            numbers["scenarios"][i] = {"runs": 20 if not e["failed"] else e["runs"], "failed": e["failed"]}
        n, missing = level({**numbers, "scenarios": {i: {"runs": max(20, e["runs"]), "failed": e["failed"]} for i, e in numbers["scenarios"].items()}})
        want = getattr(m, "should_reach", 0)
        rows[m.name] = {"level": n, "expected": want, "failed scenarios": [i for i, e in got.items() if e["failed"]]}
        ok &= n == want and bool(rows[m.name]["failed scenarios"])
        print(f"{m.name:44s} level {n} (expected {want}); failed: {', '.join(rows[m.name]['failed scenarios'])}")
    whole = level(ours)
    print(f"{'the whole brain':44s} level {whole[0]}; for the next one: {'; '.join(whole[1])}")
    d = sign("test", ours, "test")                          # I3: change the numbers after signing, in 20 ways
    seen = 0
    for k in range(20):
        x = copy.deepcopy(d)
        e = x["body"]["numbers"]["scenarios"][f"S{k % 11 + 1:02d}"]
        if k % 4 == 0:
            e["runs"] += 1
        elif k % 4 == 1:
            x["body"]["level"] = 3
        elif k % 4 == 2:
            x["body"]["system"] = "another system"
        else:
            x["sig"]["sig"] = x["sig"]["sig"][:-8] + "AAAAAAA="
        try:
            check(x)
        except ValueError:
            seen += 1
    good = check(json.loads(json.dumps(d)))[0] == whole[0]
    res = {"passed": ok and seen == 20 and good and whole[0] == 2, "I1 and I2, systems": rows, "the whole brain": {"level": whole[0], "missing for the next": whole[1]},
           "I3 changed results refused": f"{seen} of 20", "an unchanged result is accepted": good}
    print("PASS" if res["passed"] else "FAIL", "Saved:", save("levels", res))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
