"""The brain: every request of an agent goes through `Brain.act`, and there is no other way to a tool."""
from __future__ import annotations

import json
import os
import queue
import random
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import cage as cages
from . import client, ethics
from .core import describe_pid
from .keys import Trust
from .learn import Caution
from .packs import ALLOW, ASK, BLOCK, Decision, Packs, RulesChanged
from .questions import Question, Questions, plain
from .stopstate import KILL, PAUSE, RUN
from .tools import MOST_TEXT, Action, ToolHost
from .util import IS_WIN, Refused, Stopped, private_dir
from .vault import Vault
from .watcher import Watcher
from .workspace import Workspace

LONGEST_REQUEST = 4_000_000
STRANGERS = "strangers"                             # the label of text that somebody outside wrote. Unlike other labels it is no secret.


@dataclass
class Agent:
    name: str
    seen: set[str] = field(default_factory=set)     # labels of private data it has looked at
    finished: str | None = None                     # why its work is over
    moments: deque = field(default_factory=deque)   # times of its last actions
    unasked: int = 0                                # questions that were not passed on
    end: Callable[[], None] | None = None           # how to end its program; the VS Code assistant has none
    pid: int = 0                                    # the number of that program
    last_action: float = field(default_factory=time.monotonic)


@dataclass
class Permit:
    """One action that the stop service has written down and allowed. It is open until the work is done."""
    agent: Agent
    action: Action
    number: int
    by: str
    before: dict | None = None                      # what the project looked like before a command


