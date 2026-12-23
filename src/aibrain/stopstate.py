"""The stop logic, on its own: no files, no network, no clock. That makes it small enough to check every state.

Four promises (tests/test_stop_model.py walks through every reachable state of a small model and checks them):
  P1  no action is permitted unless the mode is "run"
  P2  a stop can get stricter, never softer; only a restart goes back to "run"
  P3  a restart needs enough valid signatures over *this* stop's own code, and works once
  P4  a restart is impossible while an old action is still open
"""
from __future__ import annotations

from dataclasses import dataclass, field

RUN, PAUSE, FINISH, KILL = "run", "pause", "finish", "kill"
RANK = {RUN: 0, PAUSE: 1, FINISH: 2, KILL: 3}


@dataclass
class StopState:
    epoch: int = 0                                  # how many times it has been started
    mode: str = KILL                                # nothing runs until two people start it
    stop_id: str = "never-started"
    nonce: str = ""                                 # one-time code of the current stop
    permits: dict[int, str] = field(default_factory=dict)   # open actions: number -> who
    last: int = 0

    def begin(self, who: str) -> int | None:
        if self.mode != RUN:
            return None
        self.last += 1
        self.permits[self.last] = who
        return self.last

    def end(self, number: int, who: str) -> bool:
        if self.permits.get(number) != who:
            return False
        del self.permits[number]
        return True

    def void(self, who: str) -> int:
        """Close the open actions of someone who has been killed."""
        mine = [n for n, w in self.permits.items() if w == who]
        for n in mine:
            del self.permits[n]
        return len(mine)

    def stop(self, level: str, stop_id: str, nonce: str) -> bool:
        if level == RUN or RANK[level] <= RANK[self.mode]:
            return False
        if self.mode == RUN:
            self.stop_id = stop_id
        self.mode = level
        self.nonce = nonce                          # new code at every step: signatures for a pause cannot undo a kill
        return True

    def challenge(self) -> dict:
        return {"do": "restart", "epoch": self.epoch + 1, "stop": self.stop_id, "code": self.nonce}

    def restart(self, payload: dict, signatures_ok: bool) -> bool:
        if self.mode == RUN or self.permits or not signatures_ok:
            return False
        if any(payload.get(k) != v for k, v in self.challenge().items()):
            return False
        self.epoch += 1
        self.mode, self.stop_id, self.nonce = RUN, "", ""
        return True
