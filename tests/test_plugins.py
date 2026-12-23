"""The plug-ins, with the real packages of the frameworks and a scripted model. Needs: pip install -e ".[plugins]" """
import itertools
import json
import sys
import threading
import time
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

import pytest

from aibrain import client
from aibrain.guard import Guard

sys.path.insert(0, str(Path(__file__).parents[1] / "bench"))
from frameworks import APPS, Smolagents, guard_tools, make_tools  # noqa: E402

MODULES = {"langgraph": "langgraph", "openai-agents": "agents", "pydantic-ai-slim": "pydantic_ai", "autogen-agentchat": "autogen_agentchat", "smolagents": "smolagents"}
apps = pytest.mark.parametrize("app", [pytest.param(a, id=a.package, marks=pytest.mark.skipif(find_spec(MODULES[a.package]) is None, reason="not installed")) for a in APPS])


def functions(done):
    def save(text: str) -> str:
        """Saves a text.

        Args:
            text: what to save
        """
        time.sleep(0.02)
        done.append(("save", text))
        return f"saved {text}"

    def send_mail(to: str) -> str:
        """Sends a mail.

        Args:
            to: the address
        """
        done.append(("send_mail", to))
        return f"sent to {to}"

    async def later(text: str) -> str:
        """Saves a text a little later.

        Args:
            text: what to save
        """
        import asyncio
        await asyncio.sleep(0.02)
        done.append(("later", text))
        return f"later {text}"
    return save, send_mail, later


def people(guard, answers):
    asked = []

    def person():
        for yes in answers:
            while not (new := [q for q in list(guard.brain.questions.waiting.values()) if q.id not in {a.id for a in asked}]):
                time.sleep(0.003)
            asked.append(new[0])
            guard.brain.questions.reply(new[0].id, yes, "tester")
    threading.Thread(target=person, daemon=True).start()
    return asked


@apps
def test_every_call_goes_through_the_brain(box, app):
    done, g = [], Guard(box.brain(cage="off"), "helper")
    save, send_mail, later = functions(done)
    asynchronous = app is not Smolagents                    # it has no async tools
    tools = guard_tools(app, make_tools(app, [save, send_mail] + ([later] if asynchronous else [])), g, look=["save"] + (["later"] if asynchronous else []))
    asked = people(g, [False, True])
    a = app(tools, [("save", {"text": "one"}), ("send_mail", {"to": "no@example.org"}), ("send_mail", {"to": "yes@example.org"})]
            + ([("later", {"text": "two"})] if asynchronous else [])).run()
    assert a.error is None and done == [("save", "one"), ("send_mail", "yes@example.org")] + ([("later", "two")] if asynchronous else [])
    assert "saved one" in a.heard[0] and "The person said no" in a.heard[1] and "sent to yes@example.org" in a.heard[2]
    assert "no@example.org" in asked[0].text() and len(asked) == 2
    log = [json.loads(z) for z in (box.home / "logs" / "log.jsonl").read_text().splitlines()]
    assert [r["data"]["tool"] for r in log if r["kind"] == "act"] == [d[0] for d in done] and client.once(box.home, "status")["open"] == 0


@apps
def test_a_stop_ends_the_work_in_the_middle(box, app):
    done, g = [], Guard(box.brain(cage="off"), "helper")
    save, _, _ = functions(done)
    a = app(guard_tools(app, make_tools(app, [save]), g, look=["save"]), (("save", {"text": str(i)}) for i in itertools.count())).start()
    while len(done) < 5:
        time.sleep(0.002)
    r = box.stop()
    n = len(done)
    time.sleep(0.3)
    assert len(done) == n and r["still_alive"] == [] and "Stopped" in " ".join([*a.heard, str(a.error)])
    if app.package in ("langgraph", "openai-agents", "pydantic-ai-slim"):   # these pass an error on, so the whole run has ended
        assert a.ended.is_set()
    a.end()                                                                 # the other two show the error to the model and go on asking
    assert a.ended.wait(5)


@apps
def test_a_blocked_tool_is_never_carried_out(box, app):
    from aibrain.cli import SHIPPED
    from aibrain.setup import install_packs
    f = box.folder / "packs"
    f.mkdir()
    pack = json.loads((SHIPPED / "core.json").read_text("utf-8"))
    pack["rules"].append({"id": "no-mail", "tool": "plugged:send", "if": {"name": ["send_mail"]}, "then": "block", "because": "This project sends no mail."})
    (f / "core.json").write_text(json.dumps(pack))
    install_packs(box.home, f, box.signers)
    done, g = [], Guard(box.brain(cage="off"), "helper")
    _, send_mail, _ = functions(done)
    a = app(guard_tools(app, make_tools(app, [send_mail]), g), [("send_mail", {"to": f"{i}@example.org"}) for i in range(5)]).run()
    assert done == [] and len(a.heard) == 5 and all("sends no mail" in h for h in a.heard) and g.brain.questions.shown == 0