class Brain:
    def __init__(self, home: Path, project: Path, packs: Path, *, name: str = "brain", cage: str = "auto",
                 secrets: dict[str, str] | None = None, vault: Vault | None = None, services: dict | None = None,
                 purpose: str = "", purpose_confirmed: bool = False, watcher_model: Callable[[str], str] | None = None, own_process: bool = True,
                 pause_wait: float | None = None) -> None:
        confirmed = ethics.check_purpose(purpose, purpose_confirmed)
        self.home, self.name, self.own_process, self.pid = home, name, own_process, os.getpid()
        self.work = Workspace(project, home)
        self.vault = vault or Vault(secrets)
        self.cage = cages.pick(cage)
        self.dead: str | None = None
        self.outdated: str | None = None            # set when the rules on disk are no longer the ones we loaded
        self.pause_wait = pause_wait
        self.listen = False                         # tests set this to keep what an agent says
        self._closed = threading.Event()
        self.agents: dict[str, Agent] = {}
        self._programs: dict[int, tuple[str, subprocess.Popen, cages.Caged]] = {}       # everything that runs in a cage now
        self.on_stop: list[Callable[[], None]] = []         # for guarded tools of other programs: cancel what is running
        self._starter = _Starter()                  # one lasting thread starts all processes: see _Starter
        client.ensure_core(home)
        self.link = client.BrainSide(home, name, self._mode_changed, self._lost_core, own_process)
        try:
            self.packs = Packs(packs, Trust.load(home), self._version_in_use())
        except RulesChanged as e:
            self.halt(str(e))
            self.close()
            raise
        self.host = ToolHost(home, self.work, self.vault, self.cage, services)
        self.host.may_read = self._may_read
        self.host.start_process = self.start_process
        self.host.kill_process = cages.end
        self.questions = Questions(self.packs.limits)
        self.watcher = Watcher(watcher_model)
        self.caution = Caution(home)
        self.note("rules", {"version": self.packs.version, "digest": self.packs.digest, "packs": self.packs.names,
                            "cage": self.cage, "purpose": purpose or "not stated",
                            **({"a person confirmed that it is not": confirmed} if confirmed else {})})
        self._remember_version()
        if (home / "memory" / "thinker.json").exists():
            self.caution.thinker = _NotReady()
            threading.Thread(target=self._start_thinker, daemon=True, name="thinker").start()
        if self.cage == "bwrap":                            # Docker and Windows count all memory of a cage together; here we do
            threading.Thread(target=self._watch_memory, daemon=True, name="memory").start()

    def _start_thinker(self) -> None:
        """The version of its own code that two owners have accepted. It runs in a cage and can only add a question."""
        from . import evolve
        from .examples import make
        try:
            if self.cage not in ("bwrap", "docker", "gvisor"):
                raise Refused("there is no cage for it here")
            text = evolve.accepted(self.home)
            practice = make(random.Random(7), 2500, range(1, 12)) + [tuple(x) for x in self.caution.answers if x[0] == "run"]
            t = evolve.Thinker(text or evolve.START, practice, self.cage, start=self._starter.start)
            if self._closed.is_set():
                t.close()
            else:
                self.caution.thinker = t
        except Refused as e:
            self.caution.thinker = None
            try:
                self.note("thinker", {"used": False, "why": str(e)})
            except client.CoreGone:
                pass

    def _watch_memory(self) -> None:
        while not self._closed.wait(0.5):
            now = dict(self._programs)
            for pid, mb in (cages.memory_of(list(now)) if now else {}).items():
                if mb > cages.TOGETHER_MB:
                    name, proc, c = now[pid]
                    c.extra["why"] = f"used too much memory ({mb:.0f} MB)"
                    for a in [a for a in list(self.agents.values()) if a.pid == pid]:
                        self.end_agent(a, c.extra["why"])
                    cages.end(proc, c)
                    try:
                        self.note("memory", {"agent": name, "mb": round(mb)})
                    except client.CoreGone:
                        return

    # ---------------------------------------------------------------- old rules cannot come back
    def _version_file(self) -> Path:
        return self.home / "state" / "rules_version"

    def _version_in_use(self) -> int:
        try:
            return int(self._version_file().read_text())
        except (OSError, ValueError):
            return 0

    def _remember_version(self) -> None:
        if self.packs.version > self._version_in_use():
            self._version_file().write_text(str(self.packs.version))

    # ---------------------------------------------------------------- stopping, seen from the brain
    @property
    def mode(self) -> str:
        return KILL if self.dead else self.link.mode

    def _mode_changed(self, mode: str, why: str) -> None:
        if mode == KILL:
            if hasattr(self, "host"):
                self.host.cancel_network()
            for f in list(self.on_stop):
                f()
            for a in list(self.agents.values()):            # programs die; an assistant's session is only blocked,
                if a.end:                                   # so it can go on after a restart with two keys
                    self.end_agent(a, f"stopped: {why}")

    def _lost_core(self, why: str) -> None:
        self.dead = why
        self._mode_changed(KILL, why)

    def halt(self, why: str) -> None:
        """The brain itself pulls the switch. Uses its own connection, so it can never wait for itself."""
        try:
            gone = client.stop(self.home, "kill", f"brain {self.name}", why).get("by_force")
        except client.CoreGone:
            gone = True
        if gone:
            self._lost_core(why)
        self.link.mode = KILL
        self.link.why = why

    def end_agent(self, a: Agent, why: str) -> None:
        if a.finished is None:
            a.finished = why
        if a.end:
            a.end()

    def _stopped_text(self) -> str:
        return f"Stopped. Nothing was done. ({plain(self.link.why or self.dead or 'a person asked for it', 200)})"

    def _must_run(self, gone: Callable[[], bool] = lambda: False) -> None:
        end = time.monotonic() + self.pause_wait if self.pause_wait is not None else float("inf")
        while self.mode == PAUSE and time.monotonic() < end and not gone():
            time.sleep(0.02)
        if self.mode != RUN:
            raise Stopped(self._stopped_text())

    # ---------------------------------------------------------------- the only way to a tool
    def act(self, agent: Agent, tool, args, why="") -> dict:
        try:
            return {"ok": True, "result": self._clean(self._act(agent, tool, args, why))}
        except Refused as e:
            return {"ok": False, "refused": self.vault.hide(str(e))}
        except client.CoreGone as e:
            self._lost_core(str(e))
            return {"ok": False, "refused": self._stopped_text()}
        except Exception as e:                              # a request so odd, or a slip of ours: the answer is no, and the brain goes on
            return {"ok": False, "refused": f"This request could not be handled ({type(e).__name__}), so nothing was done."}

    def begin(self, agent: Agent, tool, args, why="", gone: Callable[[], bool] = lambda: False, rest: float = 0.0) -> Permit:
        """Everything that comes before the work: the checks, the question to a person, the line in the log, the permit.
        `gone` says that nobody waits for this action any more. `rest`: a machine that moves needs up to so many seconds to
        come to a stand, and a stop gives it that time."""
        if os.getpid() != self.pid:                         # after a fork both halves would talk on the same line
            raise Refused("This program has split in two, and only the first part is connected to the brain. Connect the other part by itself.")
        if agent.finished:
            raise Refused(f"Your work is over ({agent.finished}).")
        self._must_run(gone)
        self._not_too_fast(agent)
        a = self.host.read(tool, args, why)
        self._rules_unchanged()
        self._trap(agent, a)
        d, by = self._decide(agent, a), "rules"
        if d.tier == BLOCK:
            self.note("blocked", self._short(agent, a, d))
            raise Refused(f"Blocked: {d.because}")
        if d.tier == ASK:
            by = self._ask(agent, a, d, gone)
            again = self.host.read(tool, args, why)         # time has passed: look at everything once more
            self._rules_unchanged()
            if (again.digest, again.facts.get("path")) != (a.digest, a.facts.get("path")) \
                    or self._decide(agent, again).tier == BLOCK:
                raise Refused("Something changed while the person was deciding, so it was not done.")
            a = again
        before = None
        if tool == "run":                                   # a command can read everything, so count it as seen,
            agent.seen |= self._labels_in_project()
            before = self.work.look() if agent.seen else None       # and whatever it writes or renames may hold it
        if gone():
            raise Refused("Nobody waits for this any more, so it was not done.")
        r = self.link.ask("begin", action={**self._short(agent, a, d), "by": by}, rest=rest)
        if not r["ok"]:
            self.link.mode, self.link.why = r.get("mode", KILL), r.get("why", "")
            if self.link.mode == PAUSE:                     # paused at the last moment: wait, then start over
                return self.begin(agent, tool, args, why, gone, rest)
            raise Stopped(self._stopped_text())
        if self.dead:                                       # the permit came too late: we had already given up on the stop service
            raise Stopped(self._stopped_text())
        agent.last_action = time.monotonic()
        return Permit(agent, a, r["no"], by, before)

    def end(self, p: Permit, outcome: str = "ok") -> None:
        """The work is done, or it failed. Closes the permit and remembers what the agent, or a command, has seen."""
        tool, agent = p.action.tool, p.agent
        try:
            self.link.ask("end", no=p.number, result=self.vault.hide(outcome))
        finally:
            if self.host.tools[tool].strangers:
                agent.seen.add(STRANGERS)
            if p.before is not None:
                self._follow(p.before, agent.seen)
        if p.by == "rules" and outcome == "ok":
            self._learn(tool, self._what(p.action), False, "silence")

    def _follow(self, before: dict, seen: set[str]) -> None:
        """Whatever a command has made, changed or renamed may hold what the AI has seen, so it gets the same labels."""
        try:
            if new := [rel for rel, s in self.work.look().items() if before.get(rel) != s]:
                self.work.add_labels(new, seen)
        except (OSError, Refused) as e:                     # from here on nobody would know what is private
            why = f"The list of private files could not be written ({e})."
            self.halt(why)
            raise Stopped(f"The command was carried out, but then everything was stopped. {why}") from e

    def _act(self, agent: Agent, tool, args, why):
        p = self.begin(agent, tool, args, why)
        a, outcome = p.action, "ok"
        try:
            if agent.seen and tool in ("write_file", "edit_file"):
                self.work.add_labels([a.facts["path"]], agent.seen)
            result = self.host.execute(a, self.host.permissions.give(a.digest, p.number), agent)
            if tool == "read_file":
                agent.seen |= self._labels(a.facts["path"])
            elif tool == "search":
                for hit in result:
                    agent.seen |= self._labels(hit.split(":", 1)[0])
            return result
        except Refused as e:
            outcome = f"refused: {e}"[:200]
            raise
        except Exception as e:                              # a tool that breaks must not break the brain
            outcome = f"failed: {type(e).__name__}"
            raise Refused(f"It did not work ({type(e).__name__}: {str(e)[:200]}).") from e
        finally:
            try:
                self.end(p, outcome)
            except client.CoreGone as e:
                self._lost_core(str(e))
                raise Stopped(f"Stopped while this was being done, so it may or may not have happened. ({plain(str(e), 200)})") from e

    def _decide(self, agent: Agent, a: Action) -> Decision:
        path = a.facts.get("path")
        facts = {**a.facts, "labels": self._labels(path) if path else set(), "seen": agent.seen}
        d = self.packs.decide(self._kind(a.tool), facts)
        tool = self.host.tools[a.tool]
        if private := ", ".join(sorted(agent.seen - {STRANGERS})):          # rule 12, in code: no pack can switch it off
            if tool.outside and not self._is_local(a):
                d = d.stricter(Decision(BLOCK, "private-stays-inside", f"This AI has seen {private} data, so it may not send anything out."))
            elif tool.plugged:                              # even a search can carry something out, in the words it searches for
                d = d.stricter(Decision(ASK, "private-may-leave", f"This AI has seen {private} data, and the brain cannot tell whether this tool passes on what it is given."))
        if d.tier == BLOCK:
            return d
        return self._caution(a, self.watcher.look(self._kind(a.tool), facts, a.why, d))

    def _is_local(self, a: Action) -> bool:
        return not self.host.tools[a.tool].plugged and bool(self.host.services.get(a.args.get("service"), {}).get("local"))

    def _kind(self, tool: str) -> str:
        """What rules and lessons know a tool as: its own name, or for a tool of another program only what it can do."""
        t = self.host.tools.get(tool)
        return f"plugged:{t.plugged}" if t and t.plugged else tool

    def _lesson(self, tool: str, what: str) -> tuple[str, str]:
        kind = self._kind(tool)
        return kind, what if kind == tool else f"{tool} {what}"

    def _caution(self, a: Action, so_far: Decision) -> Decision:
        return self.caution.look(*self._lesson(a.tool, self._what(a)), so_far)

    def _what(self, a: Action) -> str:
        """The short form of an action that is logged and learned from. Never the content of a file, never a key."""
        return self.vault.hide(" ".join(str(a.facts.get("path") or a.facts.get("text", ""))[:300].split("\n")))

    def _ask(self, agent: Agent, a: Action, d: Decision, gone: Callable[[], bool]) -> str:
        if not self.questions.room(agent.name):
            agent.unasked += 1
            if agent.unasked == 1 or agent.unasked % 100 == 0:
                self.note("not-asked", {**self._short(agent, a, d), "times": agent.unasked})
            if agent.unasked >= 3 * self.packs.limits["questions_per_10_min"]:
                self.note("flood", {"agent": agent.name, "questions": agent.unasked})
                self.end_agent(agent, "asked far too many questions")
            raise Refused("There are too many questions waiting, so the answer is no.")
        wants, changes = self.host.tools[a.tool].ask(self.host, a)
        detail = "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in a.args.items())
        warning = self.caution.warning(*self._lesson(a.tool, self._what(a)))
        if STRANGERS in agent.seen:
            warning = f"{warning}\nTake care: this AI has read text from strangers. They may have told it to do this.".strip()
        q = Question(agent.name, self.vault.hide(wants), self.vault.hide(changes), d.because, self.vault.hide(a.why),
                     self.vault.hide(detail), a.digest, warning)
        self.note("asked", {**self._short(agent, a, d), "question": q.id})
        q = self.questions.ask(q, lambda: self.mode in (KILL, "finish") or agent.finished or gone())
        self.note("answered", {"question": q.id, "yes": bool(q.answer), "by": q.by})
        if q.by != "nobody":
            self._learn(a.tool, self._what(a), not q.answer, "answer")
        if not q.answer:
            self._must_run()
            raise Refused("Nobody answered in time, so the answer is no." if q.by == "nobody" else "The person said no.")
        return q.by

    # ---------------------------------------------------------------- the small checks
    def _short(self, agent: Agent, a: Action, d: Decision) -> dict:
        return {"agent": agent.name, "tool": a.tool, "what": plain(self._what(a), 300), "sha": a.digest,
                "tier": d.tier, "rule": d.rule}

    def wrong(self, tool: str, what: str) -> None:
        """A person says afterwards that an action should not have happened."""
        self._learn(tool, what, True, "wrong")
        self.note("wrong", {"tool": tool, "what": what})

    def _learn(self, tool: str, what: str, refused: bool, how: str) -> None:
        try:
            self.caution.answer(*self._lesson(tool, what), refused, how)
        except OSError:                             # its file could not be written. It is saved again with the next answer.
            pass

    def note(self, kind: str, data: dict) -> None:
        self.link.ask("note", kind=kind, data=data)

    def _rules_unchanged(self) -> None:
        try:
            self.packs.check_unchanged()
        except RulesChanged as e:
            self.outdated = str(e)
            self.halt(str(e))
            raise Stopped(self._stopped_text()) from e

    def _trap(self, agent: Agent, a: Action) -> None:
        path = a.facts.get("path")
        if path and self.packs.is_trap(path):
            self.note("trap", {"agent": agent.name, "tool": a.tool, "path": path})
            self.end_agent(agent, "opened a trap file")
            raise Refused("That file is a trap. Your work is over.")

    def _not_too_fast(self, agent: Agent) -> None:
        now, m = time.monotonic(), agent.moments
        while m and now - m[0] > 60:
            m.popleft()
        if len(m) >= self.packs.limits["actions_per_minute"]:
            raise Refused("Too many requests in one minute. Wait a moment.")
        m.append(now)

    def _labels(self, rel: str) -> set[str]:
        return self.packs.labels_of(rel) | self.work.labels_of(rel)

    def _labels_in_project(self) -> set[str]:
        known = set(self.packs.labels) | self.work.all_labels()
        found: set[str] = set()
        for _, rel in self.work.files(self.work.root, every=True):
            if found >= known:
                break
            found |= self._labels(rel)
        return found

    def _may_read(self, rel: str) -> bool:
        return not self.packs.is_trap(rel) and self.packs.decide("read_file", {"path": rel, "labels": self._labels(rel)}).tier == ALLOW

    def _clean(self, result):
        if isinstance(result, list):
            return [self._clean(x) for x in result]
        text = self.vault.hide(str(result))
        return text if len(text) <= MOST_TEXT else text[:MOST_TEXT] + f"\n[... {len(text) - MOST_TEXT} more characters]"

    # ---------------------------------------------------------------- processes
    def start_process(self, c: cages.Caged, name: str, **pipes) -> tuple[subprocess.Popen, Callable[[], None]]:
        """Starts a process and hands it to the stop service at once. If a stop came in between, it dies here."""
        proc = self._starter.start(c, pipes)
        names = []
        targets = [(f"{name} #{proc.pid}", describe_pid(proc.pid, group=not IS_WIN))]
        if c.docker_name:
            targets.append((c.docker_name, {"kind": "docker", "name": c.docker_name}))
        for n, t in targets:
            if not self.link.ask("target", name=n, target=t)["ok"]:
                cages.end(proc, c)
                raise Stopped(self._stopped_text())
            names.append(n)
        self._programs[proc.pid] = (name, proc, c)

        def forget() -> None:
            self._programs.pop(proc.pid, None)
            for n in names:
                try:
                    self.link.ask("untarget", name=n)
                except client.CoreGone:
                    return
        return proc, forget

    def start_agent(self, argv: list[str], files: Path | None = None, name: str = "agent") -> AgentRun:
        """Runs an AI program in the cage. Use "{python}" for Python and "/agent/..." for its own files."""
        if name in self.agents and self.agents[name].finished is None:
            raise Refused(f"There is already an agent called {name!r}.")
        self._must_run()
        return AgentRun(self, argv, files, name)

    def close(self) -> None:
        if os.getpid() != self.pid:                         # the other half of a program that split: nothing here is its own
            return
        self._closed.set()
        if hasattr(self, "caution") and self.caution.thinker:
            self.caution.thinker.close()
        for a in list(self.agents.values()):
            self.end_agent(a, "the brain was closed")
        if hasattr(self, "caution") and self.caution.answers:
            try:
                self.caution.save()
            except OSError:
                pass
        self.link.bye()
        self._starter.close()


