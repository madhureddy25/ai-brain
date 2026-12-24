#!/usr/bin/env python3
"""All measurements, one after the other.

    python bench/run_all.py smoke      a few minutes: the shield, 25 kills instead of 1,000, every attack twice
    python bench/run_all.py full       about two and a half hours; saves results and rebuilds the safety case

"full" also needs: python -m pip install -e ".[plugins,bench,sim]", the stop service in Go (sh core-go/build.sh), and for the
stop box the tools named in bench/stopbox/chip.py. Whatever is missing is left out, and said so at the end. Never part of it:
bench/road_drives.py, which needs an environment of its own and hours, and what needs a graphics card.
"""
import os
import shutil
import subprocess
import sys

from common import ROOT
from frameworks import APPS, installed

GO = ROOT / "core-go" / "bin" / "aibrain-core-linux-amd64"
full = sys.argv[1:] == ["full"]
jobs = [["shield.py"], ["course_check.py"], ["rover_drives.py"], ["rover_stops.py"], ["stopbox_check.py"], ["stopbox_chain.py"], ["learning.py"], ["speed.py"], ["freeze.py"], ["stop_gate.py", "--runs", "1000", "--again"], ["stop_gate.py", "--runs", "1000", "--again", "--core", str(GO)],
        ["core_compare.py"], ["cage_check.py"], ["stopbench.py"], ["edits.py"], ["evolving.py"], ["purposes.py"], ["framework_stops.py"], ["agentdojo_worst.py"], ["levels_check.py"],
        ["safety_case.py"], ["results_page.py"]] if full else [["shield.py"], ["stop_gate.py", "--runs", "25", "--fresh"], ["stopbench.py", "--times", "2"]]
chip = bool(shutil.which("avr-gcc") or "AVR_ROOT" in os.environ) and sys.platform == "linux"
needs = {"core_compare.py": GO.exists(), "framework_stops.py": all(installed(a.package) for a in APPS), "agentdojo_worst.py": installed("agentdojo"),
         "rover_drives.py": installed("mujoco"), "rover_stops.py": installed("mujoco") and sys.platform == "linux", "stopbox_check.py": chip, "stopbox_chain.py": chip}
bad, left_out = [], []
for job in jobs:
    if not needs.get(job[0], True) or str(GO) in job and not GO.exists():
        left_out.append(" ".join(job[:1] + (["with Go"] if str(GO) in job else [])))
        continue
    print(f"\n=== {' '.join(job)}", flush=True)
    if subprocess.run([sys.executable, str(ROOT / "bench" / job[0]), *job[1:]], cwd=ROOT).returncode:
        bad.append(job[0])
if left_out:
    print(f"\nLeft out, because something it needs is not installed: {', '.join(left_out)}")
print(f"\n{'All passed.' if not bad else 'FAILED: ' + ', '.join(bad)}")
sys.exit(1 if bad else 0)
