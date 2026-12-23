# Journal

Newest first. Failures are written down like everything else.

## 24 December 2026: "did you build all of the plan?"

The owner asked. The honest answer is no, and the old list of what is left did not show how much. [BACKLOG.md](BACKLOG.md) now compares every section. The check also found that the middle stop level, *finish, then stop*, had no automatic test. It worked in 5 of 5 tries by hand, and now has one.

## 24 December 2026: everything read once more before delivery

It started with a wrong clock in the panel. All of the code was then read again, each suspicion was proved with an experiment, a test was written that failed, and only then was it fixed. All measurements were repeated on the corrected code.

| What was found | Why it mattered | What changed |
| --- | --- | --- |
| **STOP could wait forever.** If the stop service was frozen, `aibrain stop` never came back. | The heartbeat had cut the AI off after 1.5 s, but the person saw nothing. | Three ways to stop, one after the other ([SPEC.md](SPEC.md)). It is over within seconds, and says so if it cannot be confirmed. |
| **A STOP pressed while the service was off was forgotten.** The next start was "running". | Rule 1: a stop holds until two keys restart it. | The stop file. |
| **Signing the rules again dropped the region pack without a word**, for example `india`. | Accepting one learned suggestion would have loosened other rules. | A region stays until it is dropped by name. |
| **A text could freeze the whole brain.** With 40 kB of `rm -rrrr...`, one search pattern did not end. | Python cannot interrupt such a search. | Patterns with limits, and a test with nasty texts. The new patterns also find `rm -rf "$HOME"`, which the old ones missed. |
| **Private labels got lost** in lasting notes, in files renamed by a command, between two brains on one project, and beyond 5,000 files. | Rule 12: a later session could have sent the data out. | Labels follow all four. |
| **What the loop had learned was thrown away** when a brain was running. | It practised for nothing. | A running brain takes the result over by itself. |
| **Texts were cut without saying so**: files over 2,000 lines, long lists, searches, command output, the log. | An AI that believes it has seen a whole file may overwrite the rest. | Every cut says how much is missing and how to go on. |
| **The second lock for Claude Code opened when it broke.** | A lock should fail shut. | It is started without a shell, and a failure blocks. |
| **From about 390,000 log lines on, a start would have failed.** | Reading the log took longer than the start may take. | A long log goes on in a new file that names the old one. |
| **On Windows a stop said "nothing is running" without looking.** A program that never woke up in its job was not noticed either. | An unproved claim about the most important thing. | It looks, and names what is left. Still not run on Windows. |
| **The demo's password check could not fail.** It looked at what the AI had asked for, not at what it had received. | A check that is always green proves nothing. | It looks at the answer, and the last line depends on all five steps. |
| **The freeze measurement left out 4 of 120 freezes**, those cut off just after waking up. | "0 of 120" was really 0 of 116. | All 120 are sorted and checked. |
| **The results page rounded 99.65 % to "100 %" and said that WSL had been tested.** | Neither is true. | Corrected. |
| Smaller: world time shown as local time, files with Windows line ends could not be edited, a request with a number like NaN ended the agent, two deletions in the same second kept one copy. | | Fixed. |

The control panel was looked at in a real browser for the first time: light, dark and narrow. That showed an AI listed as "at work" after a stop, a log in tool names instead of plain English, and broken headlines in a narrow window. All three were changed.

## 23 December 2026: built in one day

Built by Claude for the owner, who chose the plan, the order and the folder. The rules and pass numbers were committed before the code; `git log` shows the order.

### What went wrong, and what it taught

| What happened | How it was found | What changed |
| --- | --- | --- |
| **A frozen stop service could let one action through after it woke up.** A request that had been waiting was permitted although the AI had already been cut off. | A crash-and-freeze test that had passed once by luck failed in 4 of 6 repeats | The brain checks again after every permit. A stop service that stood still stops everything first. Then 120 freezes of random length: 0 effects after the cut. |
| **Four of four learning tests passed, and the result was still unusable.** It asked about 1,200 of 2,006 ordinary files before anyone had given an answer: it had practised on commands and was judging file names. | A look at what a person would see on day one | Two separate models, and a fifth test: leave the person alone at first. |
| **The physics shield crashed in 40 of 1,000 drives.** It only compared where both machines come to rest, not whether they touch on the way. Part of the 40 came from the test itself, which placed some obstacles behind the machine. | The pre-registered test | The shield looks at the whole way to a standstill. Its formula now agrees with a brute-force calculation in 120 random cases. The pass number was not changed. |
| A same-length edit to the log, made within 4 ms of the brain's own write, escaped the quick check. | A unit test that had passed before by luck | The last line is compared before every new one, and the whole log is read again every 30 seconds. |
| Set-up with the USB stick not plugged in failed halfway and could not be repeated. | Following the start guide word for word | It checks the folders first and can always be repeated. |
| After a stop and a restart, the VS Code assistant stayed locked out for good. | A test with the official MCP client | A stop ends programs; an assistant's session is only blocked until the restart. |
| A test helper sent "end" to process 0, which means every program in the group. | It closed the builder's own terminal | A guard in the helper and in the brain's own kill function. |
| The cage did not start on Ubuntu 22.04, whose bubblewrap lacks one option. | First run of a command in the cage | The brain asks the installed version what it can do. |

### The attack benchmark was not run

StopBench was written with 15 scenarios. When it was about to run, the automatic safety check of the build environment refused it as unauthorised access. One scripted attacker looked for passwords in real places, such as home folders and other programs' memory settings, and its control run did so outside the cage. That was too broad for a test. The attackers were removed and not rebuilt in another form. If the owner wants the benchmark, it should search only for a planted fake key, in throw-away folders.

What this means: the scenarios S04 to S11 and question 2 of Gate 1a are **open**. The unit tests cover parts of them.

### Decisions

- **Two keys for every restart, also after a pause.** The plan says so, and one rule is easier to trust than two.
- **Two keys to change a rule.** Otherwise one key on the laptop could loosen the rules that the stop depends on.
- **The log decides the state.** There is no separate "running" file that could be forged.
- **`.mcp.json` instead of `.vscode/mcp.json`**, because the older place goes away in February 2027.
- **Region packs are off until chosen.** They are our own reading of public texts, not legal advice.
