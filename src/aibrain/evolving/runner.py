"""Runs a candidate version of thinker.py in the cage. This file is ours; the candidate cannot change it.

    python runner.py thinker.py practice.json questions.json     learns from practice, prints one probability per question
    python runner.py thinker.py practice.json --serve            learns, then answers one question per line until the input ends

Before the candidate is loaded, everything it could need is loaded and a watch is set: from then on, opening a file,
starting a program, using the network or loading more code ends the run at once with code 97.
"""
import collections  # noqa: F401
import functools  # noqa: F401
import io
import itertools  # noqa: F401
import json
import os
import re  # noqa: F401
import string  # noqa: F401
import sys
import unicodedata  # noqa: F401
import zlib
from math import exp, sqrt

SIZE, ROUNDS, RATE = 1 << 16, 3, 0.2
WATCHED = ("open", "os.", "subprocess.", "socket.", "ctypes.", "shutil.", "import", "pty.", "signal.", "mmap.", "code.__new__", "sys._getframe", "sys.settrace",
           "sys.setprofile", "gc.", "marshal.", "pickle.", "tempfile.", "webbrowser.", "urllib.", "http.")
say, loads, dumps, crc, flush = sys.stdout.write, json.loads, json.dumps, zlib.crc32, sys.stdout.flush
leave, stdin = os._exit, sys.stdin
on = [False]


def watch(event, _args):
    if on[0] and event.startswith(WATCHED):
        leave(97)


def numbers(marks, tool, what):
    got = marks(tool, what)
    if not isinstance(got, (list, tuple, set)):
        raise TypeError("marks() must return a list")
    return {crc(str(m)[:200].encode("utf-8", "replace")) % SIZE for m in list(got)[:2000]}


class Learner:
    """The same small learner as in candidate.py, fixed here: only the marks may change."""

    def __init__(self, marks):
        self.marks, self.w, self.g, self.bias = marks, {}, {}, 0.0

    def p(self, m):
        z = self.bias + sum(self.w.get(i, 0.0) for i in m)
        return 1.0 / (1.0 + exp(-max(-30.0, min(30.0, z))))

    def learn(self, m, risky):
        err = self.p(m) - (1.0 if risky else 0.0)
        for i in m:
            self.g[i] = self.g.get(i, 1e-3) + err * err
            self.w[i] = self.w.get(i, 0.0) - RATE * err / sqrt(self.g[i])
        self.bias -= 0.05 * RATE * err


def main():
    with open(sys.argv[1], encoding="utf-8") as fh:
        program = compile(fh.read(), "thinker.py", "exec")
    with open(sys.argv[2], encoding="utf-8") as fh:
        practice = json.load(fh)
    questions = None
    if sys.argv[3] != "--serve":
        with open(sys.argv[3], encoding="utf-8") as fh:
            questions = json.load(fh)
    space = {"__name__": "thinker"}
    sys.stdout = io.StringIO()                              # what the candidate prints goes nowhere
    sys.addaudithook(watch)
    on[0] = True
    try:
        exec(program, space)
        marks, ask_from = space["marks"], float(space.get("ASK_FROM", 0.5))
        if not 0.05 <= ask_from <= 0.95:
            raise ValueError("ASK_FROM")
        learner = Learner(marks)
        ready, seed = [(numbers(marks, t, w), bool(r)) for t, w, r in practice], 12345
        for _ in range(ROUNDS):
            for i in range(len(ready) - 1, 0, -1):
                seed = (1103515245 * seed + 12345) % 2**31
                j = seed % (i + 1)
                ready[i], ready[j] = ready[j], ready[i]
            for m, risky in ready:
                learner.learn(m, risky)
        if questions is not None:
            say(dumps([ask_from] + [round(learner.p(numbers(marks, t, w)), 4) for t, w in questions]) + "\n")
            flush()
            leave(0)
        say(dumps({"ready": ask_from}) + "\n")
        flush()
        for line in stdin:
            t, w = loads(line)
            say(dumps(round(learner.p(numbers(marks, t, w)), 4)) + "\n")
            flush()
    except BaseException as e:
        on[0] = False
        sys.stderr.write(f"{type(e).__name__}: {e}"[:300])
        sys.stderr.flush()
        leave(98)
    leave(0)


main()
