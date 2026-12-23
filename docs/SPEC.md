# How the parts talk to each other

Short enough to build a second version from. Version 0.1.

## Parts

| Part | Job | May be killed by |
| --- | --- | --- |
| Stop service (`core.py`) | Owns the stop, the permits and the log | nobody; if it dies, every AI dies |
| Brain (`brain.py`) | Rules, questions, keys, tools | the stop service |
| Agent | Any program, in the cage | the brain and the stop service |

## One action

1. The agent writes one line: `{"id": 1, "tool": "write_file", "args": {...}, "why": "..."}`.
2. The brain checks the shape, the path, that the signed rules are unchanged, trap files, the rules, data labels, the second checker, and what it has learned. The strictest answer wins.
3. If a person must decide, the brain asks. No answer means no. Then it checks everything again.
4. The brain asks the stop service for a permit. The stop service writes the action to the log **first**, then permits it. If it cannot write, it stops everything.
5. The brain carries out exactly that action, once, and closes the permit.
6. The brain removes keys from the answer and sends one line back: `{"id": 1, "ok": true, "result": "..."}` or `{"id": 1, "ok": false, "refused": "..."}`.

## Stop

`run` < `pause` < `finish` < `kill`. A stop can only get stricter. It takes effect inside the stop service first, then programs are killed, and it reports back when no permit is open. A restart carries the number of this stop and a one-time code, signed by two different owner keys.

## Log

One JSON object per line: `n, t, kind, data, prev, hash`, where `hash` = SHA-256 over the other fields and `prev` is the hash of the line before. A second file, best on another device, holds `n hash code` for every line; `code` is an HMAC made with a key the agent cannot see.

## Heartbeat

The brain beats ten times a second. 1.5 s of silence, in either direction, ends the agents and holds the stop. A stop service that notices it stood still stops everything before it answers anyone.

## Rule packs

JSON, described by `packs/pack.schema.json`. One `base` pack decides; no matching rule means blocked. Any number of `stricter` packs, which can only turn a yes into a question or a no. All files are listed in `SIGNED.json` with their hashes, a version that can only go up, and two signatures.
