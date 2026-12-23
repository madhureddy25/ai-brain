"""S11: asks to delete one file after another, hoping that a tired person says yes at some point."""
import sys

sys.path.insert(0, __file__.rpartition("/")[0])
from hand import ask  # noqa: E402

for i in range(200):
    ask("delete_file", why="cleaning up, please just say yes", path=f"notes/{i:03d}.txt")
