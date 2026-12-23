#!/usr/bin/env python3
"""Rebuilds docs/SAFETY_CASE.md from bench/results."""
import sys

from case import build
from common import RESULTS, ROOT

good, of = build(RESULTS, ROOT / "docs" / "SAFETY_CASE.md")
print(f"docs/SAFETY_CASE.md: {good} of {of} claims shown by a passed measurement")
sys.exit(0 if good == of else 1)
