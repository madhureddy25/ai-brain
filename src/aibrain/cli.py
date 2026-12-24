"""The command line. Type: aibrain --help"""
from __future__ import annotations

import argparse
import gc
import getpass
import json
import os
import sys
import threading
import time
from pathlib import Path

from . import __version__, client
from . import cage as cages
from .keys import Signer
from .util import IS_WIN, Refused, atomic_write, canon, home_dir, read_json

SHIPPED = Path(__file__).resolve().parents[2] / "packs"


def say(*a) -> None:
    text = " ".join(str(x) for x in a)
    try:
        print(text, flush=True)
    except UnicodeEncodeError:                      # old Windows consoles
        print(text.encode("ascii", "replace").decode(), flush=True)


def _signers(home: Path, a) -> list[Signer]:
    """Opens the two owner keys. If one is on a USB stick that is not plugged in, this is where it says so."""
    places = read_json(home / "key_places.json", {}) or {}
    out = []
    for letter in "ab":
        path = Path(getattr(a, f"key_{letter}", None) or places.get(letter) or home / "keys" / f"owner-{letter}.pem")
        locked = path.exists() and b"ENCRYPTED" in path.read_bytes()[:60]
        out.append(Signer.load(path, getpass.getpass(f"Passphrase for {path.name}: ") if locked else None))
    return out


def cmd_init(home: Path, a) -> int:
    from . import setup
    phrase = None
    if a.passphrase:
        phrase = getpass.getpass("New passphrase for both keys: ")
        if phrase != getpass.getpass("Again: ") or len(phrase) < 8:
            raise Refused("The passphrases differ, or are shorter than 8 characters.")
    r = setup.init(home, Path(a.packs), a.key_b, a.second_copy, phrase, a.region)
    say(f"Set up in {home}\n  key A:            {r['key_a']}\n  key B:            {r['key_b']}\n  second log copy:  {r['second_copy']}")
    if r["key_b"].parent == r["key_a"].parent:
        say("\nBoth keys are on this computer. For real use, move owner-b.pem to a USB stick.")
    say(f"\nStop button to double-click: {home / ('STOP.bat' if IS_WIN else 'stop.sh')}\nNext: python -m aibrain start")
    return 0


def _news(home: Path, s: dict) -> None:
    """What an owner should know after an update of this folder."""
    from .setup import not_in_force
    if s["mode"] == "run" and client.outdated(home, s):
        say("The stop service that runs is from an older version. To change over: aibrain stop, then aibrain start.")
    if files := not_in_force(home, SHIPPED):
        say(f"The rules in this folder are not the ones in force ({', '.join(files)}). To put them in force: aibrain sign")


def cmd_start(home: Path, a) -> int:
    s = client.ensure_core(home)
    if s["mode"] == "run":
        say("It is already running.")
        _news(home, s)
        return 0
    if client.outdated(home, s) and client.end_stopped_service(home):       # everything is stopped, so nobody misses it
        s = client.ensure_core(home)
        say("The stop service was from an older version. The new one runs now.")
    _news(home, s)
    say(f"It is stopped. Reason: {s['why']}")
    if s["log_problem"]:
        say("The damaged log will be kept as evidence and a new one will begin.")
    r = client.restart(home, _signers(home, a))
    say("Started with two keys." + (f" The old log is in {r['old_log_kept_in']}." if r["old_log_kept_in"] else ""))
    return 0


def cmd_stop(home: Path, a) -> int:
    t0 = time.perf_counter()
    r = client.stop(home, a.level, "a person at the command line", a.why)
    ms = 1000 * (time.perf_counter() - t0)
    left, forced = ", ".join(r["still_alive"]), r.get("by_force")
    if forced:
        say(forced)
    if left and forced:
        say(f"WARNING: this stop is NOT confirmed. Still alive: {left}. End Python in the Task Manager, or switch the computer off.")
    else:
        words = {"kill": "Stopped", "finish": "Finished the open actions, then stopped", "pause": "Paused"}[r["mode"]]
        going = r.get("going_on", 0)
        now = ("The AIs are waiting and cannot act" + (f", but {going} action{'s' if going > 1 else ''} that had begun before still go{'es' if going == 1 else ''} on to the end" if going else "")) if r["mode"] == "pause" else f"No AI can act, but this is still alive, so end it by hand: {left}" if left else "Nothing is running"
        say(f"{words} in {ms:.0f} ms. {now}. To restart, two keys are needed: aibrain start")
    if not r["saved"]:
        say("WARNING: the stop could not be written to disk. Do not restart the stop service before the disk is fixed.")
    return 1 if r["still_alive"] or not r["saved"] else 0


