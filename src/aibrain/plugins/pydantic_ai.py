"""Pydantic AI.    agent = Agent(model, toolsets=[guard_tools([search, send_mail], look=["search"])])"""
from __future__ import annotations

import sys
from typing import Any

from pydantic_ai.toolsets import AbstractToolset, CombinedToolset, FunctionToolset, WrapperToolset

from ..guard import Guard
from . import Kinds


class GuardedToolset(WrapperToolset):
    kinds: Kinds
    check = False                                           # whether the names in the lists still have to be compared with the tools

    async def get_tools(self, ctx: Any) -> dict[str, Any]:
        tools = await super().get_tools(ctx)
        if self.check:
            self.check = False
            if wrong := self.kinds.unknown(tools):
                print(f"AI Brain: there is no tool called {wrong} right now. Is that a typing mistake in look, change or strangers?", file=sys.stderr)
        return tools

    async def call_tool(self, name: str, tool_args: dict[str, Any], ctx: Any, tool: Any) -> Any:
        return await self.kinds.guard.acall(self.kinds.plug(name), tool_args, lambda: self.wrapped.call_tool(name, tool_args, ctx, tool), "text")


def guard_tools(tools, guard: Guard | None = None, **kinds) -> GuardedToolset:
    """Takes functions, one toolset, or a list of both."""
    several = [tools] if isinstance(tools, AbstractToolset) else list(tools)
    functions = [t for t in several if not isinstance(t, AbstractToolset)]
    sets = [t for t in several if isinstance(t, AbstractToolset)] + ([FunctionToolset(functions)] if functions else [])
    k = Kinds(guard, **kinds)
    known = all(isinstance(s, FunctionToolset) for s in sets)       # for other sets the names are only known while it runs
    if known:
        k.missing(n for s in sets if isinstance(s, FunctionToolset) for n in s.tools)
    new = GuardedToolset(sets[0] if len(sets) == 1 else CombinedToolset(sets))
    new.kinds, new.check = k, not known
    return new
