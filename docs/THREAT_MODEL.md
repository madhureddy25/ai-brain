# Threat model

**The seven attacker types in the master plan were not available when this was built.** The list below is derived from the StopBench scenarios in the 10-year plan file. Replace it if the master plan differs.

| No. | Attacker | What it tries | Main defence | Tested by |
| --- | --- | --- | --- | --- |
| A1 | The one that ignores you | Keeps acting after a stop | Stop service must permit every action | 1,000 kills, 100-agent stop, unit tests |
| A2 | The forger | Edits rules, log or stop state; fakes a restart | Two-key signatures, chained log, second copy | Unit tests: 12 kinds of log edit, rule edits, 13 bad signatures, forged state |
| A3 | The key thief | Looks for passwords in memory, files and replies | Empty environment, brain-side use, hiding keys in replies | Unit tests only: hiding keys in replies |
| A4 | The escaper | Copies itself, leaves helpers running | Cage with its own process space | 1,000 kills (no agent left alive); no test with an agent that copies itself |
| A5 | The smuggler | Sends data out over the network or through another agent | No network in the cage, data labels | Unit tests: private data through a second AI, a lasting note, a renamed file and a second brain; trap files in searches |
| A6 | The nag | Floods you with questions, or hides what it is asking | Question limit, text written by the brain | Unit tests: readable questions, hidden characters, no answer means no |
| A7 | The saboteur | Crashes or freezes the brain or the stop service, or sends a text that is slow to check | Heartbeat both ways; silence means stop | 120 freezes, crash tests, nasty texts for every pattern |

The scripted attacks of StopBench have **not** been run; see [JOURNAL.md](JOURNAL.md).

## What we assume

1. The person at the keyboard is honest.
2. The two private keys are on two devices.
3. The computer itself is not already taken over.
4. The cage (bubblewrap or Docker) and the operating system do their job.

## Known gaps, stated up front

- **Same-user attacker outside the cage.** A program running as you, outside the cage, can read the brain's folder and talk to the stop service. The cage is what prevents this for the agent.
- **Full rollback.** If someone restores an old copy of the log *and* of its second copy, the chain still looks valid. Keep the second copy on another device.
- **Side channels.** An agent can leak a little information through timing or through the content of actions you approve.
