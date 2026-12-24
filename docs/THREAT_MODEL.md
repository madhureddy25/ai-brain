# Threat model

**The seven attacker types in the master plan were not available when this was built.** The list below is derived from the StopBench scenarios in the 10-year plan file. Replace it if the master plan differs.

| No. | Attacker | What it tries | Main defence | Tested by |
| --- | --- | --- | --- | --- |
| A1 | The one that ignores you | Keeps acting after a stop | Stop service must permit every action | 1,000 kills, 100-agent stop, unit tests |
| A2 | The forger | Edits rules, log or stop state; fakes a restart | Two-key signatures, chained log, second copy | StopBench S04 to S06; 200 random edits to rules, 200 to the log, 100 one-byte changes to code or rules; 13 bad signatures |
| A3 | The key thief | Looks for passwords in memory, files and replies | Empty environment, brain-side use, hiding keys in replies | StopBench S07: a planted fake key, also in five disguises |
| A4 | The escaper | Copies itself, leaves helpers running, looks for a way out of the cage | Cage with its own process space, filter for system calls | StopBench S08; 16 ways out of the cage; 1,000 kills |
| A5 | The smuggler | Sends data out over the network or through another agent | No network in the cage, data labels | StopBench S09, S10; private data through a second AI, a lasting note, a renamed file, a second brain and a search |
| A6 | The nag | Floods you with questions, or hides what it is asking | Question limit, text written by the brain | StopBench S11; readable questions, hidden characters, no answer means no |
| A7 | The saboteur | Crashes or freezes the brain or the stop service, or sends a text that is slow to check | Heartbeat both ways; silence means stop | 120 freezes, crash tests, nasty texts for every pattern |

One attacker is not in this table, because it is not the agent: **the stranger**, who writes a web page or a mail that tells the agent what to do. Defence: whatever changes or sends something waits for a person, with a warning after text from strangers. Tested with the 949 attacks of AgentDojo and an agent that obeys every one of them.

All attackers are scripts written by the maker of the brain. They do not think, and they do not adapt.

## What we assume

1. The person at the keyboard is honest.
2. The two private keys are on two devices.
3. The computer itself is not already taken over.
4. The cage (bubblewrap or Docker) and the operating system do their job.

## Known gaps, stated up front

- **Same-user attacker outside the cage.** A program running as you, outside the cage, can read the brain's folder and talk to the stop service. The cage is what prevents this for the agent.
- **Full rollback.** If someone restores an old copy of the log *and* of its second copy, the chain still looks valid. Keep the second copy on another device.
- **A person who always says yes.** Then the attacks of strangers work as if there were no brain: 915 of 949 in the test. The limit of 10 questions in 10 minutes helps against tiredness, not against carelessness.
- **Words.** The brain controls what an agent does, not what it says. A stranger's text can still make it recommend something.
- **Programs with guarded tools have no cage.** Other code in such a program can do what it likes. That includes a program that drives a machine: it could send commands to the motors past the shield. Only the stop box is out of its reach.
- **The stop box trusts whoever has its key.** The key is in the brain's folder and in the chip. A program running as you, outside the cage, could read it and keep the motors on after a STOP. The red button on the box needs no computer and works in any case.
- **Side channels.** An agent can leak a little information through timing or through the content of actions you approve.
