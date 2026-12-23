"""Plug-ins for agent frameworks. Each has one function that takes the framework's tools and gives them back guarded:

    from aibrain.plugins.langgraph import guard_tools
    tools = guard_tools(tools, look=["search"])         # the one new line

Tools named in `look` only look something up and need no question. Those in `change` change something. All others count as
"send": a person is asked before each call. Name in `strangers` the tools that bring in text others wrote (web, mail).
Needs "aibrain init" and "aibrain start" once on this computer. docs/PLUGINS.md says what this does and does not protect.
"""
from __future__ import annotations

import os
from collections.abc import Iterable

from ..guard import Guard

_shared: list[Guard] = []                                   # one program needs only one connection and one panel


def _here(**here) -> Guard:
    if here:
        return Guard.here(**here)
    if not _shared or _shared[0].brain.pid != os.getpid():
        _shared[:] = [Guard.here()]
    return _shared[0]


class Kinds:
    """What the programmer said about the tools."""

    def __init__(self, guard: Guard | None, look: Iterable[str] = (), change: Iterable[str] = (), strangers: Iterable[str] = (), **here) -> None:
        for given in (look, change, strangers):
            if isinstance(given, str):
                raise TypeError("look, change and strangers are lists of names")
        self.look, self.change, self.strangers = set(look), set(change), set(strangers)
        self.guard = guard or _here(**here)

    def plug(self, name: str) -> str:
        """Tools with a name that the brain cannot use get a cleaned one."""
        clean = "".join(c if c.isascii() and (c.isalnum() or c in "_.-") else "_" for c in name)[:64]
        clean = clean if clean[:1].isalpha() or clean[:1] == "_" else f"t_{clean}"[:64]
        if clean in ("read_file", "list_dir", "search", "write_file", "edit_file", "delete_file", "run", "get", "ask_model", "remember", "recall", "report_broken"):
            clean = f"my_{clean}"                           # the brain has a tool of its own with this name
        self.guard.plug(clean, "look" if name in self.look else "change" if name in self.change else "send", name in self.strangers)
        return clean

    def unknown(self, names: Iterable[str]) -> str:
        return ", ".join(sorted((self.look | self.change | self.strangers) - set(names)))

    def missing(self, names: Iterable[str]) -> None:
        """A typing mistake in a list must not go unnoticed: the programmer would believe that a rule is there."""
        if wrong := self.unknown(names):
            raise ValueError(f"There is no tool called {wrong}")