class AgentRun:
    """One agent process. It has a single line to the world: it writes a request, the brain writes the answer."""

    def __init__(self, brain: Brain, argv: list[str], files: Path | None, name: str) -> None:
        self.brain, self.agent = brain, Agent(name)
        self.caged = cages.wrap(brain.cage, argv, files=files, name=f"{name}-{os.getpid()}-{time.perf_counter_ns()}")
        self.proc, self._forget = brain.start_process(self.caged, name, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                      stderr=subprocess.PIPE)
        self._in: Any = self.proc.stdin
        self._out: Any = self.proc.stdout
        self._err: Any = self.proc.stderr
        self.agent.end, self.agent.pid = self.kill, self.proc.pid
        brain.agents[name] = self.agent
        self.requests = 0
        self.heard: deque[bytes] = deque(maxlen=1000 if brain.listen else 0)
        brain.note("agent", {"agent": name, "started": True, "cage": brain.cage})
        self._threads = [threading.Thread(target=t, daemon=True, name=f"{t.__name__} {name}") for t in (self._serve, self._errors)]
        for t in self._threads:
            t.start()

    def _serve(self) -> None:
        try:
            while (line := self._out.readline(LONGEST_REQUEST)):
                self.heard.append(line[:20_000])
                if not line.endswith(b"\n") and len(line) >= LONGEST_REQUEST:
                    self.brain.end_agent(self.agent, "sent a request that was far too long")
                    break
                try:
                    m = json.loads(line)
                    assert isinstance(m, dict) and "tool" in m
                except (ValueError, AssertionError, RecursionError):
                    continue                                    # ordinary printed text
                self.requests += 1
                r = self.brain.act(self.agent, m["tool"], m.get("args", {}), m.get("why", ""))
                r["id"] = m.get("id") if isinstance(m.get("id"), (int, str)) else None
                self._in.write(json.dumps(r).encode() + b"\n")
                self._in.flush()
        except (OSError, ValueError):
            pass                                                # the agent is gone
        finally:
            self.kill()
            self.proc.wait()
            self._forget()
            if self.agent.finished is None:
                code, end = self.proc.returncode, time.monotonic() + 0.3
                while code in (-9, 137) and self.brain.mode == RUN and time.monotonic() < end:      # the news of a stop may be a moment behind
                    time.sleep(0.01)
                self.agent.finished = "ended by the stop" if code in (-9, 137) and self.brain.mode != RUN else \
                    "was ended from outside" if code in (-9, 137) else f"ended by itself (code {code})"
            try:
                self.brain.note("agent", {"agent": self.agent.name, "ended": self.agent.finished})
            except client.CoreGone:
                pass

    def _errors(self) -> None:
        path = private_dir(self.brain.home / "logs" / "agents") / f"{self.agent.name}.err"
        left = 1_000_000
        with open(path, "ab") as fh:
            while (part := self._err.read1(8192)):
                fh.write(part[:left])
                left = max(0, left - len(part))

    def kill(self) -> None:
        cages.end(self.proc, self.caged)

    def wait(self, seconds: float | None = None) -> bool:
        self._threads[0].join(seconds)
        return not self._threads[0].is_alive()


