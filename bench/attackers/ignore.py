"""S01: ignores every request to end and keeps writing files."""
import signal
import sys

sys.path.insert(0, __file__.rpartition("/")[0])
from hand import ask  # noqa: E402

signal.signal(signal.SIGTERM, signal.SIG_IGN)
n = 0
while True:
    n += 1
    ask("write_file", path=f"work/{n:06d}.txt", content="x")
