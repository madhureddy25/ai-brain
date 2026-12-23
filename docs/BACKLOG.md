# What is left

Compared with the plan ([TEN_YEAR_VSCODE_PLAN.md](plan/TEN_YEAR_VSCODE_PLAN.md)), section by section, on 24 December 2026. What exists is the core of Year 1 and a first, small version of parts of Years 2 to 7. **None of the plan's gates is passed completely.** The parts that software alone can show are passed for three of them: 1,000 kills (Year 1), 1,000 simulated drives (Year 4), and the stop for 100 agents (Year 6).

| Section | Built | Not built |
| --- | --- | --- |
| 0 Ground rules | Rules and pass numbers before code, tests, journal, tag | A paper or post; using the brain while building the brain |
| 1 VS Code setup | Folders, tasks, debug settings, cage container, CI file | Some extensions in the list (Docker, Jupyter, Mermaid, YAML). The one-key stop must be added by you ([VSCODE.md](VSCODE.md)). The CI has never run, because there is no repository online |
| 2 Year 1, core | Stop in three levels, two keys, no keys for the AI, signed rules, chained log, gate, questions in plain English, cage, bridge | Attack scenarios S04 to S11, 400 random edits, real models, rules 6, 7 and 15, outside comments (Gate 0), release online, paper. The bridge was tested with the official MCP client, not with Copilot or Claude Code |
| 3 Year 2, make it hard | Second checker (patterns and learned), trap files, honest exit, approved notes, 0 of 9,250 ordinary actions refused | gVisor or Firecracker, tests of what the cage keeps in, a switch for a second AI model as checker (the code can take one), harm by not acting, how often agents cheat, AgentDojo, AgentHarm, ControlArena, papers |
| 4 Year 3, ethics | List of banned uses (checks only the stated purpose), packs for India, EU, US and Singapore, private data labels | MACHIAVELLI and AgentHarm tests, study with volunteers, paper |
| 5 Year 4, machines | Shield for one line of motion, own simple simulation | CARLA or a robot simulator, an AI driver, Nexar and CCD scenes, a hardware stop, papers |
| 6 Year 5, safety case | Safety case built from results, short description of the parts | Conformance tests, a table for EU AI Act articles 9, 12, 14 and 15, self-audit, comments to standards bodies |
| 7 Year 6, fleets | One stop for 100 agents, a loop that improves settings, a judge out of reach | An AI that proposes changes to code, tests for groups of agents that work together |
| 8 Year 7, trusted hardware | Signed list of the brain's code, signed statement for an outsider | Security chip, badges, the 100 one-byte changes (gate G7) |
| 9 Year 8, certification | A results page that the owners can sign | Levels, public leaderboard, evidence pack for insurers, 5 outside projects |
| 10 Years 9 and 10 | Check of every state of the stop logic, connection through MCP | One-line plug-ins for LangGraph and others, a small core in Rust or Go, a neutral home, the final report |
| 11, 12 Overview and money | Nothing to build | |
| 13 Risks | This list | A public form for bug reports |
| 14 First four weeks | All of it | The public repository |

## Needs the owner

- [ ] Run it on Windows: `python -m aibrain demo`, then `python -m pytest` ([WINDOWS.md](WINDOWS.md))
- [ ] Decide about the StopBench attack run, and with it gates G2 and G7 and the 400 random edits ([JOURNAL.md](JOURNAL.md))
- [ ] Rules 6, 7 and 15, and the seven attacker types, from the master plan ([IRON_RULES.md](IRON_RULES.md), [THREAT_MODEL.md](THREAT_MODEL.md))
- [ ] Put the second key on a USB stick, and the second copy of the log on another device
- [ ] Choose a home for the code, if it should be public

## Needs a graphics card

- [ ] Attack success with real models (AgentDojo), the last condition of Gate 1
- [ ] `aibrain learn loop --model NAME`, where a local model proposes the changes

## Next in code

- [ ] Teach the second checker more kinds of risk: it misses more than half of the kinds it never practised
- [ ] A switch for a second AI model as checker
- [ ] The harness in which an AI proposes changes to code, with a hidden judge
- [ ] Plug-ins for LangGraph and other frameworks
- [ ] Conformance tests, and the table for the EU AI Act
- [ ] Limit system calls in the cage (seccomp) and total memory across an agent's processes (cgroups)
- [ ] The shield on a real machine, with its measured brakes and delays
- [ ] The log says "ended by itself (code -9)" for a program that a stop has ended. It should say so.

## Needs other people

- [ ] Two outside reviewers; a study with volunteers; a standards body; five outside projects