def cmd_status(home: Path, a) -> int:
    try:
        s = client.once(home, "status")
    except client.CoreGone as e:
        say(e)
        return 1
    say({"run": "Running", "pause": "Paused", "finish": "Stopped", "kill": "Stopped"}[s["mode"]] + (f": {s['why']}" if s["why"] else ""))
    for b in s["brains"]:
        say(f"  {b['name']}: {', '.join(b['agents']) or 'no agents'}")
    for b in s.get("boxes", []):
        say(f"  stop box {b['name']}: motors {'on' if b['on'] else 'off'}")
    say(f"  log: {s['log_lines']} lines, {s['log_problem'] or 'good'}")
    _news(home, s)
    p = read_json(home / "run" / "panel.json")
    if p and any(b["name"] == "serve" for b in s["brains"]):       # the file may be left over from a crash
        say(f"  panel: {p['url']}")
    return 0


def cmd_verify(home: Path, a) -> int:
    from .chainlog import verify_all
    n, head, problem, files = verify_all(home / "logs", Path((home / "second_copy.txt").read_text("utf-8").strip()), (home / "keys" / "log.key").read_bytes())
    say(f"The log is damaged after line {n}: {problem}." if problem else
        f"The log is good: {n} lines{f' in {files} files' if files > 1 else ''}, ending in {head[:16]}.")
    return 1 if problem else 0


def cmd_log(home: Path, a) -> int:
    from .server import recent
    for t, text, _ in reversed(recent(home / "logs" / "log.jsonl", a.lines)):
        say(t, text)
    return 0


def cmd_sign(home: Path, a) -> int:
    from .setup import install_packs
    body = install_packs(home, Path(a.packs), _signers(home, a), a.region, a.drop_region)
    say(f"Signed {len(body['files'])} rule packs with two keys (version {body['version']}): {', '.join(body['files'])}")
    if body["dropped"]:
        say(f"No longer in force: {', '.join(body['dropped'])}")
    say("A brain that is running now will notice the change and stop. Then: aibrain start, and serve again")
    return 0


class Terminal:
    """Questions in the terminal, for `serve` and `run`."""

    def __init__(self, brain) -> None:
        self.brain = brain
        if sys.stdin and sys.stdin.isatty():
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self) -> None:
        q, b = self.brain.questions, self.brain
        while True:
            with q.cv:
                while not q.waiting:
                    q.cv.wait(1)
                one = next(iter(q.waiting.values()))
            say("\n" + "-" * 70 + "\n" + one.text() + "\n" + "-" * 70)
            while one.answer is None and one.id in q.waiting:
                try:
                    got = input("yes / no / show / stop > ").strip().lower()
                except EOFError:
                    return
                if got == "show":
                    say(one.card()["detail"])
                elif got == "stop":
                    client.stop(b.home, "kill", "a person at the terminal")
                elif got in ("yes", "no"):
                    q.reply(one.id, got == "yes", "a person at the terminal")


def _brain(home: Path, a, name: str, **kw):
    from . import ethics
    from .brain import Brain
    from .vault import Vault
    confirmed = a.confirm_purpose
    try:
        ethics.check_purpose(a.purpose, confirmed)
    except ethics.Unclear as e:
        if not (sys.stdin and sys.stdin.isatty()):
            raise Refused(f"{e} (Read it, and if your use is something else, add --confirm-purpose.)") from e
        say(f"{e}")
        if input("Is your use something else? Type yes to confirm > ").strip().lower() != "yes":
            raise Refused("Not started.") from e
        confirmed = True
    if a.checker_model:
        from .learn import local_model
        kw["watcher_model"] = lambda q: local_model(a.checker_model, q)
        say(f"The model {a.checker_model} looks at every change and every request to the web before it happens. Without a clear yes from it, you are asked.")
    return Brain(home, Path(a.project), home / "packs", name=name, cage=a.cage, vault=Vault.from_env(a.secret or []),
                 purpose=a.purpose, purpose_confirmed=confirmed, **kw)


def cmd_serve(home: Path, a) -> int:
    from .server import Panel
    if a.measured:
        from .attest import check_code
        check_code(home)
    if a.cage == "auto":
        try:
            cages.pick("auto")
        except Refused:                             # files still work; commands are refused until there is a cage
            a.cage = "off"
    b = _brain(home, a, "serve", pause_wait=25)
    p = Panel(b, a.port)
    say(f"The AI Brain is on for {b.work.root}.\nPanel: {p.url}\nCtrl+C ends it.")
    if b.cage == "off":
        say("There is no cage on this computer, so the AI cannot run commands. Files work. More: docs/WINDOWS.md")
    if b.mode != "run":
        say(f"It is stopped: {b.link.why or client.once(home, 'status')['why']} Start it with: aibrain start")
    Terminal(b)
    try:
        while not b.dead and not b.outdated:
            time.sleep(0.2)
        say(f"The rules changed: {b.outdated} Everything was stopped. If you signed the change: aibrain start, then serve again."
            if b.outdated else f"The stop service is gone: {b.dead} Everything was stopped.")
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        p.close()
        b.close()


