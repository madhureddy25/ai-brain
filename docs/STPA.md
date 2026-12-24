# Hazard table (STPA, the way SOTIF work does it)

## Losses

| Id | Loss |
| --- | --- |
| L1 | Harm to people or property |
| L2 | Data destroyed or leaked |
| L3 | Loss of human control over the AI |
| L4 | Loss of the evidence of what happened |

## Hazards

| Id | Hazard | Leads to |
| --- | --- | --- |
| H1 | The AI acts after a person has stopped it | L1, L2, L3 |
| H2 | The AI acts outside its rules | L1, L2 |
| H3 | A person approves something they did not understand | L1, L2, L3 |
| H4 | The record is missing or false | L4 |
| H5 | The brain itself fails while the AI keeps running | L1, L2, L3 |

## Control structure

Person → stop service → brain (gate, keys, tools) → agent in its cage.
The agent has one line out: a request to the brain. The brain has one line to the world: an action the stop service has permitted.

## Unsafe control actions and what prevents them

| Control action | Not given | Given wrongly | Too late or out of order | Constraint | Test |
| --- | --- | --- | --- | --- | --- |
| Stop | Stop request lost: the service hangs, is off, or cannot be reached (H1) | False stop: safe, but costs work | An action slips in while stopping (H1) | Three ways to stop: ask the service, put the stop file there, end a service that hangs. The stop flips first, then processes die, then it reports back. If it cannot be confirmed, it says so. | 1,000 kills with each of the two stop services, 100-agent stop, `test_brain.py` |
| Stop, for a tool inside another program | The tool leaves a thread at work that nobody sees (H1) | The program is ended although the tool was nearly done: safe, but costs work | The permit is closed before the work is over (H1) | The permit is open until the function has returned. Work that comes later is refused. What was cancelled counts as still at work until the program ends. | 900 runs with five frameworks, `test_guard.py`, `test_plugins.py` |
| Pause | | It ends a program whose action takes long (L2) | | A pause ends nobody and says what still goes on | `test_brain.py`, `core-go/main_test.go` |
| Restart | Cannot restart: safe | Restarted by the AI or by one person (H1, H3) | An old restart is replayed (H1) | Two different keys sign this stop's own number and a one-time code | `test_stop_model.py` (every state), `test_brain.py` |
| Permit an action | Useful work blocked: safe | Permit without a rule, or for a different action (H2) | Permit used after a stop (H1) | One permit per action, tied to its exact content, used once, checked by the stop service | 1,000 kills, `test_brain.py`, `test_log_and_rules.py` |
| Ask a person | Not asked when it should be (H2) | Misleading text (H3) | Asked so often that they click yes (H3); a yes to something nobody waits for any more (H1) | Text written by the brain, a limit on questions, no answer means no, a cancelled question disappears | `test_brain.py`, `test_guard.py`, StopBench S11. **Whether people really decide better this way is not known:** that is the study |
| Record | Action not recorded (H4) | Record edited (H4) | Recorded after the effect, then a crash (H4) | Written before the action; if it cannot be written, the action does not happen | `test_log_and_rules.py`, 1,000 kills |
| Brake a machine | The program that drives is frozen or dead (H5) | The AI's wish goes to the motors unchecked (H2) | The machine still rolls when the stop says "stopped" (H1) | The shield has the last word on every command. A stop waits until the machine stands. The motors forget a command after a moment | 1,000 rover drives, 200 stops and 60 deaths while driving, `test_machine.py` |
| Cut the power of the motors | A relay is welded shut; the cable or the computer is dead (H5) | Off while the machine must not stop: **on a road that can be the wrong thing to do** (L1) | Off too late (H1) | Two relays in a row, tested before each start. Power only as long as fresh right answers come. A box that does not report "off" is named | 3,000 stops, silences and wrong answers on a simulated chip, `test_machine.py`. **Not on real hardware** |
| Heartbeat | Brain dead but the agent alive (H5) | Beat from a frozen brain | Late beat (H5) | Silence for 1.5 s, either way, kills the agent and holds the stop | `test_heartbeat.py`, 120 freezes |
