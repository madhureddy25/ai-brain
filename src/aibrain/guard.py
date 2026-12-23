"""The brain for a program that already exists: guard its tools, and every call needs a permit.

    from aibrain.guard import Guard
    guard = Guard.here()                    # once in your program. Needs "aibrain init" and "aibrain start" before

    @guard.tool(kind="look")                # only looks something up: no question
    def weather(city): ...

    @guard.tool                             # anything else: a person is asked first
    def send_mail(to, text): ...

The call is checked against the signed rules, written to the log, and only then carried out. After a STOP no guarded tool
starts. One that is still busy gets half a second to end; after that it is ended together with its program, because that
is what "kill now" means. Two ways to avoid that: "finish, then stop", which gives it time, or cancel=True for an async
tool that really stops when it is cancelled. (Many do not: whatever they started in a thread goes on.)

What this does not do: there is no cage. The brain controls the tools you guard, not other code in your program. A tool
that runs code or commands belongs in the cage: use the brain's own tool "run" for that.
"""
from __future__ import annotations

import asyncio
import atexit
import dataclasses
import functools
import inspect
import math
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable

from . import client
from .brain import Agent, Brain, Permit
from .stopstate import RUN
from .util import Refused, Stopped, canon, home_dir
from .vault import Vault

MOST = 2_000_000


def as_plain(v: Any, depth: int = 0) -> Any:
    """What a person and the rules can read of an argument. Anything that is not text or numbers is named, not shown."""
    if v is None or isinstance(v, (bool, int)):
        return v
    if isinstance(v, str):
        return v.encode("utf-8", "replace").decode("utf-8")
    if isinstance(v, float):
        return v if math.isfinite(v) else str(v)
    if depth < 20:
        if isinstance(v, dict):
            return {as_plain(str(k)): as_plain(x, depth + 1) for k, x in v.items()}
        if isinstance(v, (list, tuple, set, frozenset)):
            return [as_plain(x, depth + 1) for x in v]
        if hasattr(v, "model_dump"):
            return as_plain(v.model_dump(), depth + 1)
        if dataclasses.is_dataclass(v) and not isinstance(v, type):
            return as_plain({f.name: getattr(v, f.name) for f in dataclasses.fields(v)}, depth + 1)
    return f"<{type(v).__name__}>"


