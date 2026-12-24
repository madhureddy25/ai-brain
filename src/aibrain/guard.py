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
that runs code or commands belongs in the cage: use the brain's own tool "run" for that. And a tool counts as over when it
returns: if it leaves something running in the background, the brain does not know about that.
"""
from __future__ import annotations

import asyncio
import atexit
import contextvars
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
from .core import describe_pid
from .stopstate import KILL, RUN
from .tools import TOOLS
from .util import Refused, Stopped, canon, home_dir, sha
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
    if isinstance(v, (bytes, bytearray)):
        return f"<{len(v)} bytes, fingerprint {sha(bytes(v))[:16]}>"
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


def usable(name: str) -> str:
    """The name under which the brain knows a tool. Odd letters are replaced, and "search" becomes "my_search", because the brain
    has a tool of its own with that name."""
    clean = "".join(c if c.isascii() and (c.isalnum() or c in "_.-") else "_" for c in name)[:64]
    clean = clean if clean[:1].isalpha() or clean[:1] == "_" else f"t_{clean}"[:64]
    return f"my_{clean}" if clean in TOOLS else clean


def _over(x: Any) -> Any:
    """Hands on what a tool gave back, unless its work has not even begun: then the permit would be closed before the work."""
    if inspect.isawaitable(x) or inspect.isgenerator(x) or inspect.isasyncgen(x):
        if inspect.iscoroutine(x) or inspect.isgenerator(x):
            x.close()
        raise TypeError("This tool gives back work that is not done yet (a generator or something to wait for), so the brain could not stop it. "
                        "Let it do the work and return the result, or guard the async function itself.")
    return x


async def _aside(work: Callable[[Callable[[], bool]], Any], unwanted: Callable[[Any], None] = lambda _: None) -> Any:
    """Runs `work` in a thread of its own: a question may wait for minutes and must not hold up anything else. `work` gets a
    function that says whether everybody has stopped waiting. A result that comes too late goes to `unwanted`."""
    loop, context = asyncio.get_running_loop(), contextvars.copy_context()
    back: asyncio.Future = loop.create_future()

    def tell(result: Any, error: BaseException | None) -> None:
        if back.done():
            if error is None:
                unwanted(result)
        elif error is not None:
            back.set_exception(error)
        else:
            back.set_result(result)

    def go() -> None:
        result, error = None, None
        try:
            result = work(back.cancelled)
        except BaseException as e:
            error = e
        try:
            loop.call_soon_threadsafe(tell, result, error)
        except RuntimeError:                                # the loop has ended in the meantime
            if error is None:
                unwanted(result)
    threading.Thread(target=context.run, args=(go,), name="guard").start()
    try:
        return await back
    except asyncio.CancelledError:
        if back.done() and not back.cancelled() and back.exception() is None:      # it came in the very same moment
            unwanted(back.result())
        raise


class Guard:
    def __init__(self, brain: Brain, agent: str = "agent") -> None:
        self.brain, self.agent = brain, Agent(agent)
        self.panel: Any = None
        self._folder: str | None = None                     # an empty one that we made, to be removed at the end
        self._watched = False                               # a stop ends this whole program, see _end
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
        made = None if project else tempfile.mkdtemp(prefix="aibrain-guard-")
        b = Brain(where, Path(project or made or "."), where / "packs", cage="off", purpose=purpose, purpose_confirmed=purpose_confirmed,
                  name=f"{Path((sys.argv or [''])[0]).stem or 'program'} {os.getpid()}", vault=Vault.from_env(secrets or []))
        g = cls(b, agent)
        g._folder = made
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
        if self._folder:
            try:
                os.rmdir(self._folder)                      # only if it is still empty
            except OSError:
                pass

    # ---------------------------------------------------------------- guarding a function
    def tool(self, fn: Callable | None = None, *, kind: str = "send", strangers: bool = False, name: str | None = None,
             describe: Callable[[dict], str] | None = None, refusal: str = "raise", cancel: bool = False) -> Any:
        """kind: "look" (only looks something up), "change" (changes something) or "send" (sends something out, or cannot be
        undone; also for everything you are not sure about). strangers: it brings in text that others wrote, such as web pages
        or mails. refusal: "raise" an error, or give the reason back as "text", which is what an AI can work with."""
        if fn is None:
            return functools.partial(self.tool, kind=kind, strangers=strangers, name=name, describe=describe, refusal=refusal, cancel=cancel)
        if inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn):
            raise TypeError("A function with yield cannot be guarded: its work goes on after it has returned. Collect the results and return a list.")
        called = name if name is not None else usable(fn.__name__)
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
    def _begin(self, name: str, args: dict, gone: Callable[[], bool] = lambda: False, rest: float = 0.0) -> Permit:
        try:
            plain = as_plain(args)
            if len(canon(plain)) > MOST:
                raise Refused("The arguments are too long.")
            return self.brain.begin(self.agent, name, plain, gone=gone, rest=rest)
        except client.CoreGone as e:
            self.brain._lost_core(str(e))
            raise Stopped(self.brain._stopped_text()) from e
        except Refused as e:
            raise type(e)(self.brain.vault.hide(str(e))) from e
        except Exception as e:
            raise Refused(f"This request could not be handled ({type(e).__name__}), so nothing was done.") from e

    async def permit(self, name: str, args: dict) -> Permit:
        """If the program stops waiting, the question to the person disappears, and a permit that comes too late is given back."""
        return await _aside(lambda gone: self._begin(name, args, gone), lambda p: self._end(p, "cancelled before it began"))

    def _end(self, p: Permit, outcome: str, over: bool = True) -> None:
        """`over` is False if a tool was cancelled and nobody can tell whether it left a thread at work. Then the stop service is
        told to end this whole program at the next stop."""
        try:
            if not over and not self._watch_all():
                return                                      # a stop is under way: it waits for this permit, then ends the program
            self.brain.end(p, outcome)
        except client.CoreGone as e:
            self.brain._lost_core(str(e))

    def _watch_all(self) -> bool:
        if not self._watched and self.brain.own_process:
            self._watched = self.brain.link.ask("target", name=f"{self.brain.name} (a cancelled tool may still be at work)", target=describe_pid(os.getpid()))["ok"]
        return self._watched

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

    def call(self, name: str, args: dict, work: Callable[[], Any], refusal: str = "raise", gone: Callable[[], bool] = lambda: False) -> Any:
        """For an ordinary function."""
        try:
            p = self._begin(name, args, gone)
        except Refused as e:
            return self._no(e, refusal)
        outcome = "ok"
        try:
            return self._hide(_over(work()))
        except BaseException as e:                          # the program's own errors stay what they are
            outcome = f"failed: {type(e).__name__}"
            raise
        finally:
            self._end(p, outcome)

    async def call_aside(self, name: str, args: dict, work: Callable[[], Any], refusal: str = "raise") -> Any:
        """For an ordinary function that async code calls. The permit stays open until its thread is really done, also if the
        program stops waiting for it."""
        return await _aside(lambda gone: self.call(name, args, work, refusal, gone))

    async def acall(self, name: str, args: dict, work: Callable[[], Any], refusal: str = "raise", cancel: bool = False) -> Any:
        """For an async function."""
        try:
            p = await self.permit(name, args)
        except Refused as e:
            return self._no(e, refusal)
        task, outcome, over, closed = None, "ok", True, False
        try:
            task = asyncio.ensure_future(work())
            if cancel:
                with self._lock:
                    self._running[task] = asyncio.get_running_loop()
                if self.brain.mode == KILL:                 # the stop came between the permit and this line
                    task.cancel()
            return self._hide(_over(await task))
        except asyncio.CancelledError:                      # by the stop, or by the program itself, for example after a time limit
            outcome, over = "cancelled", cancel
            if cancel and self.brain.mode == KILL:
                raise Stopped(self.brain._stopped_text()) from None
            raise
        except GeneratorExit:                               # the loop was closed in the middle, so nothing more can be waited for
            self._end(p, "cut off", False)
            closed = True
            raise
        except BaseException as e:
            outcome = f"failed: {type(e).__name__}"
            raise
        finally:
            if task is not None:
                with self._lock:
                    self._running.pop(task, None)
            if not closed:
                await _aside(lambda _: self._end(p, outcome, over))

    def _cancel_all(self) -> None:
        with self._lock:
            now = list(self._running.items())
        for task, loop in now:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:                            # that loop has already ended
                pass