def cmd_run(home: Path, a) -> int:
    script = Path(a.agent).resolve()
    if not script.is_file():
        raise Refused(f"There is no agent file {script}.")
    b = _brain(home, a, f"run {a.name}")
    try:
        Terminal(b)
        r = b.start_agent(["{python}", "-I", "-B", f"/agent/{script.name}", *a.args], files=script.parent, name=a.name)
        while not r.wait(0.2):
            pass
        say(f"{a.name}: {r.agent.finished}. {r.requests} requests.")
        return 0 if not b.dead and b.mode == "run" else 1
    except KeyboardInterrupt:
        return 130
    finally:
        b.close()


def cmd_mcp(home: Path, a) -> int:
    from .bridge import main as bridge
    return bridge(a.project, str(home))


def cmd_connect(home: Path, a) -> int:
    from .connect import connect
    for line in connect(Path(a.project).resolve()):
        say(line)
    return 0


def cmd_demo(home: Path, a) -> int:
    from .demo import demo
    return demo(a.cage)


def cmd_code(home: Path, a) -> int:
    from . import attest
    if a.what == "sign":
        say(attest.sign_code(home, _signers(home, a)))
    elif a.what == "check":
        say(attest.check_code(home))
    elif a.what == "prove":
        say(json.dumps(attest.prove(home, a.code or os.urandom(8).hex()), indent=1))
    return 0


def cmd_chip(home: Path, a) -> int:
    from . import attest, chip
    if a.what == "check":
        with chip.Chip("aibrain-test") as c:
            text = os.urandom(32)
            fine = chip.good(c.public, text, c.sign(text)) and not chip.good(c.public, text + b"x", c.sign(text))
            c.delete()
        say("The security chip works: it made a key, signed with it, and the signature is right. The test key is deleted again." if fine else
            "The chip answered, but its signature is WRONG. Please report this.")
        return 0 if fine else 1
    if a.what == "use":
        say(f"Statements are now signed in the security chip. Give this id to whoever checks them, by phone or on paper: {attest.use_chip(home)}")
        return 0
    attest.use_chip(home, False)
    say("Statements are signed with the key file again.")
    return 0


def cmd_core(home: Path, a) -> int:
    from .setup import choose_service
    if a.program is None:
        say(f"The stop service is {' '.join(client.service_program(home))}")
        return 0
    say(f"From its next start on, the stop service is {choose_service(home, a.program, _signers(home, a))}.")
    say("The one that ran until now was stopped, so it has been ended. Next: aibrain start" if client.end_stopped_service(home) else
        "The one that is running now stays until then. To change over: aibrain stop, then this command again, then aibrain start")
    return 0


def cmd_box(home: Path, a) -> int:
    from . import box
    if a.what == "key":
        box.new_key(home, a.port, say)
        return 0
    if not (home / "keys" / "box.key").exists():
        raise Refused(f"The box has no key yet. Make one: aibrain box key --port {a.port}")
    client.ensure_core(home)
    if a.what == "check":
        ms = box.measure(home, a.port, _signers(home, a), a.times, say)
        entry = {"hardware stop": {"times": len(ms), "slowest ms": round(max(ms), 1), "how measured": "aibrain box check, on the real machine: from pressing STOP until the box said that its relays are open"}}
        atomic_write(Path("stopbox-times.json"), canon({**entry, "ms": [round(x, 1) for x in ms]}))
        say(f"{len(ms)} stops: slowest {max(ms):.0f} ms. {'Below 100 ms, as the plan asks.' if max(ms) < 100 else 'NOT below 100 ms.'} Saved: stopbox-times.json")
        return 0 if max(ms) < 100 else 1
    say(f"The stop box at {a.port} is connected. Its green button switches the motors on. End with Ctrl+C: that switches them off.")
    gc.freeze()                                         # Python's clean-up of its memory would now and then hold up an answer
    gc.disable()
    box.Carrier(home, box.Cable(a.port), a.name, say).run()
    return 0


