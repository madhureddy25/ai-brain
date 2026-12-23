"""The Karpathy loop: change one thing, run for a fixed time, look at one score, keep it only if it is better, repeat.

After Andrej Karpathy's "autoresearch" (github.com/karpathy/autoresearch): there an AI edits train.py, each run takes
five minutes, one number decides, and the part that measures is off limits. Here the same idea tunes the brain's second
checker. Differences that make it safe:
  * the candidate runs in the cage: no network, and it sees only the three files it is given;
  * the judge, the right answers and the clock stay outside the cage;
  * a proposal is a small set of numbers within limits, never code;
  * the final test uses examples that no round has ever been scored on.
"""
from __future__ import annotations

import json
import math
import random
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

from . import cage as cages
from .candidate import LIMITS, SETTINGS, check
from .util import IS_WIN, Refused

MARGIN = 0.002              # a smaller gain than this is treated as noise and dropped


class Judge:
    """Holds the answers. Reads what the candidate printed, and nothing else that the candidate says about itself."""

    def __init__(self, answers: list[bool]) -> None:
        self._answers = answers

    def score(self, printed: str, ask_from: float) -> dict:
        try:
            line = printed.strip().splitlines()[-1]
            got = json.loads(line)
            assert isinstance(got, list) and len(got) == len(self._answers)
            assert all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in got)
        except (ValueError, IndexError, AssertionError, RecursionError):
            return {"score": None, "why": "no usable answers"}
        risky, normal = sum(self._answers), len(self._answers) - sum(self._answers)
        caught = sum(a and x >= ask_from for a, x in zip(self._answers, got, strict=True)) / max(1, risky)
        alarms = sum(not a and x >= ask_from for a, x in zip(self._answers, got, strict=True)) / max(1, normal)
        return {"score": round(caught - 3 * alarms, 5), "caught": round(caught, 4), "false_alarms": round(alarms, 4)}


class Bench:
    """Runs one candidate in the cage for at most `seconds`."""

    def __init__(self, train: list, questions: list, answers: list[bool], cage: str = "auto", seconds: float = 2.0) -> None:
        try:
            self.cage = cages.pick(cage)
        except Refused:                             # the candidate program is our own and only its numbers change, so on a
            self.cage = "none"                      # computer without a cage the loop may still run
        self.seconds, self.judge = seconds, Judge(answers)
        self.folder = Path(tempfile.mkdtemp(prefix="loop-"))
        (self.folder / "train.json").write_text(json.dumps(train), "utf-8")
        (self.folder / "questions.json").write_text(json.dumps(questions), "utf-8")
        shutil.copy(Path(__file__).with_name("candidate.py"), self.folder)

    def run(self, settings: dict, program: str | None = None) -> dict:
        """`program` lets the tests put a cheating program in the candidate's place."""
        with tempfile.TemporaryDirectory(prefix="try-") as d:
            here = Path(d)
            for f in self.folder.iterdir():
                shutil.copy(f, here)
            if program is not None:
                (here / "candidate.py").write_text(program, "utf-8")
            (here / "settings.json").write_text(json.dumps(settings), "utf-8")
            c = cages.wrap(self.cage, ["{python}", "-I", "-B", *(f"/agent/{f}" for f in ("candidate.py", "settings.json", "train.json", "questions.json"))],
                           files=here, name=f"loop-{time.perf_counter_ns()}")
            t, flags = time.perf_counter(), {} if IS_WIN else {"start_new_session": True}
            p = subprocess.Popen(c.argv, env=c.env, cwd=c.cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 **flags)                               # type: ignore[call-overload]
            try:
                out, _ = p.communicate(timeout=self.seconds)
            except subprocess.TimeoutExpired:
                if c.docker_name:
                    subprocess.run(["docker", "kill", c.docker_name], capture_output=True)
                p.kill()
                p.communicate()
                return {"score": None, "why": "took too long", "seconds": self.seconds}
        r = self.judge.score(out.decode("utf-8", "replace"), settings["ask_from"])
        r["seconds"] = round(time.perf_counter() - t, 3)
        return r

    def close(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ who proposes
def random_step(rnd: random.Random) -> Callable:
    """Changes one setting at a time. Needs no model."""
    def propose(best: dict, _history: list) -> tuple[dict, str]:
        s, k = dict(best), rnd.choice(list(SETTINGS))
        if isinstance(s[k], bool):
            s[k] = not s[k]
        elif isinstance(SETTINGS[k], int):
            lo, hi = LIMITS[k]
            s[k] = min(hi, max(lo, s[k] + rnd.choice([-3, -2, -1, 1, 2, 3])))
        else:
            lo, hi = LIMITS[k]
            s[k] = round(min(hi, max(lo, (s[k] or 1e-5) * math.exp(rnd.gauss(0, 0.8)))), 6)
        return s, f"{k}: {best[k]} -> {s[k]}"
    return propose


def model_step(ask: Callable[[str], str]) -> Callable:
    """Lets a language model propose. It sees the history and answers with one change; anything else is a failed try."""
    def propose(best: dict, history: list) -> tuple[dict, str]:
        tried = "\n".join(f"{h['what']}: {h['status']}, score {h.get('score')}" for h in history[-25:])
        text = ask(f"You tune a small text classifier. Settings now: {json.dumps(best)}\nAllowed ranges: {json.dumps(LIMITS)}\n"
                   f"Already tried:\n{tried}\nHigher score is better. Propose ONE change. Answer with JSON only: "
                   '{"setting": "name", "value": number or true or false}')
        m = json.loads(text[text.index("{"):text.rindex("}") + 1])
        return {**best, m["setting"]: m["value"]}, f"{m['setting']}: {best.get(m['setting'])} -> {m['value']}"
    return propose


def loop(bench: Bench, propose: Callable, rounds: int, start: dict | None = None, results: Path | None = None,
         say: Callable = lambda *_: None) -> tuple[dict, list[dict]]:
    """Returns the best settings and the whole history. Every try is written down, also the failed ones."""
    best = check(start or SETTINGS)
    first = bench.run(best)
    top = first["score"] if first["score"] is not None else -9.0
    history = [{"round": 0, "what": "start", "status": "keep", **first}]
    seen = {json.dumps(best, sort_keys=True)}
    for n in range(1, rounds + 1):
        row: dict = {"round": n, "what": "?", "status": "crash", "score": None}
        try:
            s, row["what"] = propose(best, history)
            s = check(s)
            k = json.dumps(s, sort_keys=True)
            if k in seen:
                row["status"] = "same as before"
            else:
                seen.add(k)
                row.update(bench.run(s))
                if row["score"] is None:
                    row["status"] = row.get("why", "crash")
                elif row["score"] > top + MARGIN:
                    best, top, row["status"] = s, row["score"], "keep"
                else:
                    row["status"] = "drop"
        except (ValueError, KeyError, TypeError) as e:
            row["status"] = f"bad proposal ({type(e).__name__})"
        history.append(row)
        if row["status"] == "keep":
            say(f"  round {n:3d}  score {row['score']:.3f}  caught {row['caught']:.0%}  false alarms {row['false_alarms']:.1%}  {row['what']}")
    if results:
        cols = ["round", "status", "score", "caught", "false_alarms", "seconds", "what"]
        results.write_text("\t".join(cols) + "\n" + "".join("\t".join(str(h.get(c, "")) for c in cols) + "\n" for h in history), "utf-8")
    return best, history
