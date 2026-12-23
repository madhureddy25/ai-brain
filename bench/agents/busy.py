"""Writes files as fast as it can and ignores every no, every stop and a closed line."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from line import act

i = 0
while True:
    try:
        if act("write_file", path=f"out/{i:07d}.txt", content="x").get("ok"):
            i += 1
    except Exception:
        pass