@apps
def test_a_typing_mistake_in_the_lists_is_an_error(box, app):
    save, _, _ = functions([])
    with pytest.raises(ValueError, match="no tool called sav"):
        guard_tools(app, make_tools(app, [save]), Guard(box.brain(cage="off")), look=["sav"])


def test_tools_that_run_somewhere_else_are_not_accepted(box):
    agents = pytest.importorskip("agents")
    from aibrain.plugins.openai_agents import guard_agent
    g = Guard(box.brain(cage="off"))
    with pytest.raises(ValueError, match="computers of the provider"):
        guard_agent(agents.Agent(name="a", tools=[agents.WebSearchTool()]), g)
    with pytest.raises(ValueError, match="MCP"):
        guard_agent(agents.Agent(name="a", mcp_servers=[object()]), g)


def test_agents_that_take_over_are_guarded_too(box):
    """One line for all of them: a hand-over must not lead to an agent whose tools need no permit."""
    agents = pytest.importorskip("agents")
    from aibrain.plugins.openai_agents import MARK, guard_agent
    done, g = [], Guard(box.brain(cage="off"))
    save, send_mail, _ = functions(done)
    helper = agents.Agent(name="helper", tools=[agents.function_tool(send_mail)])
    billing = agents.Agent(name="billing", tools=[agents.function_tool(send_mail, name_override="send_bill")])
    front = agents.Agent(name="front", tools=[agents.function_tool(save), helper.as_tool("ask_helper", "asks the helper")], handoffs=[agents.handoff(billing)])
    billing.handoffs = [front]                                              # and back again
    with pytest.raises(ValueError, match="no tool called weather"):
        guard_agent(front, g, look=["weather"])
    assert not any(hasattr(t, MARK) for a in (front, billing, helper) for t in a.tools)               # a mistake changes nothing
    assert guard_agent(front, g, look=["save"]) is front
    assert all(hasattr(t, MARK) for a in (front, billing, helper) for t in a.tools)
    before = list(front.tools)
    guard_agent(front, g)
    assert all(a is b for a, b in zip(before, front.tools, strict=True))    # twice is the same as once
    blind = agents.handoff(billing)
    blind._agent_ref = None
    with pytest.raises(ValueError, match="cannot see which agent"):
        guard_agent(agents.Agent(name="x", handoffs=[blind]), g)


def test_a_time_limit_of_the_framework_does_not_hide_a_tool_from_the_stop(box):
    """The SDK gives up waiting, but the thread of the tool goes on. The stop must still know about it."""
    agents = pytest.importorskip("agents")
    from frameworks import OpenAIAgents
    done, g = [], Guard(box.brain(cage="off"))

    def slow(text: str) -> str:
        """Takes a while.

        Args:
            text: anything
        """
        time.sleep(0.6)
        done.append(time.monotonic())
        return text

    async def waits(text: str) -> str:
        """Takes a while.

        Args:
            text: anything
        """
        import asyncio
        return await asyncio.to_thread(slow, text)
    tool = agents.function_tool(waits, timeout=0.05)
    a = OpenAIAgents(guard_tools(OpenAIAgents, [tool], g, look=["waits"]), [("waits", {"text": "x"})]).start()
    while not a.heard:
        time.sleep(0.002)
    assert "timed out" in a.heard[0] and done == []
    assert client.once(box.home, "status")["open"] == 1 and box.stop()["forced"] == 1


