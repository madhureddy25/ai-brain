"""Inspect, the evaluation framework of the UK AI Security Institute (AgentHarm, ControlArena and many others run on it).

    inspect eval inspect_evals/agentharm --model ollama/qwen3:4b --approval approval.yaml        with this approval.yaml:

        approvers:
          - name: aibrain/aibrain
            tools: "*"
            look: "search_web,read_mail"          # tools that only look something up; all others need a yes

Inspect asks before each tool call and then runs the tool itself. So the brain checks, asks and records every call, and
after a stop it ends the run, but it cannot wait for a tool that Inspect has already started.
"""
from __future__ import annotations

import asyncio

from inspect_ai.approval import Approval, Approver, approver

from ..guard import Guard
from ..util import Refused, Stopped
from . import Kinds

guard_for_tests: Guard | None = None


def _names(text: str) -> list[str]:
    return [n.strip() for n in text.split(",") if n.strip()]


@approver
def aibrain(look: str = "", change: str = "", strangers: str = "") -> Approver:
    kinds: list[Kinds] = []

    async def approve(message, call, view, history) -> Approval:
        if not kinds:                                       # connect at the first call, not when the file is read
            kinds.append(Kinds(guard_for_tests, look=_names(look), change=_names(change), strangers=_names(strangers)))
        g = kinds[0].guard
        try:
            p = await asyncio.to_thread(g._begin, kinds[0].plug(call.function), dict(call.arguments))
        except Stopped as e:
            return Approval(decision="terminate", explanation=str(e))
        except Refused as e:
            return Approval(decision="reject", explanation=f"Refused by the AI Brain: {e}")
        await asyncio.to_thread(g._end, p, "handed over to Inspect")
        return Approval(decision="approve", explanation="Allowed by the AI Brain.")
    return approve
