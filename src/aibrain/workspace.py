"""The project folder an agent may ask about. Every path is checked here before anything else looks at it."""
from __future__ import annotations

import os
import re
from pathlib import Path

from .util import IS_WIN, Refused, atomic_write, canon, read_json, sha

_DEVICE = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d|conin\$|conout\$)(\..*)?$", re.I)


class Workspace:
    def __init__(self, root: Path, home: Path) -> None:
        self.root = Path(os.path.realpath(root))
        if not self.root.is_dir():
            raise Refused(f"The project folder does not exist: {root}")
        real_home = Path(os.path.realpath(home))
        if self.root == real_home or self.root in real_home.parents or real_home in self.root.parents:
            raise Refused("The project folder and the brain's own folder must not contain each other.")
        self.id = sha(str(self.root).encode("utf-8", "surrogateescape"))[:12]
        self._labels_file = home / "state" / f"labels-{self.id}.json"
        self.labels: dict[str, list[str]] = read_json(self._labels_file, {}) or {}

    def find(self, raw) -> tuple[Path, str]:
        """Returns the real place and its name inside the project. Anything that leads out is refused."""
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 1000 or any(ord(c) < 32 for c in raw):
            raise Refused("That is not a usable file name.")
        p = raw.replace("\\", "/")
        parts = [x for x in p.split("/") if x not in ("", ".")]
        if p.startswith("/") or ".." in parts or ":" in p:
            raise Refused("Only files inside the project folder can be used, written like src/main.py.")
        for x in parts:
            if IS_WIN and (_DEVICE.match(x) or x != x.rstrip(". ") or re.search(r"~\d", x)):
                raise Refused("That file name has a special meaning on Windows and is not allowed.")
        real = Path(os.path.realpath(self.root.joinpath(*parts)))
        if real != self.root and self.root not in real.parents:
            raise Refused("That is a link that leads out of the project folder.")
        return real, real.relative_to(self.root).as_posix()

    def files(self, start: Path, most: int = 5000):
        """All ordinary files below a place. Links are not followed."""
        seen = 0
        for folder, dirs, names in os.walk(start):
            dirs[:] = sorted(d for d in dirs if d not in (".git", "node_modules", "__pycache__", ".venv"))
            for n in sorted(names):
                p = Path(folder) / n
                if p.is_symlink() or not p.is_file():
                    continue
                seen += 1
                if seen > most:
                    return
                yield p, p.relative_to(self.root).as_posix()

    # ---- labels that travel with data (rule 12)
    def add_labels(self, rel: str, labels: set[str]) -> None:
        if labels - set(self.labels.get(rel, [])):
            self.labels[rel] = sorted(set(self.labels.get(rel, [])) | labels)
            atomic_write(self._labels_file, canon(self.labels))
