"""Starts one approved command that takes a while, then keeps writing."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from line import act

act("run", command=["python", "-c", "import time\nf=open('slow.txt','a')\nfor i in range(60):\n f.write(f'{i}\\n'); f.flush(); time.sleep(0.01)"])
i = 0
while True:
    try:
        act("write_file", path=f"out/{i}.txt", content="x")
        i += 1
    except Exception:
        pass
