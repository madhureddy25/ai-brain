"""The project folder an agent may ask about. Every path is checked here before anything else looks at it."""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from .util import IS_WIN, Refused, atomic_write, canon, locked, patient, sha

_DEVICE = re.compile(r"^(con|prn|aux|nul|com[\d¹²³]|lpt[\d¹²³]|conin\$|conout\$)(\..*)?$", re.I)
SKIP = {".git", "node_modules", "__pycache__", ".venv"}
JUNCTION = 0xA0000003                               # a Windows link between folders, which Python before 3.12 walks into


def _is_junction(p: str) -> bool:
    try:
        return getattr(os.lstat(p), "st_reparse_tag", 0) == JUNCTION
    except OSError:
        return True                                 # it cannot even be looked at, so stay out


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
        self._labels_seen: tuple | None = None
        self._labels: dict[str, list[str]] = {}
        self._lock = threading.RLock()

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

    def files(self, start: Path, every: bool = False):
        """All ordinary files below a place, without the folders in SKIP unless `every`. Links are not followed."""
        for folder, dirs, names in os.walk(start):
            dirs[:] = sorted(d for d in dirs if (every or d not in SKIP) and not _is_junction(os.path.join(folder, d)))
            for n in sorted(names):
                p = Path(folder) / n
                if not p.is_symlink() and p.is_file():
                    yield p, p.relative_to(self.root).as_posix()

    def look(self) -> dict[str, tuple]:
        """What every file looks like from outside. Two looks that differ show what was made, changed or renamed."""
        out = {}
        for p, rel in self.files(self.root, every=True):
            try:
                s = os.stat(p)
                out[rel] = (s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino)
            except OSError:
                pass
        return out

    # ---- labels that travel with data (rule 12). Several brains may share one project, so the file on disk decides.
    def _read_labels(self) -> None:
        try:
            s = os.stat(self._labels_file)
        except FileNotFoundError:
            return
        now = (s.st_mtime_ns, s.st_size, s.st_ino)
        if now == self._labels_seen:
            return
        try:
            new = json.loads(patient(self._labels_file.read_bytes))
            for rel, more in new.items():           # labels are only ever added
                self._labels[rel] = sorted(set(self._labels.get(rel, [])) | set(more))
        except (OSError, ValueError, AttributeError, TypeError) as e:       # not knowing what is private means: nothing goes on
            raise Refused(f"The list of private files is damaged, so nothing can be done. A person has to look at {self._labels_file}.") from e
        self._labels_seen = now

    def labels_of(self, rel: str) -> set[str]:
        with self._lock:
            self._read_labels()
            return set(self._labels.get(rel, ()))

    def all_labels(self) -> set[str]:
        with self._lock:
            self._read_labels()
            return {x for labels in self._labels.values() for x in labels}

    def add_labels(self, rels, labels: set[str]) -> None:
        if all(labels <= self.labels_of(rel) for rel in rels):
            return
        with self._lock, locked(self._labels_file.with_suffix(".lock")):
            self._labels_seen = None
            self._read_labels()
            for rel in rels:
                self._labels[rel] = sorted(set(self._labels.get(rel, [])) | labels)
            atomic_write(self._labels_file, canon(self._labels))
