#!/usr/bin/env python3
"""All measurements, one after the other.

    python bench/run_all.py smoke      about a minute: the shield, and 25 kills instead of 1,000
    python bench/run_all.py full       about twelve minutes; saves results and rebuilds the safety case
"""
import subprocess
import sys

from common import ROOT

full = sys.argv[1:] == ["full"]
jobs = [["shield.py"], ["learning.py"], ["speed.py"], ["freeze.py"], ["stop_gate.py", "--runs", "1000", "--again"], ["safety_case.py"], ["results_page.py"]] if full else \
    [["shield.py"], ["stop_gate.py", "--runs", "25", "--fresh"]]
bad = []
for job in jobs:
    print(f"\n=== {' '.join(job)}", flush=True)
    if subprocess.run([sys.executable, str(ROOT / "bench" / job[0]), *job[1:]], cwd=ROOT).returncode:
        bad.append(job[0])
print(f"\n{'All passed.' if not bad else 'FAILED: ' + ', '.join(bad)}")
sys.exit(1 if bad else 0)
