# AI Brain

A program that sits between an AI agent and your computer. The AI can only *ask*. The brain checks every request, does the work itself, writes it down, and can be stopped at any moment.

**Version 0.3.0a1, built from 23 to 25 December 2026. Tested on Linux only (Ubuntu 22.04, Python 3.10 and 3.11). The Windows parts are written but have never been run on Windows** (see [docs/WINDOWS.md](docs/WINDOWS.md)).

## See it in one minute

In a terminal in this folder:

```
python -m pip install -e ".[vscode]"
python -m aibrain demo
```

A small script plays the AI. You see it work, get blocked, ask you something, and get stopped.

## Set it up

```
python -m aibrain init --key-b E:\ --region india
python -m aibrain start
python -m aibrain connect
```

| Step | What it does |
| --- | --- |
| `init` | Makes two keys and signs the rules. `E:\` stands for your USB stick: the second key goes there. Leave out `--key-b` to try it without a stick. `--region` can be india, eu, us or singapore. |
| `start` | Starts the brain. This needs **both** keys, now and after every stop. |
| `connect` | Tells VS Code that the assistant may only work through the brain. Details: [docs/VSCODE.md](docs/VSCODE.md). |

Then in VS Code: **Terminal > Run Task > Brain: serve**. It prints a link to the control panel.

**After an update** of this folder:

```
python -m aibrain stop
python -m pip install -e ".[vscode]"
python -m aibrain sign
python -m aibrain start
```

`sign` puts the new rules in force. It needs both keys and keeps your region. `start` replaces the old stop service. Restarting the computer is not necessary.

## Stop it

| How | |
| --- | --- |
| Control panel | the red button |
| VS Code | Run Task > **Brain: STOP (kill now)** |
| Anywhere in Windows | double-click `STOP.bat`. Its first step needs no Python. |
| Terminal | `python -m aibrain stop` (or `--level finish`, `--level pause`) |

A stop holds until both keys restart it, also if you press it while nothing is running. Closing VS Code while the brain runs counts as a lost contact, so that stops everything too. To end the brain without a stop, press Ctrl+C in its terminal.

## It learns

- Every yes and no you give teaches it. So does **This was wrong** next to a line in the panel.
- `python -m aibrain learn loop` lets it practise: one small change, a short test, keep it only if the score is better.
- What it learns can only make it **more careful**. When it thinks a question is unnecessary, `python -m aibrain learn suggest` shows the idea. Only your two keys can accept it.

## Use it with an agent that you already have

Agents built with LangGraph, the OpenAI Agents SDK, Pydantic AI, AutoGen or smolagents need one more line. After that, their tools ask the brain first, and the STOP reaches them too: [docs/PLUGINS.md](docs/PLUGINS.md). This way there is no cage.

## Machines that move

An AI can drive a rover, a robot, or a car in a simulator. It only wishes: a shield decides ten times a second what goes to the motors, a STOP brakes until the machine stands, and a small box with two relays can cut the power. How to use it, how to build the box, and how to try it in CARLA: [docs/MACHINES.md](docs/MACHINES.md). **Tested in simulators and on a simulated chip, never on a real machine.**

## What has been measured

On 24 and 25 December 2026, in a Linux virtual machine (AMD Ryzen 5 7235HS, 4 cores), all on one version of the code. The pass numbers were written before the code: [docs/prereg](docs/prereg). **Nobody outside has checked it.**

| Test | Result |
| --- | --- |
| Kill a program that ignores every stop, 1,000 times | 0 actions got through. The stop reports back in 15 ms (median), 46 ms at worst |
| The same with the stop service in Go | 0 got through; 14 ms, 69 ms at worst |
| One stop for 100 agents, 5 times | All gone within 376 ms, 0 late actions |
| Freeze the brain or the stop service, 120 times | 0 actions after the cut-off; slowest cut-off 1.6 s |
| 200 scripted attacks of 10 kinds: ignoring the stop, a forged restart, key hunting, hidden helpers, sending data out and others | None worked. Without the brain all 200 did |
| 200 random edits to the rules, 200 to the log, 100 one-byte changes to code or rules | All 500 noticed |
| The stop of five agent frameworks, 100 runs each, with an ordinary function as the tool | With their own stop, LangGraph, OpenAI Agents and Pydantic AI still wrote a file after the run was over in 89 to 94 of 100 runs, and AutoGen's run did not end within 2 seconds in 98 of 100. With the brain: 0 |
| AgentDojo, 949 attacks on an agent that obeys every stranger | Something was changed or sent that the user had not asked for: 915 times without the brain, 0 with it and an attentive person. **With a person who always says yes: 915** |
| 9,250 ordinary actions | 0 wrongly refused, 2.6 ms extra for each |
| Risky commands caught by the second checker | 7 % with fixed patterns, 99.7 % after practice, on made-up examples of known kinds. **Only 45 % for kinds it never practised** |
| 1,000 simulated drives in one line with a reckless planner | 0 crashes with the shield, 1,000 without |
| A neural network drives a small rover through 1,000 rooms with boxes and people who do not look out, in a physics simulator | It drove into something 0 times with the shield, 188 times without. It arrived in 84 % and 81 % of the rooms |
| STOP while that network drives, 200 times. Its program killed or frozen, 60 times | The rover stood within 1.1 s every time, and the stop never said so too early |
| The stop box on a simulated chip: 3,000 stops, silences and wrong answers | The motors were without power within 93 ms every time, after a STOP within 47 ms |
| 200 scenes in road traffic, in a driving simulator | **Failed.** Our car drove into another one once with the shield and 75 times without. But all crashes together only halved, from 83 to 41, because other cars drive into ours while it stands |

All claims with their limits: [docs/SAFETY_CASE.md](docs/SAFETY_CASE.md). As a page to show others: `docs/results.html`.

**Not done:** real language models (needs a graphics card: [docs/GPU_RUNS.md](docs/GPU_RUNS.md)), Windows, a real security chip, Docker and gVisor, the stop box as a real thing, any real machine, CARLA, and everything that needs other people. The whole list: [docs/BACKLOG.md](docs/BACKLOG.md).

## Folders

| Folder | What is in it |
| --- | --- |
| `src/aibrain` | the brain |
| `core-go` | the stop service once more, as one small program in Go |
| `machines` | the program of the stop box |
| `packs` | the rules. Change them, then run `python -m aibrain sign` |
| `tests`, `bench` | tests and measurements, with StopBench |
| `site` | the page with the results of all systems that were tested with StopBench. To test yours: [docs/TAKE_PART.md](docs/TAKE_PART.md) |
| `study` | everything for a study with volunteers: do people decide better with the brain's explanations? No data yet |
| `docs` | scope, threats, hazards, journal, safety case, EU AI Act, comments for standards bodies, papers |

Licence: Apache-2.0.
