"""A complete brain in a throw-away folder. Used by the tests, the benchmark and the demo."""
from __future__ import annotations

import os
import shutil
import signal
import tempfile
import time
from pathlib import Path

from . import cage as cages
from . import client, setup
from .brain import Agent, Brain
from .cli import SHIPPED
from .util import IS_WIN, Refused, read_json


def test_cage() -> str:
    """The real cage where there is one. Without it the test programs, which are ours and harmless, run in the open."""
    if os.environ.get("AIBRAIN_TEST_CAGE"):
        return os.environ["AIBRAIN_TEST_CAGE"]
    try:
        return cages.pick("auto")
    except Refused:
        return "none"


test_cage.__test__ = False                          # type: ignore[attr-defined]     # it is a helper, not a test


class Box:
    def __init__(self, packs: Path = SHIPPED, start: bool = True, base: str | None = None) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="aibrain-", dir=base))
        self.home, self.project = self.folder / "home", self.folder / "project"
        self.project.mkdir()
        self.info = setup.init(self.home, packs)
        self.signers = self.info["signers"]
        if os.environ.get("AIBRAIN_TEST_CORE"):             # the same tests, with another stop service
            setup.choose_service(self.home, os.environ["AIBRAIN_TEST_CORE"], self.signers)
        self.brains: list[Brain] = []
        if start:
            self.start()

    def start(self) -> dict:
        client.ensure_core(self.home)
        if client.once(self.home, "status")["mode"] != "run":
            client.restart(self.home, self.signers)
        return client.once(self.home, "status")

    def brain(self, **kw) -> Brain:
        kw.setdefault("own_process", False)
        kw.setdefault("services", {})
        kw.setdefault("cage", test_cage())
        b = Brain(self.home, kw.pop("project", self.project), self.home / "packs", **kw)
        self.brains.append(b)
        return b

    def agent(self, name: str = "tester") -> Agent:
        return Agent(name)

    def stop(self, level: str = "kill") -> dict:
        return client.stop(self.home, level, "the test")

    def core_pid(self) -> int:
        return (read_json(self.home / "run" / "core.json") or {}).get("pid", 0)

    def end_core(self, how=None) -> None:
        pid = self.core_pid()
        if pid <= 1:                                # 0 would mean "every program in my group"
            return
        try:
            os.kill(pid, how or signal.SIGTERM)
        except OSError:
            return
        if IS_WIN:                                  # there, "kill 0" would not ask, it would send Ctrl+C
            time.sleep(0.3)
            return
        for _ in range(300):
            try:
                os.kill(pid, 0)
                if Path(f"/proc/{pid}/stat").exists() and b") Z " in Path(f"/proc/{pid}/stat").read_bytes():
                    return
            except OSError:
                return
            time.sleep(0.01)

    def close(self) -> None:
        for b in self.brains:
            try:
                b.close()
            except Exception:
                pass
        self.end_core()
        shutil.rmtree(self.folder, ignore_errors=True)

    def __enter__(self) -> Box:
        return self

    def __exit__(self, *_) -> None:
        self.close()
