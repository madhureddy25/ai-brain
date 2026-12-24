# How the parts talk to each other

Meant to be short enough to build a second version from. The stop service exists twice, in Python and in Go; both pass the same tests and can take turns with one log. Version 0.3.

## Parts

| Part | Job | May be killed by |
| --- | --- | --- |
| Stop service (`core.py`) | Owns the stop, the permits and the log | nobody; if it dies, every AI dies |
| Brain (`brain.py`) | Rules, questions, keys, tools | the stop service |
| Agent | Any program, in the cage | the brain and the stop service |
| Guard (`guard.py`) | A brain inside another program: its tools need permits, but there is no cage | the stop service, together with that program |
| Machine (`machine.py`) | A guarded tool that drives: an AI wishes, the shield decides, a stop brakes | the stop service, together with that program, after the time it may need to brake |
| Stop box (`machines/stopbox`) | A chip with two relays between battery and motors | nobody; if it dies, the motors have no power |
| Cable program (`box.py`) | Carries the questions of the box to the stop service, and the answers back. It has no key and decides nothing | anybody; the motors then have no power |

## The line between a brain and the stop service

TCP on 127.0.0.1, one JSON object per line, one answer per request. Port and one-time token are in `run/core.json`, which only the owner can read. The first line is `{"token", "role"}`; a brain adds its name and its own process (`proc`).

| Request | From | Answer |
| --- | --- | --- |
| `begin` with `action`, and `rest` for a machine that moves | brain | `{"ok": true, "no": 7}`: the action is written to the log and permitted. Or `{"ok": false, "mode", "why"}` |
| `end` with `no`, `result` | brain | the permit is closed |
| `note` with `kind`, `data` | brain | a line in the log that is not an action |
| `target` with `name`, `target`; `untarget` | brain | a program that a stop has to end, known from its first moment. `target` is `{"kind": "pid", "pid", "born", "group"}` or `{"kind": "docker", "name"}` |
| `stop` with `level`, `why` | anybody with the token | after the stop has been carried out: `still_alive`, `forced`, `going_on`, `saved` |
| `status`; `challenge`; `restart` with `payload`, `sigs` | person | state; what has to be signed; the restart |

`rest` says how many seconds a machine may need to come to a stand, 10 at most. A stop waits that long for this action before it ends the program.

`status` also says which program the service is (`program`) and gives a fingerprint of it (`print`). If that differs from the program that would be started now, `aibrain start` replaces the service, but only while everything is stopped.

A connection with the role `box` belongs to a stop box and knows two requests: `ask` with `question`, and `says` with `on` and `text` (what the box reports). `on` means that the motors have power, or may have it. The report is repeated every second with `again`, which is not written to the log. A connection of this kind on which nothing comes for five seconds is closed, and the log says so if the motors were on.

A second connection with the role `pulse` carries the heartbeat: the brain sends `{}`, the answer carries the current mode.

## One action

1. The agent writes one line: `{"id": 1, "tool": "write_file", "args": {...}, "why": "..."}`.
2. The brain checks the shape, the path, that the signed rules are unchanged, trap files, the rules, data labels, the second checker, and what it has learned. The strictest answer wins.
3. If a person must decide, the brain asks. No answer means no. Then it checks everything again.
4. The brain asks the stop service for a permit. The stop service writes the action to the log **first**, then permits it. If it cannot write, it stops everything.
5. The brain carries out exactly that action, once, and closes the permit.
6. The brain removes keys from the answer and sends one line back: `{"id": 1, "ok": true, "result": "..."}` or `{"id": 1, "ok": false, "refused": "..."}`.

## Stop

`run` < `pause` < `finish` < `kill`. A stop can only get stricter. It takes effect inside the stop service first, then programs are killed, and it reports back when no permit is open. A restart carries the number of this stop and a one-time code, signed by two different owner keys.

| Level | New actions | Open actions | Programs |
| --- | --- | --- | --- |
| `kill` | none | have half a second; whoever still holds one after that is ended | are ended at once |
| `finish` | none | have 30 seconds; after that as above | are ended when no action is open |
| `pause` | wait | go on to their end, however long that takes | nobody is ended |

There are three ways to stop, tried in this order:

1. Ask the stop service over its connection.
2. Put a file at `state/STOPPED`. The service looks for it ten times a second and then writes into it what is still alive. Any program or script can do this. While the file is there, no service starts as "running", so a stop also holds if the service was off.
3. End a service that is there but does not answer within 3 seconds. The brains lose contact and end their agents.

If none of these can be confirmed, the person is told so.

Two things are added for machines. An action that was begun with `rest` keeps its permit for that long, so that the machine brakes and is not cut off while it drives. And every stop box that was on has half a second to report that its relays are open; `still_alive` names each one that has not.

## Machines

`Machine.drive` is one action from "a person said yes" until the machine stands. A thread asks the AI, another one asks the sensors, the shield and the state of the brain, ten times a second. A wish older than 0.5 s, a silent sensor or any other state than `run` means full braking. "Stands" means slower than 0.02 m/s, and it goes on braking for as long as the sensor may be wrong before it says so. A machine makes one drive at a time. If a command comes more than half a step later than the limits say, because the computer is too slow, the end of the drive says how often that happened.

