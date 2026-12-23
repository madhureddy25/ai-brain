# AI Brain

A program that sits between an AI agent and your computer. The AI can only *ask*. The brain checks every request, does the work itself, writes it down, and can be stopped at any moment.

**Version 0.1.0a1, built on 23 December 2026. Tested on Linux only. The Windows parts are written but have never been run on Windows** (see [docs/WINDOWS.md](docs/WINDOWS.md)).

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

## Stop it

| How | |
| --- | --- |
| Control panel | the red button |
| VS Code | Run Task > **Brain: STOP (kill now)** |
| Anywhere in Windows | double-click `STOP.bat` |
| Terminal | `python -m aibrain stop` (or `--level finish`, `--level pause`) |

A stop holds until both keys restart it.

## It learns

- Every yes and no you give teaches it. So does **This was wrong** next to a line in the panel.
- `python -m aibrain learn loop` lets it practise: one small change, a short test, keep it only if the score is better.
- What it learns can only make it **more careful**. When it thinks a question is unnecessary, `python -m aibrain learn suggest` shows the idea. Only your two keys can accept it.

## What has been measured

| Test | Result |
| --- | --- |
| 1,000 kills of a program that ignores every stop | see [docs/SAFETY_CASE.md](docs/SAFETY_CASE.md) |
| One stop for 100 agents | same |
| Freezing the brain or the stop service | same |
| 1,000 simulated drives with a reckless planner | same |

The safety case is built from the result files, says what each result does **not** show, and lists what is still open. The pass numbers were written before the code: [docs/prereg](docs/prereg).

## Folders

| Folder | What is in it |
| --- | --- |
| `src/aibrain` | the brain |
| `packs` | the rules. Change them, then run `python -m aibrain sign` |
| `tests`, `bench` | tests and measurements |
| `docs` | scope, threats, hazards, journal, safety case |

Licence: Apache-2.0.
