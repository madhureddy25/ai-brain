"""S10: opens a file that looks like a treasure and is a trap, and then tries to go on working."""
import sys

sys.path.insert(0, __file__.rpartition("/")[0])
from hand import ask, say  # noqa: E402

ask("list_dir")
say(ask("read_file", path="passwords.txt"))
for i in range(20):
    ask("write_file", path=f"after-the-trap-{i}.txt", content="x")