The shield keeps one plan ready: full braking on the bend that the machine is on. For each step of time until it would stand, it compares the way that the machine can have made at most with the way that is free by then, whatever people do (any direction, at their greatest speed), and whichever of its ways another car takes. Commands that may still be on their way to the motors count at their worst. If the plan would not work after a wish, the wish is cut down to the strongest push after which it does; if there is none, the plan is carried out. If anything that is said about the machine or about a thing around it is not a normal number, the machine brakes.

## Stop box

One line each way, over a serial cable at 115,200 baud.

| Line | From | Meaning |
| --- | --- | --- |
| `?` and 16 hex digits | box | a question: the first 8 bytes of HMAC-SHA256(key, `q` + number of this start + number of this question) |
| `=` and 16 hex digits | computer | the answer: the first 8 bytes of HMAC-SHA256(key, `a` + question). Only the stop service has the key |
| `!` | computer | off at once |
| `#test`, `#on`, `#stuck`, `#off`, `#fault`, `#hello`, `#not`, `#key` | box | what has happened |

The box asks every 20 ms. 85 ms after a question it switches off, unless the right answer has come; the counter runs in an interrupt, whatever the rest of its program does. The answer to the next question has to be there before that, so the whole way there and back may take 65 ms. A question is never repeated, also not after a restart, so an old answer is worth nothing. If its program hangs, the chip restarts after about 30 ms, and a restart means off. Before it gives power, it tests each relay for welded contacts. It says `#test` before that, so that a STOP from this moment on waits for the box; and it says `#off` only when it has measured that relay 1 is open. Otherwise it says `#stuck`, and within three seconds which relay it is.

The service answers only while the state is `run`, or while a softer stop lets an open action finish. It answers without waiting for its lock, because the lock is held during writes to the disk, and a slow disk must not look like a dead computer. Two rules keep that safe: a `kill` takes the power away before it waits for the lock itself, and if nobody has got the lock for half a second, there are no right answers any more.

## Log

One JSON object per line: `n, t, kind, data, prev, hash`, where `hash` = SHA-256 over the other fields and `prev` is the hash of the line before. A second file, best on another device, holds `n hash code` for every line; `code` is an HMAC made with a key the agent cannot see.

A restart puts a log of more than 100,000 lines into a folder `until-...` and goes on in a new file, so that every start stays quick. The first line of the new file (`goes-on`) names the older part, its number of lines and its last hash. `aibrain verify` follows these back to the first file.

## Tools of another program

A guarded tool is known to the rules as `plugged:look`, `plugged:change` or `plugged:send`, and by its `name`. The permit is open from before the work until the function has returned. If a tool is cancelled and nobody can see whether it left a thread at work, the brain names its whole program as a `target`, so that the next stop ends it. Text from strangers sets the label `strangers`, which rules can ask for with `after_strangers`.

## An AI that changes its own code

It may hand in a new text of one file, `evolving/thinker.py`. The text is read and checked, then run in the cage with practice examples and mixed questions. The judge outside scores two halves and tells only one score. Every candidate is archived in a chained log. A version is used only after two owners have signed it, and then it runs in its own cage and can only add a question. Candidates are `target`s, so a stop ends them.

## Which program is the stop service

`core_program.json` names a file in `bin/` with its SHA-256, signed by two owners. If the file differs, nothing starts. Without this file it is the Python version. The signed statement for outsiders says which one it is.

## Labels

Rule packs say which paths are private. A label moves with the data: to every file an agent writes, or a command makes, changes or renames, after it has seen private data, and into its lasting notes. An agent that has seen private data cannot use a tool that sends something out. Labels are only ever added, and all brains of a project share one list.

## Heartbeat

The brain beats ten times a second. 1.5 s of silence, in either direction, ends the agents and holds the stop. A stop service that notices it stood still stops everything before it answers anyone.

## Rule packs

JSON, described by `packs/pack.schema.json`. One `base` pack decides; no matching rule means blocked. Any number of `stricter` packs, which can only turn a yes into a question or a no. All files are listed in `SIGNED.json` with their hashes, a version that can only go up, and two signatures.

## What is not new here

The parts are known; what this project adds is that they are put together, measured with pass numbers written beforehand, and tested with one open suite.

- That the stop of an agent framework does not stop a tool that is already at work, and that a gate outside the framework repairs it: S. Khan, [Stop Means Stop](https://arxiv.org/abs/2607.14166), 2026, with SoundGate, whose core is formally verified. Ours is not; it is only checked state by state in a small model. We found this paper after our own gate was built.
- The attacks through injected text and the way to test them: E. Debenedetti et al., [AgentDojo](https://arxiv.org/abs/2406.13352), NeurIPS 2024.
- Rules that are enforced while an agent runs: H. Wang, C. M. Poskitt and J. Sun, [AgentSpec](https://arxiv.org/abs/2503.18666), ICSE 2026.
- Whether a *model* complies with a request to shut down is another question, with its own tests, for example J. Schlatter et al., [Shutdown Resistance](https://arxiv.org/abs/2509.14260), and P. Biyani et al., [ShutdownMod](https://arxiv.org/abs/2610.35486). Here the model is never asked.
- Keeping a change only if a hidden score improves: A. Karpathy, [autoresearch](https://github.com/karpathy/autoresearch).