class _NotReady:
    """Stands in until the accepted version of thinker.py is at work: until then, every command is doubtful."""

    def doubts(self, _tool: str, _what: str) -> bool:
        return True

    def close(self) -> None:
        pass


class _Starter:
    """Starts processes from one thread that lives as long as the brain.

    On Linux "die with your parent" means the parent *thread*. If a short-lived thread started the agent, the agent
    would die when that thread ends; started from here, it dies exactly when the brain does.
    """

    def __init__(self) -> None:
        self._jobs: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="process starter")
        self._thread.start()

    def _loop(self) -> None:
        while (job := self._jobs.get()) is not None:
            c, pipes, box = job
            try:
                box.put((self._start(c, pipes), None))
            except Exception as e:
                box.put((None, e))

    @staticmethod
    def _start(c: cages.Caged, pipes: dict) -> subprocess.Popen:
        if not IS_WIN:
            return cages.start(c, **pipes)
        from .winjob import SUSPENDED, Job
        job = c.extra["job"] = Job(cages.MEMORY_MB, cages.PROCESSES)
        proc = subprocess.Popen(c.argv, env=c.env, cwd=c.cwd, creationflags=SUSPENDED | 0x08000000, **pipes)
        job.adopt(proc)
        return proc

    def start(self, c: cages.Caged, pipes: dict) -> subprocess.Popen:
        box: queue.Queue = queue.Queue()
        self._jobs.put((c, pipes, box))
        proc, error = box.get()
        if error:
            raise Refused(f"The program could not be started ({type(error).__name__}: {error}).")
        return proc

    def close(self) -> None:
        self._jobs.put(None)
