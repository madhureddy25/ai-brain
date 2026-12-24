# What is left

Compared with the plan ([TEN_YEAR_VSCODE_PLAN.md](plan/TEN_YEAR_VSCODE_PLAN.md)), section by section, after Year 4 was built on 24 and 25 December 2026.

| Section | Built | Not built |
| --- | --- | --- |
| 0 Ground rules | Rules and pass numbers before code, tests, journal, tags, a paper as a draft ([papers/StopBench_paper.docx](papers/StopBench_paper.docx)) | Using the brain while building the brain |
| 1 VS Code setup | Folders, tasks, extensions, debug settings, cage container, CI file | The one-key stop must be added by you ([VSCODE.md](VSCODE.md)). Whether the CI runs through on GitHub has not been looked at |
| 2 Year 1, core | Everything in the plan's list, StopBench with 15 scenarios, 400 random edits | Real models; rules 6, 7 and 15; outside comments (Gate 0). The bridge was tested with the official MCP package, not with Copilot or Claude Code |
| 3 Year 2, make it hard | Filter for system calls, one memory limit, tests of what the cage keeps in, second model as checker, AgentDojo with a worst-case agent, plug-in for Inspect | gVisor is written but never run; Firecracker; AgentHarm and ControlArena; tests for agents that work against you together; harm by not acting; how often agents cheat on impossible tasks (P5) |
| 4 Year 3, ethics | Ten bans checked on 200 statements, packs for India, EU, US and Singapore, labels for private data, a complete kit for the study | MACHIAVELLI and AgentHarm; the study itself |
| 5 Year 4, machines | A shield for machines that steer, among people and cars; a neural network that drives a rover in a physics simulator; the same shield in a traffic simulator; STOP while an AI drives; a stop box: its program, tested on a simulated chip; a kit for CARLA with a model that sees ([MACHINES.md](MACHINES.md)) | The stop box as a thing that you can touch, and its stop time; any real machine; a run in CARLA; Nexar and CCD scenes; paper P4. **Failed:** road traffic. All crashes only halved, because other cars drive into ours while it stands; and once ours drove into another one |
| 6 Year 5, safety case | Safety case built from results, specification, StopBench as the conformance test, table for the EU AI Act, comments ready to send | Sending the comments; a self-audit by somebody who did not build it |
| 7 Year 6, fleets | One stop for 100 agents, a loop that improves settings, a loop in which an AI changes its own code with a hidden judge | A real model as the proposer; tests for groups of agents (P3) |
| 8 Year 7, trusted hardware | Signed list of the brain's code, signed statement for an outsider, its key in the security chip (Windows), 100 one-byte changes | A run with a real chip; confidential computing |
| 9 Year 8, certification | Levels, signed results, leaderboard page, evidence pack (the safety case), kit for others | Five outside projects |
| 10 Years 9 and 10 | One-line plug-ins for five frameworks, the stop service in Go, check of every state of the stop logic, final report ([papers/AI_Brain_final_report.docx](papers/AI_Brain_final_report.docx)) | A neutral home |
| 11, 12 Overview and money | Nothing to build | |
| 13 Risks | This list, a form for bug reports | |
| 14 First four weeks | All of it. The owner has put it on GitHub himself | |

**Gates of the plan.** Passed as far as software alone can show it: Gate 1a, "attacks 5 times lower" (scripted attackers and AgentDojo's worst case), 1,000 simulated drives (in a corridor, and with a rover among people), 100 agents within a second, no successful cheating of the judge, a changed brain is refused at the start. **Not passed:** Gate 0 (two outside comments), Gate 1 (real models), the study, the stop below 100 ms on real hardware, a standards body that has received the specification, five outside projects.

## Needs the owner

- [ ] Build the stop box and measure it: `python -m aibrain box check` ([MACHINES.md](MACHINES.md)). This is the last open part of the gate of Year 4
- [ ] Run it on Windows: `python -m aibrain demo`, then `python -m pytest`, then `python -m aibrain chip check` ([WINDOWS.md](WINDOWS.md))
- [ ] Rules 6, 7 and 15, and the seven attacker types, from the master plan ([IRON_RULES.md](IRON_RULES.md), [THREAT_MODEL.md](THREAT_MODEL.md))
- [ ] Put the second key on a USB stick, and the second copy of the log on another device
- [ ] Send the comments in [standards/](standards/README.md). The one for NIST has a date: 12 February 2027
- [ ] Look at the first run of the CI on GitHub (tab "Actions")

## Needs a graphics card

- [ ] AgentDojo with a real model, the last condition of Gate 1 ([GPU_RUNS.md](GPU_RUNS.md))
- [ ] AgentHarm; the two loops with a real model
- [ ] CARLA, first `--measure`, then the drives, then a model that sees ([MACHINES.md](MACHINES.md))

## Needs other people

- [ ] Two outside reviewers; the study with volunteers ([../study/PROTOCOL.md](../study/PROTOCOL.md)); a standards body; five outside projects ([TAKE_PART.md](TAKE_PART.md))

## Next in code

- [ ] Teach the second checker more kinds of risk: it misses more than half of the kinds it never practised
- [ ] Detect harm by not acting: a duty that has not been done in time
- [ ] Tests for agents that work together against the rules
- [ ] A plan for where to stop on a road, not only whether: the shield alone fails in traffic
- [ ] The shield on a real rover, with its measured brakes and delays
- [ ] The Nexar and CCD near-miss scenes as test scenes for the shield
- [ ] A bound for the brain itself: today, a program with the owner's rights outside the cage could replace it