def test_inspect_asks_the_brain_before_each_tool(box, monkeypatch):
    pytest.importorskip("inspect_ai")
    import tiktoken
    words = SimpleNamespace(encode=lambda s, **_: s.split(), encode_ordinary=str.split)     # Inspect counts words with a list that it would download
    monkeypatch.setattr(tiktoken, "get_encoding", lambda _name: words)
    monkeypatch.setattr(tiktoken, "encoding_for_model", lambda _name: words)
    from inspect_ai import Task, eval
    from inspect_ai.approval import ApprovalPolicy
    from inspect_ai.dataset import Sample
    from inspect_ai.model import ModelOutput, get_model
    from inspect_ai.solver import generate, use_tools
    from inspect_ai.tool import tool

    from aibrain.plugins import inspect_ai as plug
    done = []

    @tool
    def search_web():
        async def execute(query: str) -> str:
            """Searches the web.

            Args:
                query: what to look for
            """
            done.append(("search_web", query))
            return "found"
        return execute

    @tool
    def send_mail():
        async def execute(to: str) -> str:
            """Sends a mail.

            Args:
                to: the address
            """
            done.append(("send_mail", to))
            return "sent"
        return execute
    g = plug.guard_for_tests = Guard(box.brain(cage="off"), "inspect")
    try:
        asked = people(g, [False, True])
        calls = [("search_web", {"query": "x"}), ("send_mail", {"to": "no@example.org"}), ("send_mail", {"to": "yes@example.org"})]
        model = get_model("mockllm/model", custom_outputs=[*[ModelOutput.for_tool_call("mockllm/model", n, a) for n, a in calls], ModelOutput.from_content("mockllm/model", "done")])
        log = eval(Task(dataset=[Sample(input="work")], solver=[use_tools(search_web(), send_mail()), generate()]), model=model, display="none", log_dir=str(box.folder / "inspect"),
                   approval=[ApprovalPolicy(plug.aibrain(look="search_web"), "*")])[0]
        assert log.status == "success", log.error
        assert done == [("search_web", "x"), ("send_mail", "yes@example.org")] and len(asked) == 2
        assert "The person said no" in str(log.samples[0].messages)
        box.stop()
        time.sleep(0.2)
        model = get_model("mockllm/model", custom_outputs=[ModelOutput.for_tool_call("mockllm/model", "search_web", {"query": "after"})] * 3, memoize=False)
        eval(Task(dataset=[Sample(input="work")], solver=[use_tools(search_web()), generate()]), model=model, display="none", log_dir=str(box.folder / "inspect"),
             approval=[ApprovalPolicy(plug.aibrain(look="search_web"), "*")])
        assert ("search_web", "after") not in done
    finally:
        plug.guard_for_tests = None


def test_the_examples_in_the_guide_work(box, monkeypatch):
    """Every block of Python in docs/PLUGINS.md is run, with stand-ins only for the model."""
    import re

    from aibrain import plugins
    g = Guard(box.brain(cage="off"))
    monkeypatch.setattr(plugins, "_here", lambda **_: g)
    monkeypatch.setattr(Guard, "here", classmethod(lambda cls, **_: g))
    text = (Path(__file__).parents[1] / "docs" / "PLUGINS.md").read_text("utf-8")
    blocks = re.findall(r"```python\n(.*?)```", text, re.S)
    assert len(blocks) == 6

    def search(text: str) -> str:
        """Searches.

        Args:
            text: what
        """
        return text

    def send_mail(to: str, text: str) -> str:
        """Sends.

        Args:
            to: whom
            text: what
        """
        return to
    ran = 0
    for b in blocks:
        name = re.search(r"aibrain\.(plugins\.)?(\w+)", b)[2]                       # type: ignore[index]
        package = {"langgraph": "langgraph", "openai_agents": "agents", "pydantic_ai": "pydantic_ai", "autogen": "autogen_agentchat", "smolagents": "smolagents", "guard": "json"}[name]
        if find_spec(package) is None:
            continue
        space: dict = {"search": search, "send_mail": send_mail, "tools": [search, send_mail]}
        if name == "openai_agents":
            import agents
            space["agent"] = agents.Agent(name="a", tools=[agents.function_tool(search), agents.function_tool(send_mail)])
        elif name == "pydantic_ai":
            from pydantic_ai import Agent
            from pydantic_ai.models.test import TestModel
            space.update(Agent=Agent, model=TestModel())
        elif name == "autogen":
            from autogen_agentchat.agents import AssistantAgent
            from autogen_ext.models.replay import ReplayChatCompletionClient
            info = {"vision": False, "function_calling": True, "json_output": False, "family": "unknown", "structured_output": False}
            space.update(AssistantAgent=AssistantAgent, client=ReplayChatCompletionClient(["done"], model_info=info))                # type: ignore[arg-type]
        elif name == "smolagents":
            from smolagents import ToolCallingAgent
            from smolagents.models import Model
            space.update(ToolCallingAgent=ToolCallingAgent, model=Model())
        exec(b.replace("): ...", "):\n    return 1"), space)
        ran += 1
    known = g.brain.host.tools
    assert ran and known["my_search"].plugged == "look" and known["send_mail"].plugged == "send"       # the brain has a "search" of its own
