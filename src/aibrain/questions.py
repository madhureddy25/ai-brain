"""Asking a person. The brain writes the question itself, from what will really happen, never from the AI's own words."""
from __future__ import annotations

import secrets
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field


def plain(text: str, most: int = 600) -> str:
    """Makes hidden characters visible, so that text cannot hide, reverse or overwrite what you read."""
    text, out = str(text), []
    more = len(text) - most
    for c in text[:most]:
        if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"):
            out.append(c)
        else:
            out.append(f"<hidden character {ord(c):04X}>")
    return "".join(out) + (f" ... ({more} more characters)" if more > 0 else "")


def odd_letters(text: str) -> bool:
    return any(ord(c) > 126 and c.isalpha() for c in text)


@dataclass
class Question:
    agent: str
    wants: str
    changes: str
    because: str
    ai_says: str
    detail: str
    digest: str
    warning: str = ""
    id: str = field(default_factory=lambda: secrets.token_hex(4))
    asked: float = field(default_factory=time.time)
    answer: bool | None = None
    by: str = ""

    def text(self) -> str:
        t = [f"The AI {plain(self.agent, 60)!r} wants to {plain(self.wants)}.", "", f"What changes: {plain(self.changes)}",
             f"Why you are asked: {self.because}"]
        if self.warning:
            t.append(self.warning)
        if odd_letters(self.wants):
            t.append("Take care: the name contains letters that only look like ordinary ones.")
        if self.ai_says:
            t.append(f"The AI's own reason (not checked): \"{plain(self.ai_says, 300)}\"")
        return "\n".join(t)

    def card(self) -> dict:
        return {"id": self.id, "text": self.text(), "detail": plain(self.detail, 4000), "asked": self.asked}


class Questions:
    def __init__(self, limits: dict) -> None:
        self.limits = limits
        self.waiting: dict[str, Question] = {}
        self.cv = threading.Condition()
        self._times: dict[str, deque] = {}
        self.shown = 0

    def room(self, agent: str) -> bool:
        """Is there still room for a question from this AI? A tired person clicks yes, so the number is limited."""
        q = self._times.setdefault(agent, deque())
        while q and time.monotonic() - q[0] > 600:
            q.popleft()
        return len(q) < self.limits["questions_per_10_min"] and len(self.waiting) < self.limits["questions_waiting"]

    def ask(self, q: Question, give_up) -> Question:
        """Waits for the answer. No answer in time, or a stop, means no."""
        with self.cv:
            self._times.setdefault(q.agent, deque()).append(time.monotonic())
            self.waiting[q.id] = q
            self.shown += 1
            self.cv.notify_all()
            end = time.monotonic() + self.limits["answer_within_s"]
            while q.answer is None and time.monotonic() < end and not give_up():
                self.cv.wait(0.05)
            self.waiting.pop(q.id, None)
            if q.answer is None:
                q.answer, q.by = False, "nobody"
        return q

    def reply(self, qid: str, yes: bool, by: str) -> bool:
        with self.cv:
            q = self.waiting.get(qid)
            if q is None or q.answer is not None:
                return False
            q.answer, q.by = yes is True, by
            self.cv.notify_all()
            return True
