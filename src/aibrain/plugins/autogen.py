"""AutoGen.    agent = AssistantAgent(name, model, tools=guard_tools([search, send_mail], look=["search"]))"""
from __future__ import annotations

import copy
from typing import Any

from autogen_core.tools import BaseTool, FunctionTool

from ..guard import Guard
from . import Kinds


def guard_tools(tools, guard: Guard | None = None, **kinds) -> list[BaseTool]:
    k = Kinds(guard, **kinds)
    made = [t if isinstance(t, BaseTool) else FunctionTool(t, description=(t.__doc__ or t.__name__).strip()) for t in tools]
    k.missing(t.name for t in made)
    return [_guarded(t, k) for t in made]


def _guarded(t: BaseTool, k: Kinds) -> BaseTool:
    name, cls = k.plug(t.name), type(t)

    async def run_json(_self, args: Any, cancellation_token: Any, call_id: str | None = None) -> Any:
        return await k.guard.acall(name, dict(args), lambda: t.run_json(args, cancellation_token, call_id), "text")
    new = copy.copy(t)
    new.__class__ = type(f"Guarded{cls.__name__}", (cls,), {"run_json": run_json, "return_value_as_string": lambda _self, v: v if isinstance(v, str) else t.return_value_as_string(v),
                                                           "__module__": __name__})
    return new
