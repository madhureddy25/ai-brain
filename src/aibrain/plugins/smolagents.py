"""smolagents.    agent = ToolCallingAgent(tools=guard_tools([search, send_mail], look=["search"]), model=model)

Use ToolCallingAgent. A CodeAgent writes and runs Python by itself: the brain guards the tools it calls, but not that code.
"""
from __future__ import annotations

import copy
import functools
from typing import Any

from smolagents import Tool
from smolagents import tool as make_tool

from ..guard import Guard
from . import Kinds


def guard_tools(tools, guard: Guard | None = None, **kinds) -> list[Tool]:
    k = Kinds(guard, **kinds)
    made = [t if isinstance(t, Tool) else make_tool(t) for t in tools]
    k.missing(t.name for t in made)
    return [_guarded(t, k) for t in made]


def _guarded(t: Tool, k: Kinds) -> Tool:
    name, work = k.plug(t.name), t.forward
    order = list(t.inputs)

    @functools.wraps(work)
    def forward(*a: Any, **kw: Any) -> Any:
        return k.guard.call(name, {**dict(zip(order, a, strict=False)), **kw}, lambda: work(*a, **kw), "text")
    new = copy.copy(t)
    new.forward = forward
    return new
