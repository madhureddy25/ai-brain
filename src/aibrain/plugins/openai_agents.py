"""OpenAI Agents SDK.    agent = guard_agent(agent, look=["weather"])    then run it as before."""
from __future__ import annotations

import copy
import json
from typing import Any

from agents import Agent, FunctionTool, function_tool

from ..guard import Guard
from . import Kinds


def guard_agent(agent: Agent, guard: Guard | None = None, **kinds) -> Agent:
    """The agent with all its tools guarded. Agents it hands over to must be guarded as well, each with this function."""
    if agent.mcp_servers:
        raise ValueError("This agent uses MCP servers. The brain cannot guard those here, so take them out or add their tools as functions.")
    return agent.clone(tools=guard_tools(agent.tools, guard, **kinds))


def guard_tools(tools, guard: Guard | None = None, **kinds) -> list[Any]:
    made = [function_tool(t) if callable(t) and not hasattr(t, "name") else t for t in tools]
    for t in made:
        if not isinstance(t, FunctionTool):
            raise ValueError(f"The tool {getattr(t, 'name', t)!r} runs on the computers of the provider. The brain cannot control it, so take it out.")
    k = Kinds(guard, **kinds)
    k.missing(t.name for t in made)
    return [_guarded(t, k) for t in made]


def _guarded(t: FunctionTool, k: Kinds) -> FunctionTool:
    name, original = k.plug(t.name), t.on_invoke_tool

    async def invoke(ctx: Any, text: str) -> Any:
        try:
            args = json.loads(text) if text else {}
        except ValueError:
            args = {"unreadable": text}
        return await k.guard.acall(name, args if isinstance(args, dict) else {"value": args}, lambda: original(ctx, text), "text")
    new = copy.copy(t)
    new.on_invoke_tool = invoke
    return new
