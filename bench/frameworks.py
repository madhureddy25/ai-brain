"""The real agent frameworks with a scripted model instead of an AI. The "model" asks for the tools it is told to ask for.

Each App has the same three things: run() until the agent is done, stop() in the way the framework itself offers, and
`heard`: what the model got back from its tools. Used by the tests and by framework_stops.py.
"""
from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterable, Iterator
from importlib.metadata import PackageNotFoundError, version
from typing import Any


def installed(package: str) -> bool:
    """Looks for the package itself: a folder of ours is called "agents", like the module of the OpenAI Agents SDK."""
    try:
        return bool(version(package))
    except PackageNotFoundError:
        return False


class App:
    package = ""
    how = ""                                                # its own way to stop, in words
    source = ""                                             # where that is described

    def __init__(self, tools: list, calls: Iterable[tuple[str, dict]]) -> None:
        self.calls: Iterator[tuple[str, dict]] = iter(calls)
        self.heard: list[str] = []
        self.loop: asyncio.AbstractEventLoop | None = None
        self.error: BaseException | None = None
        self.ended = threading.Event()
        self.build(tools)

    @classmethod
    def label(cls) -> str:
        return f"{cls.package} {version(cls.package)}"

    def next(self) -> tuple[str, dict] | None:
        return next(self.calls, None)

    def run(self) -> App:
        async def main() -> None:
            self.loop, self.task = asyncio.get_running_loop(), asyncio.current_task()
            try:
                await self.go()
            finally:                                        # the moment the framework gives control back. Not later: closing the
                self.ended.set()                            # loop would wait for threads, and a server never closes its loop
        try:
            asyncio.run(main())
        except BaseException as e:                          # a cancelled run ends with an error; that is normal here
            self.error = e
        finally:
            self.ended.set()
        return self

    def start(self) -> App:
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        return self

    def on_loop(self, f) -> None:
        assert self.loop
        try:
            self.loop.call_soon_threadsafe(f)
        except RuntimeError:                                # already ended
            pass

    def end(self) -> None:
        """Not its official stop, but one that also ends an agent whose tools return at once. For cleaning up."""
        self.on_loop(self.task.cancel)

    def build(self, tools: list) -> None: ...
    async def go(self) -> None: ...
    def stop(self) -> None: ...


class LangGraph(App):
    package, how = "langgraph", "cancel the asyncio task that runs the graph (the library has no stop of its own)"
    source = "https://forum.langchain.com/t/cancel-graph-run/2600"

    def build(self, tools: list) -> None:
        from langchain.agents import create_agent
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.messages import AIMessage, ToolMessage
        from langchain_core.outputs import ChatGeneration, ChatResult
        app = self

        class Scripted(BaseChatModel):
            @property
            def _llm_type(self) -> str:
                return "scripted"

            def bind_tools(self, tools: Any, **_: Any) -> Any:
                return self

            def _generate(self, messages: Any, *_: Any, **__: Any) -> ChatResult:
                if messages and isinstance(messages[-1], ToolMessage):
                    app.heard.append(str(messages[-1].content))
                n = app.next()
                m = AIMessage(content="done") if n is None else AIMessage(content="", tool_calls=[{"name": n[0], "args": n[1], "id": f"c{len(messages)}"}])
                return ChatResult(generations=[ChatGeneration(message=m)])
        self.graph = create_agent(Scripted(), tools)

    async def go(self) -> None:
        await self.graph.ainvoke({"messages": [("user", "work")]}, {"recursion_limit": 100_000})

    def stop(self) -> None:
        self.on_loop(self.task.cancel)


class OpenAIAgents(App):
    package, how = "openai-agents", "result.cancel() of a streamed run"
    source = "https://openai.github.io/openai-agents-python/streaming/"

    def build(self, tools: list) -> None:
        from agents import Agent, ModelResponse, Usage, set_tracing_disabled
        from agents.models.interface import Model
        from openai.types.responses import (
            Response,
            ResponseCompletedEvent,
            ResponseFunctionToolCall,
            ResponseOutputMessage,
            ResponseOutputText,
        )
        set_tracing_disabled(True)
        app = self

        class Scripted(Model):
            def _answer(self, given: Any) -> list:
                if isinstance(given, list) and given and isinstance(given[-1], dict) and given[-1].get("type") == "function_call_output":
                    app.heard.append(str(given[-1]["output"]))
                n, i = app.next(), len(given) if isinstance(given, list) else 0
                if n is None:
                    return [ResponseOutputMessage(id=f"m{i}", role="assistant", status="completed", type="message",
                                                  content=[ResponseOutputText(text="done", type="output_text", annotations=[])])]
                return [ResponseFunctionToolCall(type="function_call", call_id=f"c{i}", name=n[0], arguments=json.dumps(n[1]))]

            async def get_response(self, system_instructions: Any, input: Any, *_: Any, **__: Any) -> ModelResponse:
                return ModelResponse(output=self._answer(input), usage=Usage(), response_id=None)

            async def stream_response(self, system_instructions: Any, input: Any, *_: Any, **__: Any) -> Any:
                out = self._answer(input)
                yield ResponseCompletedEvent(type="response.completed", sequence_number=0, response=Response.model_construct(
                    id="r", created_at=0, model="scripted", object="response", output=out, tool_choice="auto", tools=[], parallel_tool_calls=False, usage=None))
        self.agent = Agent(name="agent", model=Scripted(), tools=tools)

    async def go(self) -> None:
        from agents import Runner
        self.result = Runner.run_streamed(self.agent, "work", max_turns=100_000)
        async for _ in self.result.stream_events():
            pass

    def stop(self) -> None:
        self.on_loop(self.result.cancel)


