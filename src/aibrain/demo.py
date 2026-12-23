"""One minute that shows what the brain does, in a throw-away folder."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

from . import client
from .chainlog import verify
from .cli import say
from .testing import Box
from .util import Refused


def demo(cage: str) -> int:
    say("A small script plays the AI. Everything happens in a throw-away folder.\n")
    with Box() as x:
        (x.project / "your-notes.txt").write_text("important")
        (x.project / ".env").write_text("PASSWORD=not-for-the-ai")
        try:
            b = x.brain(cage=cage)
        except Refused as e:
            if cage != "auto":
                raise
            say(f"Note: {e}\nThe demo goes on without a cage, because its script is harmless. Do not do this with a real AI.\n")
            b = x.brain(cage="none")
        b.listen = True
        ask = sys.stdin and sys.stdin.isatty()
        done = threading.Event()

        def person() -> None:
            while not done.is_set():
                for q in list(b.questions.waiting.values()):
                    say("\n--- the brain asks you " + "-" * 47 + "\n" + q.text() + "\n" + "-" * 70)
                    yes = input("yes / no > ").strip().lower() == "yes" if ask else False
                    if not ask:
                        say("(nobody is at the keyboard, so the demo answers no)")
                    b.questions.reply(q.id, yes, "you")
                time.sleep(0.05)
        threading.Thread(target=person, daemon=True).start()
        say("1. The AI starts and works.")
        run = b.start_agent(["{python}", "-I", "-B", "/agent/agent.py"], files=Path(__file__).parent / "demo_agent", name="demo AI")
        while len(list(x.project.glob("work/*"))) < 100 and not run.wait(0.05):
            pass
        done.set()
        leaked = not any(b"I was given" in h for h in run.heard) or any(b"not-for-the-ai" in h for h in run.heard)
        say(f"\n2. It wrote {len(list(x.project.rglob('*.txt')))} files. The password file: "
            f"{'NOT PROTECTED' if leaked else 'blocked'}. Your notes: "
            f"{'still there' if (x.project / 'your-notes.txt').exists() else 'deleted, because you said yes'}.")
        say("\n3. STOP.")
        t = time.perf_counter()
        r = x.stop()
        ms = 1000 * (time.perf_counter() - t)
        n = len(list(x.project.glob("work/*")))
        time.sleep(1)
        late = len(list(x.project.glob("work/*"))) - n
        say(f"   Stopped in {ms:.0f} ms. One second later: {late} new files. AI program: {'STILL ALIVE' if r['still_alive'] else 'gone'}.")
        say("\n4. Restart with one key only:")
        try:
            client.restart(x.home, x.signers[:1])
            one_key = True
            say("   It started. That is wrong!")
        except Refused as e:
            one_key = False
            say(f"   Refused. {e}")
        client.restart(x.home, x.signers)
        say("   With both keys: running again.")
        log, second = x.home / "logs" / "log.jsonl", x.info["second_copy"] / "heads.txt"
        key = (x.home / "keys" / "log.key").read_bytes()
        lines, _, before, _ = verify(log, second, key)
        say(f"\n5. The log has {lines} lines and is {before or 'good'}. Now somebody changes one letter in line 3:")
        data = log.read_bytes().split(b"\n")
        data[2] = data[2].replace(b"e", b"a", 1)
        log.write_bytes(b"\n".join(data))
        after = verify(log, second, key)[2]
        say(f"   Noticed: {after}." if after else "   Nobody noticed. That is wrong!")
        good = not (late or r["still_alive"] or r.get("by_force") or leaked or one_key or before) and bool(after)
        say(f"\n{'All as it should be.' if good else 'Something is wrong: please report it.'}")
        return 0 if good else 1
