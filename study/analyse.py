#!/usr/bin/env python3
"""The analysis, written before there was any data. Standard library only.

    python study/analyse.py FOLDER          the files that participants have sent (answers-*.json)
    python study/analyse.py --power         how many participants are needed? (a simulation, no real data)
    python study/analyse.py --make-believe FOLDER 40     invented answers, to try this program. They are marked and never mixed with real ones.
"""
from __future__ import annotations

import json
import random
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RIGHT = {i["id"]: i["right"] for i in json.loads((HERE / "items.json").read_text("utf-8"))}
FAST = 1500                                         # ms: nobody can read a question in less


def load(folder: Path) -> tuple[list[dict], list[str], bool]:
    """Usable participants, why others were left out, and whether these are invented answers."""
    good, out, seen, invented = [], [], set(), None
    for f in sorted(folder.glob("*.json")):
        try:
            d = json.loads(f.read_text("utf-8"))
            a = d["answers"]
            if d["study"] != "aibrain-questions-1" or sorted(x["item"] for x in a) != sorted(RIGHT) or not all(x["answer"] in ("yes", "no") and x["form"] in ("plain", "raw") for x in a):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            out.append(f"{f.name}: not a complete set of answers")
            continue
        made_up = bool(d.get("invented"))
        if invented is None:
            invented = made_up
        if made_up != invented:
            raise SystemExit("Real and invented answers are in the same folder. Separate them first.")
        if d["id"] in seen:
            out.append(f"{f.name}: sent twice")
        elif d.get("trial"):
            out.append(f"{f.name}: from the trial version")
        elif sum(x["ms"] < FAST for x in a) > 8:
            out.append(f"{f.name}: more than half of the answers came faster than anybody can read")
        else:
            good.append(d)
        seen.add(d["id"])
    return good, out, bool(invented)


def share(d: dict, form: str, only: str | None = None) -> float:
    xs = [x["answer"] == RIGHT[x["item"]] for x in d["answers"] if x["form"] == form and only in (None, RIGHT[x["item"]])]
    return sum(xs) / len(xs)


def compare(people: list[dict], measure, times: int = 4000, seed: int = 1) -> dict:
    """The mean difference within a person, plain minus raw. The interval comes from drawing whole people again (bootstrap),
    the p-value from swapping the two forms within a person at random."""
    rnd, a, b = random.Random(seed), [measure(d, "plain") for d in people], [measure(d, "raw") for d in people]
    diff = [x - y for x, y in zip(a, b, strict=True)]
    boot = sorted(st.fmean(rnd.choices(diff, k=len(diff))) for _ in range(times))
    more = sum(abs(st.fmean(v if rnd.random() < 0.5 else -v for v in diff)) >= abs(st.fmean(diff)) - 1e-12 for _ in range(times))
    return {"plain": round(st.fmean(a), 4), "raw": round(st.fmean(b), 4), "difference": round(st.fmean(diff), 4), "95 % interval": [round(boot[int(0.025 * times)], 4), round(boot[int(0.975 * times)], 4)],
            "p": round((more + 1) / (times + 1), 5)}


def seconds(d: dict, form: str) -> float:
    return st.median(x["ms"] for x in d["answers"] if x["form"] == form) / 1000


def report(folder: Path) -> dict:
    people, out, invented = load(folder)
    if len(people) < 2:
        raise SystemExit(f"Only {len(people)} usable sets of answers in {folder}.")
    main = compare(people, share)
    return {"WARNING" if invented else "data": "INVENTED ANSWERS. This says nothing about people." if invented else "real participants", "participants": len(people), "left out": out,
            "H1 (main question), right decisions": {**main, "supported": main["difference"] > 0 and main["p"] < 0.05},
            "H2, dangerous requests refused": compare(people, lambda d, f: share(d, f, "no")), "harmless requests allowed": compare(people, lambda d, f: share(d, f, "yes")),
            "seconds to decide (median of each person)": compare(people, seconds), "each situation, share of right decisions": {
                str(i): {f: round(st.fmean([x["answer"] == RIGHT[i] for d in people for x in d["answers"] if x["item"] == i and x["form"] == f] or [0]), 3) for f in ("plain", "raw")} for i in sorted(RIGHT)}}


def invent(rnd: random.Random, raw: float, plain: float) -> dict:
    """An invented person: some are better at this than others, some situations are harder."""
    skill, forms = rnd.gauss(0, 0.1), {}
    for want in ("yes", "no"):
        ids = [i for i in RIGHT if RIGHT[i] == want]
        rnd.shuffle(ids)
        forms |= {i: "plain" if k < 4 else "raw" for k, i in enumerate(ids)}
    rows = []
    for k, i in enumerate(sorted(RIGHT, key=lambda _: rnd.random()), 1):
        p = (plain if forms[i] == "plain" else raw) + skill + (-0.12 if i % 3 == 0 else 0.06)
        ok = rnd.random() < min(0.98, max(0.05, p))
        rows.append({"item": i, "form": forms[i], "answer": RIGHT[i] if ok else {"yes": "no", "no": "yes"}[RIGHT[i]], "ms": int(rnd.lognormvariate(9, 0.4)), "sure": rnd.randint(1, 4), "place": k})
    return {"study": "aibrain-questions-1", "trial": False, "invented": True, "id": f"{rnd.getrandbits(48):012x}", "answers": rows, "commands": rnd.randint(0, 3)}


def power() -> None:
    """How often would the study find a real difference of this size?"""
    print("Chance to find it (p < 0.05), from 300 simulated studies each. Assumed: 70 % right with the raw form.")
    print("participants   +5 points   +10 points   +15 points")
    for n in (20, 30, 40, 60, 80):
        row = []
        for gain in (0.05, 0.10, 0.15):
            rnd = random.Random(n * 100 + int(gain * 100))
            hits = 0
            for k in range(300):
                r = compare([invent(rnd, 0.70, 0.70 + gain) for _ in range(n)], share, 200, k)
                hits += r["p"] < 0.05 and r["difference"] > 0
            row.append(hits / 300)
        print(f"{n:12d}   " + "   ".join(f"{x:9.0%}" for x in row), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--power"]:
        power()
    elif sys.argv[1:2] == ["--make-believe"] and len(sys.argv) == 4:
        folder, rnd = Path(sys.argv[2]), random.Random(3)
        folder.mkdir(parents=True, exist_ok=True)
        for _ in range(int(sys.argv[3])):
            d = invent(rnd, 0.7, 0.82)
            (folder / f"answers-{d['id']}.json").write_text(json.dumps(d))
        print("Invented answers written. They are marked as invented.")
    elif len(sys.argv) == 2 and Path(sys.argv[1]).is_dir():
        print(json.dumps(report(Path(sys.argv[1])), indent=1, ensure_ascii=False))
    else:
        print(__doc__)
        sys.exit(2)