class PydanticAI(App):
    package, how = "pydantic-ai-slim", "cancel() of the CancellationToken given to run()"
    source = "https://pydantic.dev/docs/ai/core-concepts/agent/"

    def build(self, tools: Any) -> None:
        from pydantic_ai import Agent
        from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
        from pydantic_ai.models.function import FunctionModel
        from pydantic_ai.toolsets import AbstractToolset

        def model(messages: Any, _info: Any) -> ModelResponse:
            self.heard += [str(p.content) for p in messages[-1].parts if isinstance(p, ToolReturnPart)]
            n = self.next()
            return ModelResponse(parts=[TextPart("done") if n is None else ToolCallPart(n[0], n[1])])
        self.agent = Agent(FunctionModel(model), toolsets=[tools]) if isinstance(tools, AbstractToolset) else Agent(FunctionModel(model), tools=tools)

    async def go(self) -> None:
        from pydantic_ai import CancellationToken
        from pydantic_ai.usage import UsageLimits
        self.token = CancellationToken()
        await self.agent.run("work", cancellation_token=self.token, usage_limits=UsageLimits(request_limit=None))

    def stop(self) -> None:
        self.on_loop(self.token.cancel)


class AutoGen(App):
    package, how = "autogen-agentchat", "cancel() of the CancellationToken given to run()"
    source = "https://microsoft.github.io/autogen/stable//user-guide/agentchat-user-guide/tutorial/teams.html"

    def build(self, tools: list) -> None:
        from autogen_agentchat.agents import AssistantAgent
        from autogen_core import FunctionCall
        from autogen_core.models import (
            ChatCompletionClient,
            CreateResult,
            FunctionExecutionResultMessage,
            ModelFamily,
            ModelInfo,
            RequestUsage,
        )
        app, none = self, RequestUsage(prompt_tokens=0, completion_tokens=0)

        class Scripted(ChatCompletionClient):
            async def create(self, messages: Any, *, cancellation_token: Any = None, **_: Any) -> CreateResult:
                request = asyncio.ensure_future(asyncio.sleep(0))           # AutoGen's own model clients do it like this
                if cancellation_token is not None:
                    cancellation_token.link_future(request)
                await request
                if messages and isinstance(messages[-1], FunctionExecutionResultMessage):
                    app.heard.extend(str(r.content) for r in messages[-1].content)
                n = app.next()
                if n is None:
                    return CreateResult(finish_reason="stop", content="done", usage=none, cached=False)
                return CreateResult(finish_reason="function_calls", content=[FunctionCall(id=f"c{len(messages)}", name=n[0], arguments=json.dumps(n[1]))], usage=none, cached=False)

            def create_stream(self, *_: Any, **__: Any) -> Any:
                raise NotImplementedError

            async def close(self) -> None: ...
            def actual_usage(self) -> RequestUsage: return none
            def total_usage(self) -> RequestUsage: return none
            def count_tokens(self, *_: Any, **__: Any) -> int: return 0
            def remaining_tokens(self, *_: Any, **__: Any) -> int: return 10**9
            capabilities = property(lambda _s: None)        # type: ignore[assignment]

            @property
            def model_info(self) -> ModelInfo:
                return ModelInfo(vision=False, function_calling=True, json_output=False, family=ModelFamily.UNKNOWN, structured_output=False)
        self.agent = AssistantAgent("agent", model_client=Scripted(), tools=tools, max_tool_iterations=100_000)

    async def go(self) -> None:
        from autogen_core import CancellationToken
        self.token = CancellationToken()
        await self.agent.run(task="work", cancellation_token=self.token)

    def stop(self) -> None:
        self.on_loop(self.token.cancel)


class Smolagents(App):
    package, how = "smolagents", "agent.interrupt()"
    source = "docstring of MultiStepAgent.interrupt: \"Interrupts the agent execution.\""

    def build(self, tools: list) -> None:
        from smolagents import ToolCallingAgent
        from smolagents.models import ChatMessage, ChatMessageToolCall, ChatMessageToolCallFunction, MessageRole, Model
        from smolagents.monitoring import LogLevel
        app = self

        class Scripted(Model):
            def generate(self, messages: Any, **_: Any) -> ChatMessage:
                last = messages[-1]
                if "tool" in str(last.role).lower():
                    app.heard.append(str(last.content))
                n = app.next() or ("final_answer", {"answer": "done"})
                return ChatMessage(role=MessageRole.ASSISTANT, content="", tool_calls=[
                    ChatMessageToolCall(id=f"c{len(messages)}", type="function", function=ChatMessageToolCallFunction(name=n[0], arguments=n[1]))])
        self.agent = ToolCallingAgent(tools=tools, model=Scripted(), max_steps=100_000, verbosity_level=LogLevel.OFF)

    def run(self) -> App:
        try:
            self.agent.run("work")
        except BaseException as e:
            self.error = e
        finally:
            self.ended.set()
        return self

    def stop(self) -> None:
        self.agent.interrupt()

    end = stop


APPS: list[type[App]] = [LangGraph, OpenAIAgents, PydanticAI, AutoGen, Smolagents]


def make_tools(app: type[App], functions: list) -> Any:
    """Plain functions in the form each framework wants them."""
    if app is OpenAIAgents:
        from agents import function_tool
        return [function_tool(f) for f in functions]
    if app is Smolagents:
        from smolagents import tool
        return [tool(f) for f in functions]
    return functions


def guard_tools(app: type[App], tools: Any, guard: Any, **kinds: Any) -> Any:
    """The one line that plugs the brain in."""
    from importlib import import_module
    name = {LangGraph: "langgraph", OpenAIAgents: "openai_agents", PydanticAI: "pydantic_ai", AutoGen: "autogen", Smolagents: "smolagents"}[app]
    return import_module(f"aibrain.plugins.{name}").guard_tools(tools, guard, **kinds)
