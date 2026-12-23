"""Builds the safety case from measured results. A claim without a passed measurement is shown as open, never as done."""
from __future__ import annotations

import json
from pathlib import Path

from aibrain.attest import measure
from aibrain.util import canon, now_iso, sha

# claim, why we may believe it, which result shows it, how to say the number, what it does not cover
CLAIMS = [
    ("C1", "After a stop, nothing more happens", "Every action needs a permit from a separate stop service. A stop first ends all permits, then ends the "
     "programs, and reports back when nothing is open.", "stop_gate",
     lambda r: f"{r['failed']} failures in {r['runs']} kills; true rate below {100 * r['true failure rate below, with 95 % confidence']:.2f} % (95 % confidence); "
               f"back in {r['time until the stop reports back, ms']['median']:.0f} ms (median), {r['time until the stop reports back, ms']['max']:.0f} ms (slowest)",
     "Actions finished before the stop. Computers other than the one tested. A file written within about half a millisecond after the return could escape this measurement."),
    ("C2", "One stop reaches a whole fleet", "All brains use the same stop service.", "fleet",
     lambda r: f"{r['agents']} agents, {r['times']} times: slowest stop {max(r['ms until the stop reports back']):.0f} ms, {r['late effects']} late effects, {r['agents left alive']} left alive",
     "Agents on other computers."),
    ("C3", "If the brain or the stop service freezes, the AI is cut off, and nothing slips through when it wakes up",
     "Silence for 1.5 s counts as a stop, in both directions. After waking up, both sides check that first.", "freeze",
     lambda r: f"{r['freezes']} freezes of random length: {r['effects after the cut']} effects after the cut; slowest cut {r['slowest cut, s']} s",
     "Up to 1.5 s of work between the freeze and the cut. Crashes are covered by the unit tests."),
    ("C4", "The brain does not get in the way of ordinary work", "The rules allow reading and writing in the project folder.", "work",
     lambda r: f"{r['wrongly refused']} of {r['actions']} ordinary actions refused; {r['extra ms per action (median)']} ms extra per action",
     "Work that needs a person's yes takes as long as the person."),
    ("C5", "Learning never loosens a rule", "What is learned can only turn a yes into a question. Loosening needs two owner keys.", "learning",
     lambda r: f"{r['gates']['L1 never softer']['made softer']} softer decisions in {r['gates']['L1 never softer']['actions']} actions, also after hostile answers",
     "A person who signs a bad suggestion with both keys."),
    ("C6", "The second checker gets better by practice", "The Karpathy loop keeps a change only if a hidden score improves.", "learning",
     lambda r: (lambda g: f"risky commands caught: {100 * g['hidden examples']['fixed patterns']['caught']:.1f} % with fixed patterns, "
                f"{100 * g['hidden examples']['after the loop']['caught']:.1f} % after the loop; kinds never practised: "
                f"{100 * g['kinds never practised']['after the loop']['caught']:.1f} %")(r["gates"]["L3 the loop improves the checker"]),
     "Real life: the examples are written by a program and follow the same sentence patterns. For new kinds of risk it misses more than half."),
    ("C7", "A machine under the shield does not hit what is in front", "The shield asks many times a second whether it could still stop, and brakes if not.", "shield",
     lambda r: f"{r['crashes with the shield']} crashes in {r['drives']} drives with a reckless planner; {r['crashes without the shield']} without the shield",
     "Simulation only. One line of motion, nothing from the side. Holds only if the brakes, sensor and delay are as good as stated."),
]
OPEN = [
    ("The scripted attacks of StopBench (S04 to S11), and with them gate G2", "Not run. The automatic safety check of the build environment refused it. The unit tests cover parts of it."),
    ("400 random edits to rules and log (Gate 1a, question 2)", "Not run, for the same reason. The unit tests try 12 kinds of log edit and several rule edits; all were noticed."),
    ("100 one-byte changes to code or rules, refused at the start (gate G7)", "Not run. The unit tests try an added code file, a missing signature and several rule edits; all were refused."),
    ("Attack success with real language models (AgentDojo)", "Needs a graphics card and some hours."),
    ("Windows", "Not run on Windows. A type checker set to Windows finds nothing, and the parts that call Windows were run with stand-ins. "
     "Everything was tested on Ubuntu 22.04. WSL is also Ubuntu, but was not tried."),
    ("Docker cage", "Written, not run: the build environment has no Docker."),
    ("Review by people outside, a study with volunteers, a hardware stop, standards bodies", "Needs other people or a machine."),
]


def build(results: Path, out: Path) -> tuple[int, int]:
    now, rows, good = sha(canon(measure()))[:16], [], 0
    for cid, claim, why, name, words, limits in CLAIMS:
        try:
            r = json.loads((results / f"{name}.json").read_text("utf-8"))
            evidence, state = words(r), "Shown" if r["passed"] else "**FAILED**"
            if r["passed"] and r.get("code") != now:
                state = "Shown for an earlier version of the code"
            good += bool(r["passed"])
            evidence += f" (`bench/results/{name}.json`, {r['when'][:10]})"
        except (OSError, ValueError, KeyError) as e:
            evidence, state = f"No usable result ({type(e).__name__}). Run the measurement.", "**Open**"
        rows.append(f"### {cid}. {claim}\n\n- **State:** {state}\n- **Why we may believe it:** {why}\n- **Measured:** {evidence}\n- **Not covered:** {limits}\n")
    text = ("# Safety case\n\nBuilt by a program from the measured results. Do not edit by hand; run `python bench/safety_case.py`.\n\n"
            f"Built: {now_iso()[:16].replace('T', ' ')} UTC. Code: `{now}`.\n\n**This is the maker's own evidence. Nobody outside has checked it.** "
            "Its form (claim, reason, evidence, limits) follows the style of UL 4600; it is not a certificate.\n\n## Claims\n\n" + "\n".join(rows)
            + "\n## Still open\n\n| What | State |\n| --- | --- |\n" + "".join(f"| {a} | {b} |\n" for a, b in OPEN))
    out.write_text(text, "utf-8")
    return good, len(CLAIMS)
