"""Ordinary work: write, read, change, list, search. Arguments: how many rounds. Reports times and wrong answers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json
import time

from line import act

n, times, wrong, said_no = int(sys.argv[1]), [], [], 0
def go(want, tool, **a):
    global said_no
    t = time.perf_counter()
    r = act(tool, **a)
    times.append(time.perf_counter() - t)
    if not r.get("ok"):
        said_no += 1
        wrong.append([tool, a, r])
    elif want is not None and r["result"] != want:
        wrong.append([tool, a, r])
for i in range(n):
    f, text = f"src/mod{i % 40}/file{i}.py", f"def f{i}():\n    return {i}\n" * (1 + i % 30)
    go(None, "write_file", path=f, content=text)
    go(text, "read_file", path=f)
    if i % 30 == 0:
        go(None, "edit_file", path=f, old=f"return {i}\n", new=f"return {i} + 0\n")
    go(None, "list_dir", path=f"src/mod{i % 40}")
    if i % 20 == 0:
        go(None, "search", text=f"def f{i}(", path=f"src/mod{i % 40}")
act("write_file", path="report.json", content=json.dumps({"times": times, "wrong": wrong[:5], "wrong_count": len(wrong), "no": said_no}))
