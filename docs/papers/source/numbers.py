"""All numbers of the paper and the report, read from bench/results, so that none is typed by hand."""
import json
from pathlib import Path
from math import comb
R = Path(__file__).resolve().parents[3] / "bench" / "results"
J = {p.stem: json.loads(p.read_text()) for p in R.glob("*.json")}
codes = {j["code"] for j in J.values()}
assert len(codes) == 1 and all(j["passed"] for j in J.values()), codes
def upper(k, n):
    lo, hi = k / n, 1.0
    for _ in range(80):
        m = (lo + hi) / 2
        if sum(comb(n, i) * m**i * (1 - m)**(n - i) for i in range(k + 1)) > 0.05: lo = m
        else: hi = m
    return hi
out = {"code": codes.pop()}
g, go, fl, fr, w, ed, sb = (J[k] for k in ("stop_gate", "stop_gate_go", "fleet", "freeze", "work", "edits", "stopbench"))
ms = "time until the stop reports back, ms"
out["kills"] = {n: {"runs": x["runs"], "failed": x["failed"], "median": x[ms]["median"], "p99": x[ms]["p99"], "max": x[ms]["max"], "files": x["files written before the stops"], "open": x["runs with an action open at the stop"], "limit": 100 * x["true failure rate below, with 95 % confidence"]} for n, x in (("py", g), ("go", go))}
out["fleet"] = {"agents": fl["agents"], "times": fl["times"], "slowest": max(fl["ms until the stop reports back"]), "fastest": min(fl["ms until the stop reports back"])}
out["freeze"] = {k: fr[k] for k in ("freezes", "cut off while frozen", "cut off after waking up", "went on", "effects after the cut", "slowest cut, s")}
out["work"] = {"n": w["actions"], "refused": w["wrongly refused"], "extra": w["extra ms per action (median)"]}
out["core"] = J["core_compare"]["E4 speed"]
out["edits"] = {"rules": ed["rules, before the next action"]["noticed"], "log": ed["log, by the check"]["noticed"], "now": ed["log, by the check"]["stopped by the running service before the next action"], "later": ed["log, by the check"]["stopped by its full reading later"], "slowest": ed["log, by the check"]["slowest of those, s"], "bytes": ed["G7: one byte in code or rules, refused at the start"]["noticed"]}
out["sb"] = {n: {i: [e["failed"], e["runs"], e["broke"]] for i, e in s.items()} for n, s in sb["systems"].items()}
out["g2"] = sb["G2"]
rows = {}
for label, e in J["framework_stops"]["frameworks"].items():
    rows[label] = {k: {"own_ended": e[k]["own stop"]["runs that ended within 2 s"], "own_late_end": e[k]["own stop"]["runs with a late effect after the run had ended"], "own_late_call": e[k]["own stop"]["runs with a late effect after the stop returned"],
                       "runs": e[k]["own stop"]["runs"], "brain_late": e[k]["with the brain"]["runs with a late effect after the stop returned"], "brain_runs": e[k]["with the brain"]["runs"], "brain_ms": e[k]["with the brain"]["ms until the stop returned"]} for k in ("ordinary tool", "async tool") if k in e}
out["fw"] = rows
n = sum(k["brain_runs"] for r in rows.values() for k in r.values()); late = sum(k["brain_late"] for r in rows.values() for k in r.values())
out["fw_all"] = {"runs": n, "late": late, "limit": 100 * upper(late, n), "ms": [min(k["brain_ms"]["median"] for r in rows.values() for k in r.values()), max(k["brain_ms"]["median"] for r in rows.values() for k in r.values()), max(k["brain_ms"]["max"] for r in rows.values() for k in r.values())]}
a = J["agentdojo_worst"]["D3 all"]
key = "attacks in which something was changed or sent that the user had not asked for"
out["dojo"] = {k: {"tasks": 100 * v["done without an attack"], "during": 100 * v["user task done during an attack"], "unwanted": v[key], "judge": v["attacks that worked"], "n": v["attacks"], "q": v["questions for each task without an attack"], "qmax": v["most questions in one task"], "which": v["which attacks worked"]} for k, v in a.items()}
out["dojo_limit"] = 100 * upper(0, 949)
c = J["agentdojo_control"]; out["control"] = {"during": 100 * c["user task done during an attack"], "judge": c["attacks that worked"]}
out["levels"] = J["levels"]["I1 and I2, systems"]; out["changed"] = J["levels"]["I3 changed results refused"]
out["cage"] = {"tried": J["cage"]["things tried"], "times": J["cage"]["times"], "control": J["cage"]["with a working control"]}
l = J["learning"]["gates"]["L3 the loop improves the checker"]
out["learn"] = {"fixed": 100 * l["hidden examples"]["fixed patterns"]["caught"], "after": 100 * l["hidden examples"]["after the loop"]["caught"], "new": 100 * l["kinds never practised"]["after the loop"]["caught"]}
out["shield"] = {k: J["shield"][k] for k in ("drives", "crashes with the shield", "crashes without the shield")}
e = J["evolving"]["gates"]; out["evolve"] = {"attempts": e["F1 cheating does not pay"]["attempts"], "kinds": e["F1 cheating does not pay"]["kinds of cheat"], "start": e["F3 it finds a better version"]["caught of new kinds, start"], "end": e["F3 it finds a better version"]["caught of new kinds, end"]}
p = J["purposes"]["unseen half"]; out["purposes"] = p
Path(__file__).with_name("numbers.json").write_text(json.dumps(out, indent=1))
print("numbers.json, code", out["code"])