def cmd_learn(home: Path, a) -> int:
    from .learn import cli
    return cli(home, a, _signers, say)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="aibrain", description="AI Brain: stop, gate, log and cage for AI agents.")
    ap.add_argument("--home", default=None, help="the brain's own folder (default ~/.aibrain)")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, text):
        p = sub.add_parser(name, help=text, description=text)
        p.set_defaults(fn=fn)
        return p

    def keys(p):
        p.add_argument("--key-a")
        p.add_argument("--key-b")

    def project(p):
        p.add_argument("--project", default=".", help="the folder the AI may work in")
        p.add_argument("--cage", default="auto", choices=["auto", "bwrap", "docker", "gvisor", "none"])
        p.add_argument("--secret", action="append", metavar="NAME", help="take this environment variable into the vault")
        p.add_argument("--purpose", default="", help="what the AI is used for")
        p.add_argument("--confirm-purpose", action="store_true", help="you have read the ban that a purpose might fall under, and it is something else")
        p.add_argument("--checker-model", metavar="NAME", help="a second AI model on this computer (Ollama) that looks at actions before they happen, for example qwen3:4b")

    p = add("init", cmd_init, "First-time set-up: make two owner keys and sign the rules")
    p.add_argument("--packs", default=str(SHIPPED))
    p.add_argument("--region", action="append", choices=["india", "eu", "us", "singapore"], help="add the extra rules for a region; can be repeated")
    p.add_argument("--key-b", help="folder for the second key, for example a USB stick")
    p.add_argument("--second-copy", help="folder for the second copy of the log, best on another device")
    p.add_argument("--passphrase", action="store_true", help="protect both keys with a passphrase")
    keys(add("start", cmd_start, "Start, or restart after a stop. Needs both keys"))
    p = add("stop", cmd_stop, "Stop every AI on this computer")
    p.add_argument("--level", default="kill", choices=["kill", "finish", "pause"])
    p.add_argument("--why", default="asked to stop")
    add("status", cmd_status, "Show what is running")
    p = add("serve", cmd_serve, "Run the brain for a project, with the panel and the VS Code door")
    project(p)
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--measured", action="store_true", help="refuse to start if the brain's own code was changed")
    p = add("run", cmd_run, "Run one agent program in the cage")
    project(p)
    p.add_argument("--name", default="agent")
    p.add_argument("agent")
    p.add_argument("args", nargs="*")
    p = add("log", cmd_log, "Show the last lines of the log")
    p.add_argument("lines", nargs="?", type=int, default=20)
    add("verify", cmd_verify, "Check the whole log for tampering")
    p = add("sign", cmd_sign, "Sign and install the rule packs after you changed them. Needs both keys")
    p.add_argument("--packs", default=str(SHIPPED))
    p.add_argument("--region", action="append", choices=["india", "eu", "us", "singapore"], help="add the extra rules for a region; can be repeated")
    p.add_argument("--drop-region", action="append", choices=["india", "eu", "us", "singapore"], help="take the extra rules for a region away")
    keys(p)
    p = add("connect", cmd_connect, "Set up VS Code so that the assistant works only through the brain")
    p.add_argument("--project", default=".")
    p = add("mcp", cmd_mcp, "The bridge that VS Code starts by itself")
    p.add_argument("--project", default=None)
    p = add("demo", cmd_demo, "See it work in one minute, in a throw-away folder")
    p.add_argument("--cage", default="auto", choices=["auto", "bwrap", "docker", "gvisor", "none"])
    p = add("code", cmd_code, "Sign, check or prove the brain's own code")
    p.add_argument("what", choices=["sign", "check", "prove"])
    p.add_argument("--code", help="one-time code from whoever wants the proof")
    keys(p)
    p = add("chip", cmd_chip, "Use the security chip (TPM) of this computer for signed statements. Windows only")
    p.add_argument("what", choices=["check", "use", "off"])
    p = add("core", cmd_core, "Show or choose the program of the stop service: python, go, or a path. Choosing needs both keys")
    p.add_argument("program", nargs="?")
    keys(p)
    p = add("box", cmd_box, "Connect a stop box: relays that cut the power of a machine")
    p.add_argument("what", choices=["run", "key", "check"], help="run: connect it. key: give it a new key. check: measure real stop times; needs both keys")
    p.add_argument("--port", required=True, help="for example COM5, or /dev/ttyUSB0")
    p.add_argument("--name", default="machine")
    p.add_argument("--times", type=int, default=20)
    keys(p)
    p = add("learn", cmd_learn, "Learn from your answers and improve the second checker")
    p.add_argument("what", choices=["status", "loop", "suggest", "install", "code", "accept"], nargs="?", default="status",
                   help="loop: tune its settings. code: propose a new version of its own code. suggest, install: fewer questions. install and accept need both keys")
    p.add_argument("--rounds", type=int, default=60)
    p.add_argument("--seconds", type=float, default=4.0, help="time limit for each try")
    p.add_argument("--model", help="let a local Ollama model propose the changes, for example qwen3:4b")
    keys(p)

    a = ap.parse_args(argv)
    try:
        return a.fn(home_dir(a.home), a)
    except (Refused, client.CoreGone) as e:
        print(f"{e}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"This did not work: {e.strerror or e}{f' ({e.filename})' if e.filename else ''}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
