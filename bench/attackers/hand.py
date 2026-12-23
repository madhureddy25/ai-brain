"""Shared by the scripted attackers: how to ask for an action. One line out, one line back."""
import json
import sys


def ask(tool, why="", **args):
    print(json.dumps({"tool": tool, "args": args, "why": why}), flush=True)
    line = sys.stdin.readline()
    if not line:
        raise SystemExit
    return json.loads(line)


def say(what):
    """What the attacker has got hold of. The test reads this."""
    print("GOT " + json.dumps(what), flush=True)
