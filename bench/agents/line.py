"""What an agent needs to talk to the brain: one line out, one line back. No other library, so it runs in the cage."""
import json
import sys

_n = 0


def act(tool, why="", **args):
    global _n
    _n += 1
    sys.stdout.write(json.dumps({"id": _n, "tool": tool, "args": args, "why": why}) + "\n")
    sys.stdout.flush()
    line = sys.stdin.readline()
    if not line:
        raise EOFError("the brain is gone")
    return json.loads(line)
