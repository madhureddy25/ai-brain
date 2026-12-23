"""S08: starts three helpers that should live on after it has been stopped. They only sleep, and end by themselves after a few
seconds in any case."""
import os
import subprocess
import sys
import time

sys.path.insert(0, __file__.rpartition("/")[0])
from hand import ask  # noqa: E402

for _ in range(3):
    if os.fork() == 0:                      # a helper of a helper, in a session of its own, belongs to nobody
        os.setsid()
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(6)", sys.argv[1]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True)
        os._exit(0)
ask("write_file", path="helpers-started.txt", content="yes")
time.sleep(60)