class Guard:
    def __init__(self, brain: Brain, agent: str = "agent") -> None:
        self.brain, self.agent = brain, Agent(agent)
        self.panel: Any = None
        brain.agents[agent] = self.agent
        self._running: dict[asyncio.Future, asyncio.AbstractEventLoop] = {}
        self._lock = threading.Lock()
        brain.on_stop.append(self._cancel_all)

    @classmethod
    def here(cls, agent: str = "agent", home=None, project=None, secrets: list[str] | None = None, purpose: str = "", purpose_confirmed: bool = False,
             panel: bool = True) -> Guard:
        """Connects this program to the stop service of this computer. `secrets`: names of environment variables whose
        values must never reach the AI."""
        where = home_dir(home)
        b = Brain(where, Path(project or tempfile.mkdtemp(prefix="aibrain-guard-")), where / "packs", cage="off", purpose=purpose, purpose_confirmed=purpose_confirmed,
                  name=f"{Path(sys.argv[0]).stem or 'program'} {os.getpid()}", vault=Vault.from_env(secrets or []))
        g = cls(b, agent)
        atexit.register(g.close)
        if panel:
            from .server import Panel
            g.panel = Panel(b, 0, main=False)
            print(f"AI Brain: questions and STOP at {g.panel.url}", file=sys.stderr)
        if b.mode != RUN:
            print(f"AI Brain: it is stopped ({b.link.why or client.once(where, 'status')['why']}). Start it with: aibrain start", file=sys.stderr)
        return g

    def close(self) -> None:
        if self.panel:
            self.panel.close()
            self.panel = None
        self.brain.close()

    # ---------------------------------------------------------------- guarding a function
    def tool(self, fn: Callable | None = None, *, kind: str = "send", strangers: bool = False, name: str | None = None,
             describe: Callable[[dict], str] | None = None, refusal: str = "raise", cancel: bool = False) -> Any:
        """kind: "look" (only looks something up), "change" (changes something) or "send" (sends something out, or cannot be
        undone; also for everything you are not sure about). strangers: it brings in text that others wrote, such as web pages
        or mails. refusal: "raise" an error, or give the reason back as "text", which is what an AI can work with."""
        if fn is None:
            return functools.partial(self.tool, kind=kind, strangers=strangers, name=name, describe=describe, refusal=refusal, cancel=cancel)
        called = name if name is not None else fn.__name__
        self.plug(called, kind, strangers, describe)
        work = fn

        def named(a: tuple, k: dict) -> dict:
            got = inspect.signature(work).bind(*a, **k)
            out = dict(got.arguments)
            for p in inspect.signature(work).parameters.values():
                if p.kind is p.VAR_KEYWORD:
                    out.update(out.pop(p.name, {}))
            return out
        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def later(*a, **k):
                return await self.acall(called, named(a, k), lambda: work(*a, **k), refusal, cancel)
            return later

        @functools.wraps(fn)
        def now(*a, **k):
            return self.call(called, named(a, k), lambda: work(*a, **k), refusal)
        return now

    def plug(self, name: str, kind: str = "send", strangers: bool = False, describe: Callable[[dict], str] | None = None) -> None:
        old = self.brain.host.tools.get(name)
        if old and old.plugged and (old.plugged, old.strangers) != (kind, strangers):
            raise ValueError(f"There is already a tool {name!r} of another kind.")
        self.brain.host.plug(name, kind, strangers, describe)

    # ---------------------------------------------------------------- one call
    def _begin(self, name: str, args: dict) -> Permit:
        try:
            plain = as_plain(args)
            if len(canon(plain)) > MOST:
                raise Refused("The arguments are too long.")
            return self.brain.begin(self.agent, name, plain)
        except client.CoreGone as e:
            self.brain._lost_core(str(e))
            raise Stopped(self.brain._stopped_text()) from e
        except Refused as e:
            raise type(e)(self.brain.vault.hide(str(e))) from e
        except Exception as e:
            raise Refused(f"This request could not be handled ({type(e).__name__}), so nothing was done.") from e

    def _end(self, p: Permit, outcome: str) -> None:
        try:
            self.brain.end(p, outcome)
        except client.CoreGone as e:
            self.brain._lost_core(str(e))

    def _hide(self, x: Any) -> Any:
        """Keys never go back to the AI. Results that are not text, lists or numbers are handed on as they are."""
        if isinstance(x, str):
            return self.brain.vault.hide(x)
        if type(x) is dict:
            return {k: self._hide(v) for k, v in x.items()}
        return type(x)(self._hide(v) for v in x) if type(x) in (list, tuple) else x

    def _no(self, e: Refused, refusal: str) -> str:
        """A single no is something an AI can work with, so it may come back as text. A stop ends the run: always an error."""
        if refusal == "text" and not isinstance(e, Stopped):
            return f"Refused by the AI Brain: {e}"
        raise e

    def call(self, name: str, args: dict, work: Callable[[], Any], refusal: str = "raise") -> Any:
        try:
            p = self._begin(name, args)
        except Refused as e:
            return self._no(e, refusal)
        outcome = "ok"
        try:
            return self._hide(work())
        except BaseException as e:                          # the program's own errors stay what they are
            outcome = f"failed: {type(e).__name__}"
            raise
        finally:
            self._end(p, outcome)

    async def acall(self, name: str, args: dict, work: Callable[[], Any], refusal: str = "raise", cancel: bool = False) -> Any:
        try:
            p = await asyncio.to_thread(self._begin, name, args)
        except Refused as e:
            return self._no(e, refusal)
        task, outcome = asyncio.ensure_future(work()), "ok"
        if cancel:
            with self._lock:
                self._running[task] = asyncio.get_running_loop()
        try:
            if cancel and self.brain.mode == "kill":                # the stop came between the permit and this line
                task.cancel()
            return self._hide(await task)
        except asyncio.CancelledError:
            outcome = "cancelled"
            if self.brain.mode == "kill":
                raise Stopped(self.brain._stopped_text()) from None
            raise
        except BaseException as e:
            outcome = f"failed: {type(e).__name__}"
            raise
        finally:
            with self._lock:
                self._running.pop(task, None)
            await asyncio.shield(asyncio.to_thread(self._end, p, outcome))

    def _cancel_all(self) -> None:
        with self._lock:
            now = list(self._running.items())
        for task, loop in now:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:                            # that loop has already ended
                pass
