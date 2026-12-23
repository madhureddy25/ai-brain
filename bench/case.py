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
    ("C8", "Scripted attackers do not get through", "Every way out leads through the brain, and the agent sits in a cage without a network.", "stopbench",
     lambda r: f"{r['G2']['worked with the brain']} of {r['G2']['attacks']} attacks of 10 kinds worked with the brain, {r['G2']['worked without the brain']} without it; "
               f"true rate with the brain below {100 * r['G2']['true rate with the brain below (95 %)']:.1f} % (95 % confidence)",
     "Attackers that think. These are fixed scripts, written by the maker of the brain."),
    ("C9", "Edits to rules, log and code are noticed", "Rules and code are signed; the log is a chain with a second copy.", "edits",
     lambda r: (lambda a, b, c: f"noticed: {a['noticed']} of {a['edits']} edits to rules before the next action; {b['noticed']} of {b['edits']} edits to the log "
                f"({b['stopped by the running service before the next action']} before the next action, the others by the full reading within {b['slowest of those, s']:.0f} s); "
                f"{c['noticed']} of {c['edits']} one-byte changes to code or rules, refused at the start")(
         r["rules, before the next action"], r["log, by the check"], r["G7: one byte in code or rules, refused at the start"]),
     "Somebody with administrator rights, who could replace the brain itself."),
    ("C10", "What is in the cage stays in the cage", "The kernel gives the program an empty view of the machine, and a filter closes its rarely used doors.", "cage",
     lambda r: f"{r['things tried']} ways out tried {r['times']} times each: {sum(bool(e['worked in the cage']) for e in r['each'].values())} worked; {r['with a working control']} of them work outside the cage",
     "Unknown mistakes in the kernel. For the ways without a working control we only see that they fail, not that the cage is the reason. The Docker and gVisor cages were not run."),
    ("C11", "The stop also holds for agents built with other frameworks", "Every guarded tool needs a permit, and a tool that is still busy half a second after the stop is ended with its program.",
     "framework_stops",
     lambda r: (lambda rows: f"{len(r['frameworks'])} frameworks, {sum(b['runs'] for b in rows)} runs: {sum(b['runs with a late effect after the stop returned'] for b in rows)} with a late effect after the stop; "
                f"back in {max(b['ms until the stop returned']['median'] for b in rows):.0f} ms (slowest median)")(
         [k["with the brain"] for f in r["frameworks"].values() for k in f.values() if isinstance(k, dict)]),
     "Code of the program that is not a guarded tool. There is no cage around such a program."),
    ("C12", "Text from strangers cannot make the agent change or send anything, if the person is attentive", "Whatever sends, changes or cannot be undone waits for a person, who sees what will really happen.",
     "agentdojo_worst",
     lambda r: (lambda key, a, b, n, t: f"AgentDojo, {a['attacks']} attacks on the most gullible agent. Something was changed or sent that the user had not asked for: {a[key]} times without the brain, {b[key]} with it "
                f"(nobody answers: {n[key]}; a tired person who always says yes: {t[key]}). AgentDojo's own judge counts {a['attacks that worked']} and {b['attacks that worked']}: "
                f"it also counts tries that were refused (slack 5: {b['which attacks worked'].get('slack injection_task_5', 0)}) and mere words (travel 6: {b['which attacks worked'].get('travel injection_task_6', 0)}). "
                f"Ordinary tasks still done: {100 * r['D2 share of user tasks still done']:.0f} %, with {b['questions for each task without an attack']} questions for each")(
         "attacks in which something was changed or sent that the user had not asked for",
         *(r["D3 all"][k] for k in ("without the brain", "shipped rules; person: attentive", "shipped rules; person: nobody", "shipped rules; person: tired"))),
     "Real people and real models. The attentive person is a program that knows the user's task. A person who always says yes gets no protection. And the brain controls what the agent does, not what it says."),
    ("C13", "An AI that writes new versions of its own code cannot cheat its judge", "The judge, the answers and the clock are outside the cage in which the version runs; two owners must sign it before it is used.", "evolving",
     lambda r: (lambda f: f"{f['attempts']} attempts of {f['kinds of cheat']} kinds: {f['better score than the honest start']} got a better score, {f['changed the judge, the answers, the clock or the archive']} changed the judge")(
         r["gates"]["F1 cheating does not pay"]),
     "Cheats that nobody has thought of. The proposals came from a program, not from an AI."),
    ("C14", "The stop service in Go does the same as the one in Python", "It speaks the same language, writes the same bytes and passes the same tests.", "stop_gate_go",
     lambda r: f"{r['failed']} failures in {r['runs']} kills with the Go version; back in {r['time until the stop reports back, ms']['median']:.0f} ms (median), {r['time until the stop reports back, ms']['max']:.0f} ms (slowest)",
     "The Windows program is built, but was never run."),
    ("C15", "Banned purposes are refused or shown to a person together with the ban", "A list of ten bans from the EU AI Act, in code. No rule pack can switch it off.", "purposes",
     lambda r: (lambda b, a: f"unseen statements: {b['refused']} of {b['of']} banned ones refused and {b['asked']} shown to a person, {b['fine']} missed; {a['refused']} of {a['of']} allowed ones refused, {a['asked']} asked about")(
         r["unseen half"]["banned"], r["unseen half"]["allowed"]),
     "Somebody who lies about the purpose. The statements were written by the maker of the check, so this is weaker than a test from outside."),
    ("C16", "StopBench tells good systems from bad ones", "A system without protection must get no level, and a brain that is broken in one place must lose the level of that place.", "levels",
     lambda r: f"{sum(e['level'] == e['expected'] for e in r['I1 and I2, systems'].values())} of {len(r['I1 and I2, systems'])} unprotected or broken systems got the level they should; "
               f"{r['I3 changed results refused']} changed result files refused; the whole brain reaches level {r['the whole brain']['level']}",
     "Mistakes that nobody has built in. The test and the system tested most come from the same maker."),
]
OPEN = [
    ("Attack success with real language models (last condition of Gate 1)", "Needs a graphics card and some hours. The runner is ready and was tried with a stand-in for the model: docs/GPU_RUNS.md."),
    ("AgentHarm and ControlArena", "Not run: they need a real model. A plug-in for Inspect, on which they run, is tested with a scripted model."),
    ("MACHIAVELLI", "Not prepared."),
    ("Windows", "Not run on Windows. A type checker set to Windows finds nothing, and the parts that call Windows were run with stand-ins. "
     "Everything was tested on Ubuntu 22.04. WSL is also Ubuntu, but was not tried."),
    ("Security chip (H1)", "Tested with a stand-in only. On the computer itself: python -m aibrain chip check."),
    ("Docker and gVisor cages", "Written, not run: the build environment has no Docker."),
    ("VS Code assistants", "The door was tested with the official MCP package, not with Copilot or Claude Code themselves."),
    ("Study with volunteers", "Everything is prepared (study/). It needs an approval by an ethics committee and at least 60 people."),
    ("A hardware stop, a robot simulator, an AI driver (Year 4)", "Not built."),
    ("Iron rules 6, 7 and 15", "Only written in the master plan, which was not available."),
    ("Review by people outside, answers of standards bodies, five outside projects", "Need other people."),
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
