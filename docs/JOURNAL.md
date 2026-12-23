# Journal

Newest first. Failures are written down like everything else.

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

### Not seen by the builder

The control panel was tested by running its code in a simulated browser: questions, answers, *This was wrong* and STOP work, and text from an AI cannot inject anything. Nobody has looked at it on a screen yet.

### Decisions

- **Two keys for every restart, also after a pause.** The plan says so, and one rule is easier to trust than two.
- **Two keys to change a rule.** Otherwise one key on the laptop could loosen the rules that the stop depends on.
- **The log decides the state.** There is no separate "running" file that could be forged.
- **`.mcp.json` instead of `.vscode/mcp.json`**, because the older place goes away in February 2027.
- **Region packs are off until chosen.** They are our own reading of public texts, not legal advice.
