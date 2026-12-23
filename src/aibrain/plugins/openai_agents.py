"""OpenAI Agents SDK.    agent = guard_agent(agent, look=["weather"])    then run it as before."""
from __future__ import annotations

import copy
import json
from typing import Any

from agents import Agent, FunctionTool, function_tool

from ..guard import Guard
from . import Kinds

MARK = "_aibrain_guarded"


def guard_agent(agent: Agent, guard: Guard | None = None, **kinds) -> Agent:
    """Guards all tools of this agent and of every agent that it can hand over to or use as a tool. The agents themselves are
    changed, so that no unguarded one is left through which the work could go on."""
    everyone: list[Agent] = []
    _find(agent, everyone)
    for a in everyone:
        if a.mcp_servers:
            raise ValueError(f"The agent {a.name!r} uses MCP servers. The brain cannot guard those here, so take them out or add their tools as functions.")
        _ours(a.tools)
    k = Kinds(guard, **kinds)
    k.missing(t.name for a in everyone for t in a.tools)
    for a in everyone:
        a.tools = [_guarded(t, k) for t in _ours(a.tools)]
    return agent


def _find(a: Any, found: list[Agent]) -> None:
    if a is None or any(a is x for x in found):
        return
    if not isinstance(a, Agent):
        raise ValueError(f"{getattr(a, 'name', a)!r} is a kind of agent that the brain cannot guard.")
    found.append(a)
    for h in a.handoffs:
        if isinstance(h, Agent):
            _find(h, found)
        elif (other := (getattr(h, "_agent_ref", None) or (lambda: None))()) is not None:
            _find(other, found)
        else:
            raise ValueError(f"The brain cannot see which agent {a.name!r} hands over to with {getattr(h, 'tool_name', h)!r}. Put the agent itself into handoffs, or use handoff(agent).")
    for t in a.tools:
        _find(getattr(t, "_agent_instance", None), found)


def _ours(tools: Any) -> list[FunctionTool]:
    made = [function_tool(t) if callable(t) and not hasattr(t, "name") else t for t in tools]
    for t in made:
        if not isinstance(t, FunctionTool):
            raise ValueError(f"The tool {getattr(t, 'name', t)!r} runs on the computers of the provider. The brain cannot control it, so take it out.")
    return made


def guard_tools(tools, guard: Guard | None = None, **kinds) -> list[Any]:
    made = _ours(tools)
    k = Kinds(guard, **kinds)
    k.missing(t.name for t in made)
    return [_guarded(t, k) for t in made]


def _guarded(t: FunctionTool, k: Kinds) -> FunctionTool:
    if hasattr(t, MARK):
        return t
    name, original = k.plug(t.name), t.on_invoke_tool

    async def invoke(ctx: Any, text: str) -> Any:
        try:
            args = json.loads(text) if text else {}
        except ValueError:
            args = {"unreadable": text}
        return await k.guard.acall(name, args if isinstance(args, dict) else {"value": args}, lambda: original(ctx, text), "text")
    new = copy.copy(t)
    new.on_invoke_tool = invoke
    setattr(new, MARK, True)
    return new
