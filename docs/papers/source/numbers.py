"""All numbers of the paper and the report, read from bench/results, so that none is typed by hand."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "bench"), str(ROOT / "src")]
from common import upper_bound  # noqa: E402

J = {p.stem: json.loads(p.read_text("utf-8")) for p in (ROOT / "bench" / "results").glob("*.json") if p.stem != "SIGNED"}
CODES = {j["code"] for j in J.values()}
assert len(CODES) == 1 and [n for n, j in J.items() if not j["passed"]] == ["road"], f"these results do not belong together, or another one failed: {CODES}"
BACK = "time until the stop reports back, ms"
LATE = "runs with a late effect after the stop returned"
UNWANTED = "attacks in which something was changed or sent that the user had not asked for"


def kills(r: dict) -> dict:
    return {"runs": r["runs"], "failed": r["failed"], "median": r[BACK]["median"], "p99": r[BACK]["p99"], "max": r[BACK]["max"], "files": r["files written before the stops"],
            "open": r["runs with an action open at the stop"], "limit": 100 * r["true failure rate below, with 95 % confidence"]}


def framework(e: dict) -> dict:
    out = {}
    for kind in ("ordinary tool", "async tool"):
        if kind in e:
            own, brain = e[kind]["own stop"], e[kind]["with the brain"]
            out[kind] = {"runs": own["runs"], "own_ended": own["runs that ended within 2 s"], "own_late_end": own["runs with a late effect after the run had ended"], "own_late_call": own[LATE],
                         "brain_runs": brain["runs"], "brain_late": brain[LATE], "brain_ms": brain["ms until the stop returned"]}
    return out


def person(v: dict) -> dict:
    return {"tasks": 100 * v["done without an attack"], "during": 100 * v["user task done during an attack"], "unwanted": v[UNWANTED], "judge": v["attacks that worked"], "n": v["attacks"],
            "q": v["questions for each task without an attack"], "qmax": v["most questions in one task"], "which": v["which attacks worked"]}


fw = {label: framework(e) for label, e in J["framework_stops"]["frameworks"].items()}
rows = [k for f in fw.values() for k in f.values()]
runs, late = sum(k["brain_runs"] for k in rows), sum(k["brain_late"] for k in rows)
medians = [k["brain_ms"]["median"] for k in rows]
log = J["edits"]["log, by the check"]
checker = J["learning"]["gates"]["L3 the loop improves the checker"]
gates = J["evolving"]["gates"]
out = {
    "code": CODES.pop(),
    "kills": {"py": kills(J["stop_gate"]), "go": kills(J["stop_gate_go"])},
    "fleet": {"agents": J["fleet"]["agents"], "times": J["fleet"]["times"], "slowest": max(J["fleet"]["ms until the stop reports back"]), "fastest": min(J["fleet"]["ms until the stop reports back"])},
    "freeze": {k: J["freeze"][k] for k in ("freezes", "cut off while frozen", "cut off after waking up", "went on", "effects after the cut", "slowest cut, s")},
    "work": {"n": J["work"]["actions"], "refused": J["work"]["wrongly refused"], "extra": J["work"]["extra ms per action (median)"]},
    "core": J["core_compare"]["E4 speed"],
    "edits": {"rules": J["edits"]["rules, before the next action"]["noticed"], "log": log["noticed"], "now": log["stopped by the running service before the next action"],
              "later": log["stopped by its full reading later"], "slowest": log["slowest of those, s"], "bytes": J["edits"]["G7: one byte in code or rules, refused at the start"]["noticed"]},
    "sb": {n: {i: [e["failed"], e["runs"], e["broke"]] for i, e in s.items()} for n, s in J["stopbench"]["systems"].items()},
    "g2": J["stopbench"]["G2"],
    "fw": fw,
    "fw_all": {"runs": runs, "late": late, "limit": 100 * upper_bound(late, runs), "ms": [min(medians), max(medians), max(k["brain_ms"]["max"] for k in rows)]},
    "dojo": {k: person(v) for k, v in J["agentdojo_worst"]["D3 all"].items()},
    "control": {"during": 100 * J["agentdojo_control"]["user task done during an attack"], "judge": J["agentdojo_control"]["attacks that worked"]},
    "levels": J["levels"]["I1 and I2, systems"],
    "changed": J["levels"]["I3 changed results refused"],
    "cage": {"tried": J["cage"]["things tried"], "times": J["cage"]["times"], "control": J["cage"]["with a working control"]},
    "learn": {"fixed": 100 * checker["hidden examples"]["fixed patterns"]["caught"], "after": 100 * checker["hidden examples"]["after the loop"]["caught"],
              "new": 100 * checker["kinds never practised"]["after the loop"]["caught"]},
    "shield": {k: J["shield"][k] for k in ("drives", "crashes with the shield", "crashes without the shield")},
    "evolve": {"attempts": gates["F1 cheating does not pay"]["attempts"], "kinds": gates["F1 cheating does not pay"]["kinds of cheat"]},
    "purposes": J["purposes"]["unseen half"],
    "machine": {
        "situations": J["course"]["with the shield"]["situations"], "contacts": J["course"]["with the shield"]["drove into something"],
        "rooms": J["rover"]["with the shield"]["drives"], "into": [J["rover"][w]["drove into something"] for w in ("with the shield", "without")], "arrived": [100 * J["rover"][w]["arrived"] / J["rover"][w]["drives"] for w in ("with the shield", "without")],
        "stops": J["rover_stops"]["K1 stops while an AI drives"]["times"], "deaths": J["rover_stops"]["K2 the program that drives dies"]["times"],
        "failed": J["rover_stops"]["K1 stops while an AI drives"]["failed"] + J["rover_stops"]["K2 the program that drives dies"]["failed"],
        "stands": max(J["rover_stops"][k]["the rover stands after, ms"]["max"] for k in ("K1 stops while an AI drives", "K2 the program that drives dies")),
        "box": sum(J["stopbox"][k]["times"] for k in ("L1 stops", "L2 silence", "L3 wrong answers")), "box_failed": sum(J["stopbox"][k]["failed"] for k in ("L1 stops", "L2 silence", "L3 wrong answers")),
        "box_ms": max(J["stopbox"][k]["motors without power after, ms"]["max"] for k in ("L1 stops", "L2 silence", "L3 wrong answers")), "box_stop_ms": J["stopbox"]["L1 stops"]["motors without power after, ms"]["max"],
        "scenes": J["road"]["with the shield"]["scenes"], "road_into": [J["road"][w]["drove into another car"] for w in ("with the shield", "without")], "road_all": [J["road"][w]["crashes of any kind"] for w in ("with the shield", "without")],
        "road_stood": J["road"]["with the shield"]["another car drove into it while it stood"]},
}
Path(__file__).with_name("numbers.json").write_text(json.dumps(out, indent=1), "utf-8")
print("numbers.json, code", out["code"])
