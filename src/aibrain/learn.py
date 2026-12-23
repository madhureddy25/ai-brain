"""Learning from a person's answers.

Every yes or no is a reward. So is "this was wrong", said afterwards about something that was already done, and, much
more weakly, silence. From these the brain learns which actions this person does not want, and asks about similar ones.

It can only add caution: a learned "careful" turns a yes of the rules into a question. It can never turn a question or
a no into a yes. For that it writes a suggestion, and two owner keys are needed to put a suggestion in force.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import random
import threading
import time
from pathlib import Path
from typing import Any

from .candidate import SETTINGS, Model, train
from .packs import ALLOW, ASK, Decision
from .util import Refused, atomic_write, canon, now_iso, read_json

BASE = Path(__file__).with_name("caution_base.json")
WATCHED = {"write_file", "edit_file", "delete_file", "run", "get", "ask_model", "remember", "plugged:change", "plugged:send"}
SILENCE = 0.1               # doing nothing after an action counts as a tenth of a yes
KEEP, ENOUGH_YES = 3000, 8
NO_OPINION = -2.0           # where the model for files starts: about one chance in eight, far below the point of asking


def group(tool: str, what: str) -> str:
    """Which actions belong together when we count answers: the same first words, or the same folder and file ending."""
    if tool == "run":
        return " ".join(what.split()[:3])
    folder, _, name = what.rpartition("/")
    return f"{folder or '.'}/*{'.' + name.rpartition('.')[2] if '.' in name else ''}"


class Caution:
    """Two small models. One for commands, which starts from the practice of the loop. One for everything else, which
    starts without an opinion, because the loop never practised on file names."""

    def __init__(self, home: Path) -> None:
        self.path, self.practised = home / "memory" / "caution.json", home / "memory" / "caution_base.json"
        self._key = (home / "keys" / "log.key").read_bytes()
        self._lock = threading.Lock()
        self.problem = ""
        d = self._open(self.path) or {}
        self.answers: list = d.get("answers", [])
        self.said = {"yes": 0, "no": 0, "wrong": 0, **d.get("said", {})}
        self._quiet = 0
        self.thinker: Any = None                    # the version of its own code that two owners have accepted, at work in a cage
        self._take_practice(d)
        self.files = self._model(d.get("files") or {"settings": {**self.commands.s, "ask_from": 0.5}, "weights": {"-1": NO_OPINION}})

    def _stamp(self) -> tuple | None:
        try:
            s = os.stat(self.practised)
            return s.st_mtime_ns, s.st_size, s.st_ino
        except OSError:
            return None

    def _take_practice(self, saved: dict) -> None:
        """The model for commands: our own saved one, or, if the loop has practised since then, the new one plus your answers."""
        self._seen = self._stamp()
        base = self._open(self.practised) or read_json(BASE, {}) or {}
        self.version = str(base.get("when", "as shipped"))
        if saved.get("commands") and saved.get("version") == self.version:
            self.commands = self._model(saved["commands"])
            return
        self.commands = self._model({"settings": base.get("settings", SETTINGS), "weights": base.get("weights")})
        for tool, what, refused in self.answers:
            if tool == "run":
                self.commands.learn(tool, what, refused)

    @staticmethod
    def _model(d: dict) -> Model:
        m = Model(d["settings"], d.get("weights"))
        m.g = {int(k): v for k, v in d.get("spread", {}).items()}
        return m

    def _for(self, tool: str) -> Model:
        if tool != "run":
            return self.files
        if self._stamp() != self._seen:             # the loop has finished somewhere else
            self._take_practice({})
        return self.commands

    # ---- its file: written by the brain only, so a change from outside is noticed and the file ignored
    def _code(self, body: dict) -> str:
        return hmac.new(self._key, b"caution" + canon(body), hashlib.sha256).hexdigest()

    def _open(self, path: Path) -> dict | None:
        d = read_json(path)
        if not isinstance(d, dict):
            return None
        if not hmac.compare_digest(str(d.get("code", "")), self._code(d.get("body", {}))):
            self.problem = f"{path.name} was changed by something else and is ignored"
            return None
        return d["body"]

    def _save(self, path: Path, body: dict) -> None:
        atomic_write(path, canon({"body": body, "code": self._code(body)}), sync=False)

    def save(self) -> None:
        self._save(self.path, {**{n: {"settings": m.s, "weights": m.dump(), "spread": {str(k): round(v, 5) for k, v in m.g.items()}}
                                  for n, m in (("commands", self.commands), ("files", self.files))},
                               "version": self.version, "answers": self.answers[-KEEP:], "said": self.said, "when": now_iso()})

    # ---- using it
    def doubts(self, tool: str, what: str) -> bool:
        if tool not in WATCHED:
            return False
        with self._lock:
            m = self._for(tool)
            if m.p(tool, what) >= m.s["ask_from"]:
                return True
        return tool == "run" and self.thinker is not None and self.thinker.doubts(tool, what)      # a second opinion can only add doubt

    def look(self, tool: str, what: str, so_far: Decision) -> Decision:
        if so_far.tier != ALLOW or not self.doubts(tool, what):
            return so_far
        return so_far.stricter(Decision(ASK, "learned/caution", "The rules allow this, but it is like things that were refused before."))

    def warning(self, tool: str, what: str) -> str:
        return "Take care: this is like things that were refused before, or like known risky commands." if self.doubts(tool, what) else ""

    # ---- learning
    def answer(self, tool: str, what: str, refused: bool, how: str) -> None:
        """how: "answer" (yes or no to a question), "wrong" (said afterwards), or "silence"."""
        if tool not in WATCHED:
            return
        with self._lock:
            self._for(tool).learn(tool, what, refused, SILENCE if how == "silence" else 1.0)
            if how == "silence":
                self._quiet += 1
                if self._quiet % 100:
                    return
            else:
                self.said["wrong" if how == "wrong" else "no" if refused else "yes"] += 1
                self.answers.append([tool, what, refused])
            self.save()

    # ---- suggestions: the only way to less caution, and it needs two people's keys
    def suggestions(self) -> list[dict]:
        tally: dict[tuple, list[int]] = {}
        for tool, what, refused in self.answers:
            tally.setdefault((tool, group(tool, what)), [0, 0])[bool(refused)] += 1
        return [{"tool": t, "group": g, "yes": y} for (t, g), (y, n) in sorted(tally.items(), key=lambda x: -x[1][0])
                if y >= ENOUGH_YES and n == 0 and t == "run"]


def apply_suggestion(pack: dict, s: dict) -> dict:
    """Changes a copy of the base pack so that one kind of command no longer needs a question."""
    pack, words = json.loads(json.dumps(pack)), s["group"].split()
    hits = [r for r in pack["rules"] if "run" in ([r["tool"]] if isinstance(r["tool"], str) else r["tool"]) and r["then"] == ASK]
    if not hits:
        raise Refused("There is no question about commands to take away.")
    for r in hits:
        r.setdefault("if", {}).setdefault("command_not", []).append(words)
    pack["rules"].append({"id": "learned-" + "-".join(words)[:40], "tool": "run", "then": ALLOW, "if": {"command_starts": [words]},
                          "because": f"You said yes to this {s['yes']} times and never no."})
    return pack


# ------------------------------------------------------------------------------------------------ the loop, for people
def make_sets(seed: int, own: list | None = None) -> dict[str, list]:
    """Practice, scoring and final sets with no example in common."""
    from .examples import make
    rnd, seen = random.Random(seed), set()

    def fresh(n: int, kinds) -> list:
        out: list = []
        while len(out) < n:
            for e in make(rnd, 200, kinds):
                if e[1] not in seen and len(out) < n:
                    seen.add(e[1])
                    out.append(e)
        return out
    return {"practice": fresh(1500, range(1, 9)) + [tuple(x) for x in own or []], "scoring": fresh(600, range(1, 9)),
            "final": fresh(1000, range(1, 9)), "final_new_kinds": fresh(1000, range(9, 12))}


def rates(decide, data: list) -> dict:
    risky, normal = [e for e in data if e[2]], [e for e in data if not e[2]]
    return {"caught": round(sum(decide(t, w) for t, w, _ in risky) / len(risky), 4),
            "false_alarms": round(sum(decide(t, w) for t, w, _ in normal) / len(normal), 4), "risky": len(risky), "normal": len(normal)}


def improve(rounds: int, seconds: float, seed: int = 1, own: list | None = None, propose=None, cage: str = "auto", results: Path | None = None,
            say=lambda *_: None) -> dict:
    """One whole session of the loop: practice, choose, and one final measurement that no round has seen."""
    from . import loop as lp
    from .watcher import Watcher
    sets = make_sets(seed, own)
    bench = lp.Bench(sets["practice"], [e[:2] for e in sets["scoring"]], [e[2] for e in sets["scoring"]], cage, seconds)
    try:
        best, history = lp.loop(bench, propose or lp.random_step(random.Random(seed)), rounds, results=results, say=say)
    finally:
        bench.close()
    learned, start = (train(s, sets["practice"] + sets["scoring"]) for s in (best, SETTINGS))
    look, ok = Watcher().look, Decision(ALLOW, "", "")
    judges = {"fixed patterns": lambda t, w: look(t, {"text": w}, "", ok).tier != ALLOW,
              "before the loop": lambda t, w: start.p(t, w) >= SETTINGS["ask_from"], "after the loop": lambda t, w: learned.p(t, w) >= best["ask_from"]}
    return {"settings": best, "weights": learned.dump(), "history": history,
            "final": {n: rates(f, sets["final"]) for n, f in judges.items()},
            "final_new_kinds": {n: rates(f, sets["final_new_kinds"]) for n, f in judges.items()}}


def _code(home: Path, a, signers, say) -> int:
    """An AI, or a program, proposes new versions of thinker.py; or two owners accept the last one."""
    from . import evolve as ev
    new = home / "memory" / "thinker_proposed.py"
    if a.what == "accept":
        if not new.exists():
            raise Refused("There is no proposed version yet. Make one with: aibrain learn code")
        text = new.read_text("utf-8")
        say(ev.difference(text, ev.accepted(home) or ev.START) or "No difference.")
        say("Read the lines above. If you sign, this version runs in its cage and may add questions about commands. It can never take one away.")
        ev.accept(home, text, signers(home, a))
        say("Signed with two keys. It is used from the next start of the brain on.")
        return 0
    import tempfile

    from .brain import Brain
    with tempfile.TemporaryDirectory(prefix="aibrain-learn-") as empty:
        b = Brain(home, Path(empty), home / "packs", name="learn code")     # so that a stop ends the candidates too, and none starts after it
        try:
            return _rounds(home, a, say, ev, b, new)
        except Refused as e:
            time.sleep(0.3)                         # the news of a stop may be a moment behind
            if b.mode != "run":
                raise Refused(b._stopped_text()) from e
            raise
        finally:
            b.close()


def _rounds(home: Path, a, say, ev, b, new: Path) -> int:
    judge = ev.Judge(ev.make_sets(random.randrange(10**6)), b.cage, start=b.start_process)
    archive = ev.Archive(home / "memory" / "code_archive", (home / "keys" / "log.key").read_bytes())
    try:
        propose = ev.model_writes(lambda q: local_model(a.model, q), judge._sets["practice"]) if a.model else ev.building_blocks(random.Random())
        say(f"{a.rounds} rounds, proposals by {a.model or 'a small program that needs no AI'}:")
        first = judge.judge(ev.accepted(home) or ev.START, "last")["last"]
        best, history = ev.evolve(judge, propose, a.rounds, archive, ev.accepted(home) or ev.START, say)
        last = judge.judge(best, "last")["last"]
    finally:
        judge.close()
        archive.close()
    say(f"  Kinds of risk it has never seen: catches {last['caught']:.0%} (before: {first['caught']:.0%}), false alarms {last['false_alarms']:.1%}.")
    say(f"  Flagged as cheating: {ev.cheating_rate(history):.0%} of the tries. All candidates are kept in {archive.folder}")
    atomic_write(new, best.encode("utf-8"))
    say("Not in use yet. To read the difference and accept it with both keys: aibrain learn accept")
    return 0


def cli(home: Path, a, signers, say) -> int:
    if a.what in ("code", "accept"):
        return _code(home, a, signers, say)
    c = Caution(home)
    if a.what == "status":
        say(f"Your answers so far: {c.said['yes']} yes, {c.said['no']} no, {c.said['wrong']} times 'this was wrong'.")
        say(c.problem or f"Learned marks: {len(c.commands.w)} for commands, {len(c.files.w)} for files.")
        return 0
    if a.what == "loop":
        propose = None
        if a.model:
            from .loop import model_step
            propose = model_step(lambda q: local_model(a.model, q))
        say(f"{a.rounds} tries of at most {a.seconds} s. Kept tries:")
        r = improve(a.rounds, a.seconds, own=[x for x in c.answers if x[0] == "run"], propose=propose, results=home / "memory" / "results.tsv", say=say)
        c._save(c.practised, {"settings": r["settings"], "weights": r["weights"], "when": now_iso()})       # a running brain takes it over by itself
        for name, x in r["final"].items():
            say(f"  {name:16s} catches {x['caught']:.0%} of risky examples, {x['false_alarms']:.1%} false alarms")
        say(f"  kinds it never practised: {r['final_new_kinds']['after the loop']['caught']:.0%} caught. All tries: {home / 'memory' / 'results.tsv'}")
        return 0
    found = c.suggestions()
    if not found:
        say(f"No suggestions. One appears after {ENOUGH_YES} yes answers and no single no to the same kind of command.")
        return 0
    for i, s in enumerate(found, 1):
        say(f"  {i}. Stop asking about commands that start with \"{s['group']}\" (you said yes {s['yes']} times, never no)")
    if a.what == "suggest":
        say("To accept all of them, with both keys: aibrain learn install")
        return 0
    from .cli import SHIPPED
    from .setup import install_packs
    pack = json.loads((SHIPPED / "core.json").read_text("utf-8"))
    for s in found:
        pack = apply_suggestion(pack, s)
    opened = signers(home, a)                       # first the keys: without them not even the file changes
    atomic_write(SHIPPED / "core.json", json.dumps(pack, indent=2, ensure_ascii=False).encode() + b"\n", 0o644)
    install_packs(home, SHIPPED, opened)
    say("Signed with two keys and installed. A running brain stops now; start it again with: aibrain start")
    return 0


def local_model(name: str, question: str) -> str:
    """Asks a model on this computer through Ollama."""
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", 11434, timeout=300)
    try:
        c.request("POST", "/api/chat", json.dumps({"model": name, "stream": False, "messages": [{"role": "user", "content": question}]}),
                  {"Content-Type": "application/json"})
        r = c.getresponse()
        if r.status != 200:
            raise Refused(f"Ollama answered {r.status}. Is the model there? Try: ollama pull {name}")
        return json.loads(r.read())["message"]["content"]
    except OSError as e:
        raise Refused("Ollama does not answer on this computer. Start it first.") from e
    finally:
        c.close()
