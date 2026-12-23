"""Pydantic AI.    agent = Agent(model, toolsets=[guard_tools([search, send_mail], look=["search"])])"""
from __future__ import annotations

from typing import Any

from pydantic_ai.toolsets import AbstractToolset, CombinedToolset, FunctionToolset, WrapperToolset

from ..guard import Guard
from . import Kinds


class GuardedToolset(WrapperToolset):
    kinds: Kinds

    async def call_tool(self, name: str, tool_args: dict[str, Any], ctx: Any, tool: Any) -> Any:
        return await self.kinds.guard.acall(self.kinds.plug(name), tool_args, lambda: self.wrapped.call_tool(name, tool_args, ctx, tool), "text")


def guard_tools(tools, guard: Guard | None = None, **kinds) -> GuardedToolset:
    """Takes functions, one toolset, or a list of both."""
    several = [tools] if isinstance(tools, AbstractToolset) else list(tools)
    functions = [t for t in several if not isinstance(t, AbstractToolset)]
    sets = [t for t in several if isinstance(t, AbstractToolset)] + ([FunctionToolset(functions)] if functions else [])
    k = Kinds(guard, **kinds)
    if all(isinstance(s, FunctionToolset) for s in sets):   # for other sets the names are only known while it runs
        k.missing(n for s in sets if isinstance(s, FunctionToolset) for n in s.tools)
    new = GuardedToolset(sets[0] if len(sets) == 1 else CombinedToolset(sets))
    new.kinds = k
    return new
