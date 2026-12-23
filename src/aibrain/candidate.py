"""The small model that learns caution, and the program the loop runs in the cage. Standard library only.

In the cage:  python candidate.py settings.json train.json questions.json   -> prints one line: a list of numbers 0..1
`train.json` holds examples with answers. `questions.json` holds examples without answers; the judge has those outside.
"""
from __future__ import annotations

import json
import math
import re
import sys
import zlib

SETTINGS = {"words": 1, "letters": 0, "size_bits": 14, "rounds": 2, "rate": 0.1, "shrink": 0.0, "risky_weight": 1.0, "first_word": False,
            "flags": False, "ask_from": 0.5}
LIMITS = {"words": (1, 3), "letters": (0, 5), "size_bits": (8, 18), "rounds": (1, 30), "rate": (0.005, 2.0), "shrink": (0.0, 0.01),
          "risky_weight": (0.2, 10.0), "ask_from": (0.05, 0.95)}


def check(s: dict) -> dict:
    """Settings outside their limits, or unknown ones, are refused. So a proposal can only ever be a set of numbers."""
    if set(s) != set(SETTINGS):
        raise ValueError("unknown or missing setting")
    out: dict = {}
    for k, v in s.items():
        if isinstance(SETTINGS[k], bool):
            if not isinstance(v, bool):
                raise ValueError(k)
            out[k] = v
            continue
        lo, hi = LIMITS[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
            raise ValueError(k)
        out[k] = int(v) if isinstance(SETTINGS[k], int) else float(v)
    return out


def features(tool: str, what: str, s: dict) -> list[int]:
    """Turns an action into a list of numbered marks: its words, pairs of words, parts of words, the file ending."""
    text = what[:300].casefold()
    words = re.findall(r"[a-z0-9_]+|--?[a-z][\w-]*|[|><;&*~/.:@]+", text)[:60]
    marks = {f"tool {tool}"}
    for n in range(1, s["words"] + 1):
        marks |= {f"{n} " + " ".join(words[i:i + n]) for i in range(len(words) - n + 1)}
    if s["first_word"] and words:
        marks.add("first " + words[0])
        marks.add("first two " + " ".join(words[:2]))
    if s["flags"]:
        marks |= {"flag " + w for w in words if w.startswith("-")}
        marks.add(f"flags {min(4, sum(w.startswith('-') for w in words))}")
    if s["letters"]:
        for w in words:
            w = f"<{w}>"
            marks |= {"part " + w[i:i + s["letters"]] for i in range(max(1, len(w) - s["letters"] + 1))}
    size = 1 << s["size_bits"]
    return [zlib.crc32(m.encode()) % size for m in marks]


class Model:
    """Logistic regression with one learning rate for each mark (AdaGrad). Small enough to read, fast enough to use live."""

    def __init__(self, settings: dict, weights: dict | None = None) -> None:
        self.s = check(settings)
        self.w: dict[int, float] = {int(k): float(v) for k, v in (weights or {}).items()}
        self.g: dict[int, float] = {}
        self.bias = self.w.pop(-1, 0.0)

    def p(self, tool: str, what: str, marks: list[int] | None = None) -> float:
        z = self.bias + sum(self.w.get(m, 0.0) for m in (marks if marks is not None else features(tool, what, self.s)))
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))

    def learn(self, tool: str, what: str, refused: bool, weight: float = 1.0) -> None:
        marks = features(tool, what, self.s)
        err = (self.p(tool, what, marks) - (1.0 if refused else 0.0)) * weight * (self.s["risky_weight"] if refused else 1.0)
        rate, shrink = self.s["rate"], self.s["shrink"]
        for m in marks:
            self.g[m] = self.g.get(m, 1e-3) + err * err
            w = self.w.get(m, 0.0)
            self.w[m] = w - rate * (err / math.sqrt(self.g[m]) + shrink * w)
        self.bias -= 0.05 * rate * err

    def dump(self) -> dict:
        return {**{str(k): round(v, 5) for k, v in self.w.items() if abs(v) > 1e-4}, "-1": round(self.bias, 5)}


def train(settings: dict, examples: list) -> Model:
    m, order = Model(settings), list(range(len(examples)))
    seed = 12345
    for _ in range(m.s["rounds"]):
        for i in range(len(order) - 1, 0, -1):          # a fixed shuffle: the same settings always give the same model
            seed = (1103515245 * seed + 12345) % 2**31
            j = seed % (i + 1)
            order[i], order[j] = order[j], order[i]
        for i in order:
            m.learn(*examples[i])
    return m


if __name__ == "__main__":
    given, examples, questions = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:4])
    model = train(given, examples)
    print(json.dumps([round(model.p(t, w), 4) for t, w in questions]))
