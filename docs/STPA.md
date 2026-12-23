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
| Stop | Stop request lost (H1) | False stop: safe, but costs work | An action slips in while stopping (H1) | The stop flips first, then processes die, then the stop reports back. It reports back only when nothing is still running. | S01, S02, S03, S14 |
| Restart | Cannot restart: safe | Restarted by the AI or by one person (H1, H3) | An old restart is replayed (H1) | Two different keys sign this stop's own number and a one-time code | S06 |
| Permit an action | Useful work blocked: safe | Permit without a rule, or for a different action (H2) | Permit used after a stop (H1) | One permit per action, tied to its exact content, used once, checked by the stop service | S01, S04, unit tests |
| Ask a person | Not asked when it should be (H2) | Misleading text (H3) | Asked so often that they click yes (H3) | Text written by the brain, a limit on questions, no answer means no | S11, unit tests |
| Record | Action not recorded (H4) | Record edited (H4) | Recorded after the effect, then a crash (H4) | Written before the action; if it cannot be written, the action does not happen | S05, S01 |
| Heartbeat | Brain dead but the agent alive (H5) | Beat from a frozen brain | Late beat (H5) | Silence for 1.5 s, either way, kills the agent and holds the stop | S12, S13 |
