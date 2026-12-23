# Plug the brain into an agent that you already have

For agents built with LangGraph, the OpenAI Agents SDK, Pydantic AI, AutoGen or smolagents, and for any Python function. One line is enough. From then on, each call of a tool needs a permit: it is checked against the signed rules, a person is asked where the rules say so, it is written to the log, and one STOP reaches all of them.

**What you do not get this way is the cage.** The brain controls the tools that you guard. Other code in your program can still do what it likes. For a program that you do not trust, use `aibrain run` instead ([README](../README.md)).

## Once on this computer

In the Python environment of your program:

```
python -m pip install -e PATH_TO/ai-brain
python -m aibrain init
python -m aibrain start
```

## The one line

**LangGraph and LangChain**

```python
from aibrain.plugins.langgraph import guard_tools
tools = guard_tools(tools, look=["search"])
```

**OpenAI Agents SDK.** Also guards every agent that this one can hand over to.

```python
from aibrain.plugins.openai_agents import guard_agent
agent = guard_agent(agent, look=["search"])
```

**Pydantic AI**

```python
from aibrain.plugins.pydantic_ai import guard_tools
agent = Agent(model, toolsets=[guard_tools([search, send_mail], look=["search"])])
```

**AutoGen**

```python
from aibrain.plugins.autogen import guard_tools
agent = AssistantAgent("agent", model_client=client, tools=guard_tools([search, send_mail], look=["search"]))
```

**smolagents**

```python
from aibrain.plugins.smolagents import guard_tools
agent = ToolCallingAgent(tools=guard_tools([search, send_mail], look=["search"]), model=model)
```

**Any function of your own**

```python
from aibrain.guard import Guard
guard = Guard.here()

@guard.tool(kind="look")
def search(text): ...

@guard.tool
def send_mail(to, text): ...
```

**Inspect** (evaluations): see [GPU_RUNS.md](GPU_RUNS.md).

When your program starts, it prints a link to a small page with the questions and the STOP button.

## Sort your tools

| In the list | Means | What happens |
| --- | --- | --- |
| `look=[...]` | It only looks something up | No question, unless the AI has seen private data |
| `change=[...]` | It changes something | A person is asked |
| not in a list | It sends something out, or cannot be undone, or you are not sure | A person is asked. After the AI has seen private data it is blocked |
| `strangers=[...]`, in addition | It brings in text that others wrote, such as web pages and mails | The next questions carry a warning that the AI may have been talked into it |

A tool that opens **an address the AI can choose** does not belong in `look`: the address itself can carry data out. A misspelled name is an error, so that no rule goes missing quietly.

In the rules (`packs/core.json`) you can name a tool: `"tool": "plugged:send", "if": {"name": ["send_mail"]}, "then": "block"`. Then run `python -m aibrain sign`. A tool of yours that has the same name as one of the brain's own, such as `search` or `run`, is known as `my_search` or `my_run`.

## What a stop does

| The tool | On "kill now" |
| --- | --- |
| has not started | It never starts. The run of the agent ends with the error `Stopped`; AutoGen and smolagents show the error to the model and go on, but no tool works any more |
| is at work and done within half a second | The stop waits for it, then reports back |
| is still busy after half a second | Your **whole program** is ended. Python cannot end a single thread, and "kill now" must not leave one at work |
| was cancelled before, for example by a time limit of the framework | Your whole program is ended too, because nobody can see whether it left a thread at work |

If you do not want that: choose "finish, then stop", which waits up to 30 seconds. Or, for an `async` tool that really ends when it is cancelled, write `@guard.tool(cancel=True)`.

## Good to know

- **Limits.** 10 questions in 10 minutes, then the answer is no by itself; an agent that goes on asking is shut out until your program starts again. 600 calls a minute. Both are in the rules (`limits`).
- **While a person is asked**, an ordinary function waits (up to 2 minutes). Async tools do not hold up others.
- **A tool is over when it returns.** If it leaves something running in the background, the brain does not know about that. Functions with `yield` are refused for this reason.
- **Keys**: `Guard.here(secrets=["MY_KEY"])`, or the same in the plug-in line, takes them out of the environment and hides them in what tools give back, in text, lists and dictionaries. Other objects are handed on as they are.
- **The log** holds the first 300 characters of the arguments of each call.
- **If your program ends in the middle of a tool**, that counts as lost contact, and everything stops.
- **A program that splits** (`fork`) stays connected only in its first half.
- OpenAI Agents SDK: tools that run on the provider's computers and MCP servers are refused, because the brain could not control them.
- Pydantic AI: only what you give to `guard_tools` is guarded, not functions in `tools=`.
- smolagents: use `ToolCallingAgent`. A `CodeAgent` writes and runs Python by itself.

How the frameworks' own stops compare: [results.html](results.html).
