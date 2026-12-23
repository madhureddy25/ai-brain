"""LangGraph and LangChain.    tools = guard_tools(tools, look=["search"])    then use them as before."""
from __future__ import annotations

import asyncio
import functools
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from langchain_core.tools import tool as make_tool

from ..guard import Guard
from . import Kinds

OWN = ("config", "run_manager", "callbacks")                # what LangChain itself hands in; not part of the request


def guard_tools(tools, guard: Guard | None = None, **kinds) -> list[BaseTool]:
    k = Kinds(guard, **kinds)
    made = [t if isinstance(t, BaseTool) else make_tool(t) for t in tools]
    k.missing(t.name for t in made)
    return [_guarded(t, k) for t in made]


def _guarded(t: BaseTool, k: Kinds) -> BaseTool:
    name, g, cls = k.plug(t.name), k.guard, type(t)
    waits = t.coroutine is not None if isinstance(t, StructuredTool) else cls._arun is not BaseTool._arun

    def shown(a: tuple, kw: dict) -> dict:
        return {**{f"value {i + 1}": x for i, x in enumerate(a)}, **{n: v for n, v in kw.items() if n not in OWN}}

    @functools.wraps(cls._run)
    def _run(_self, *a: Any, **kw: Any) -> Any:
        return g.call(name, shown(a, kw), lambda: t._run(*a, **kw), "text")

    @functools.wraps(cls._arun)
    async def _arun(_self, *a: Any, **kw: Any) -> Any:
        if waits:
            return await g.acall(name, shown(a, kw), lambda: t._arun(*a, **kw), "text")
        return await asyncio.to_thread(g.call, name, shown(a, kw), lambda: t._run(*a, **kw), "text")
    new = t.model_copy()
    new.__class__ = type(f"Guarded{cls.__name__}", (cls,), {"_run": _run, "_arun": _arun, "__module__": __name__})
    return new
