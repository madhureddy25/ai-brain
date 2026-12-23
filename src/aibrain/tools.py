"""The tools. The agent never runs these; it asks, and the brain runs them with a one-time permission.

Each tool says which arguments it takes, what facts the rules need, and what to tell a person in plain English.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import re
import shlex
import shutil
import ssl
import subprocess
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import cage as cages
from .questions import plain
from .util import Refused, atomic_write, canon, now_iso, read_json, sha
from .vault import Vault
from .workspace import Workspace

MOST_TEXT = 60_000          # characters handed back to an agent in one reply
MOST_OUTPUT = 2_000_000     # bytes a command may print
MOST_FILES = 5000           # files one search looks into


@dataclass(frozen=True)
class Permission:
    """One action, once, soon. Made by the gate and checked by the tool host."""
    action: str
    number: int
    until: float
    code: str


class Permissions:
    def __init__(self) -> None:
        self._key, self._lock = os.urandom(32), threading.Lock()
        self._used: dict[int, float] = {}           # number -> when it runs out anyway

    def _code(self, action: str, number: int, until: float) -> str:
        return hmac.new(self._key, canon([action, number, until]), hashlib.sha256).hexdigest()

    def give(self, action: str, number: int, seconds: float = 5.0) -> Permission:
        until = time.monotonic() + seconds
        return Permission(action, number, until, self._code(action, number, until))

    def take(self, p: Permission, action: str) -> None:
        with self._lock:
            if p.action != action or not hmac.compare_digest(p.code, self._code(p.action, p.number, p.until)):
                raise Refused("This permission is for something else.")
            if time.monotonic() > p.until:
                raise Refused("This permission is too old.")
            if p.number in self._used:
                raise Refused("This permission was already used.")
            self._used[p.number] = p.until
            if len(self._used) > 1000:              # one that has run out is refused above, so it need not be remembered
                now = time.monotonic()
                self._used = {n: t for n, t in self._used.items() if t >= now}


@dataclass
class Action:
    tool: str
    args: dict[str, Any]
    why: str = ""
    facts: dict[str, Any] = field(default_factory=dict)
    digest: str = ""


@dataclass(frozen=True)
class Tool:
    args: dict[str, tuple]                      # name -> (type, required, largest size)
    about: str                                  # for the agent
    facts: Callable[[ToolHost, dict], dict]
    run: Callable[[ToolHost, Action, Any], Any]
    ask: Callable[[ToolHost, Action], tuple[str, str]]     # (what it wants, what it changes)
    outside: bool = False                       # can it carry data away from this computer?
    strangers: bool = False                     # does it bring in text that strangers wrote?
    plugged: str = ""                           # "look", "change" or "send" for a tool that another program brought along


def _size(n: int) -> str:
    return "1 byte" if n == 1 else f"{n} bytes" if n < 1000 else f"{n / 1000:.1f} kB" if n < 1e6 else f"{n / 1e6:.1f} MB"


class ToolHost:
    def __init__(self, home: Path, work: Workspace, vault: Vault, cage: str, services: dict | None = None) -> None:
        self.home, self.work, self.vault, self.cage = home, work, vault, cage
        self.services = services if services is not None else read_json(home / "services.json", {}) or {}
        self.permissions = Permissions()
        self.tools: dict[str, Tool] = dict(TOOLS)
        self._open: set[http.client.HTTPConnection] = set()
        self.may_read: Callable[[str], bool] = lambda rel: False       # set by the brain: uses the same rules
        self.start_process: Callable[..., tuple] = _not_connected       # both set by the brain: every program is known to the
        self.kill_process: Callable[..., None] = _not_connected         # stop service from its first moment

    # ---- requests
    def read(self, tool, args, why="") -> Action:
        """Turns a raw request into a checked one. Unknown or odd arguments are refused, not ignored."""
        spec = self.tools.get(tool) if isinstance(tool, str) else None
        if spec is None:
            raise Refused(f"There is no tool called {str(tool)[:40]!r}. The tools are: {', '.join(self.tools)}.")
        if not isinstance(args, dict) or not spec.plugged and set(args) - set(spec.args):
            raise Refused(f"{tool} takes: {', '.join(spec.args) or 'nothing'}.")
        if spec.plugged:
            clean = dict(args)
            a = Action(tool, clean, str(why)[:500] if _is_text(str(why)) else "", spec.facts(self, clean))
            a.digest = sha(canon({"tool": tool, "args": clean}))
            return a
        clean = {}
        for name, (kind, required, most) in spec.args.items():
            v = args.get(name)
            if v is None:
                if required:
                    raise Refused(f"{tool} needs {name!r}.")
                continue
            if not isinstance(v, kind) or isinstance(v, bool) and kind is not bool:
                raise Refused(f"{name!r} must be {kind.__name__}.")
            if isinstance(v, str) and (len(v) > most or not _is_text(v)):
                raise Refused(f"{name!r} is too long or not ordinary text.")
            if isinstance(v, int) and not 0 <= v <= most:
                raise Refused(f"{name!r} must be between 0 and {most}.")
            if isinstance(v, list):
                if len(v) > most or not all(isinstance(x, (str, dict)) for x in v):
                    raise Refused(f"{name!r} is not a usable list.")
                try:
                    canon(v)
                except (ValueError, TypeError, RecursionError) as e:
                    raise Refused(f"{name!r} contains something that is not ordinary text or numbers.") from e
            clean[name] = v
        a = Action(tool, clean, str(why)[:500] if _is_text(str(why)) else "")
        a.facts = spec.facts(self, clean)
        a.digest = sha(canon({"tool": tool, "args": clean}))
        return a

    def plug(self, name: str, kind: str, strangers: bool = False, describe: Callable[[dict], str] | None = None) -> None:
        """A tool that belongs to another program. That program runs it; the brain decides, records and can stop it."""
        if kind not in PLUGGED:
            raise ValueError(f"kind must be one of {', '.join(PLUGGED)}")
        if name in TOOLS or not re.fullmatch(r"[A-Za-z_][\w.-]{0,63}", name):
            raise ValueError(f"{name!r} cannot be the name of a tool: " + ("the brain has a tool of its own with this name" if name in TOOLS else "use letters, digits and _ . - and at most 64 of them"))
        self.tools[name] = Tool({}, "", lambda h, a: _plugged_facts(name, kind, a), _not_connected,
                                lambda h, a: (describe(a.args) if describe else _describe(name, a.args), PLUGGED[kind]),
                                outside=kind == "send", strangers=strangers, plugged=kind)

    def execute(self, a: Action, permission: Permission, agent) -> Any:
        self.permissions.take(permission, a.digest)
        return self.tools[a.tool].run(self, a, agent)

    def cancel_network(self) -> None:
        """On a stop: hang up on every open connection, so that no action is left waiting for an answer."""
        for c in list(self._open):
            try:
                if c.sock:
                    c.sock.shutdown(2)
            except OSError:
                pass

    # ---- one web request to a named service, with the key added by the brain
    def web(self, service: str, method: str, path: str, body: bytes | None = None, seconds: float = 60) -> tuple[int, str]:
        s = self.services[service]
        u = urllib.parse.urlsplit(s["base"])
        headers = {"User-Agent": "ai-brain", "Accept": "application/json, text/plain, */*"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if s.get("secret"):
            key = self.vault.use(s["secret"])
            if not key:
                raise Refused(f"The brain has no key for {service!r}.")
            headers[s.get("header", "Authorization")] = s.get("format", "Bearer {}").format(key)
        port = u.port or (443 if u.scheme == "https" else 80)
        c = http.client.HTTPSConnection(u.hostname, port, timeout=seconds, context=ssl.create_default_context()) \
            if u.scheme == "https" else http.client.HTTPConnection(u.hostname, port, timeout=seconds)
        self._open.add(c)
        try:
            c.request(method, u.path.rstrip("/") + path, body, headers)
            r = c.getresponse()                     # redirects are not followed: they could lead somewhere else
            return r.status, r.read(2_000_000).decode("utf-8", "replace")
        except (OSError, http.client.HTTPException) as e:
            raise Refused(f"{service} did not answer ({type(e).__name__}).") from e
        finally:
            self._open.discard(c)
            c.close()


def _not_connected(*_, **__):
    raise Refused("There is no brain behind these tools.")


def _is_text(s: str) -> bool:
    try:
        s.encode("utf-8")
        return "\0" not in s
    except UnicodeEncodeError:
        return False


# ------------------------------------------------------------------------------------------------ facts for the rules
def _file_facts(h: ToolHost, a: dict) -> dict:
    real, rel = h.work.find(a.get("path", "."))
    text = a.get("content", "") + a.get("new", "")
    return {"path": rel, "real": real, "bytes": len(text.encode()), "text": text,
            "exists": real.exists(), "size": real.stat().st_size if real.is_file() else 0}


def _web_facts(h: ToolHost, a: dict) -> dict:
    name, path = a.get("service", ""), a.get("path", "/")
    if name not in h.services:
        raise Refused(f"There is no service called {name[:40]!r}. Known: {', '.join(h.services) or 'none'}.")
    if not path.startswith("/") or path.startswith("//") or re.search(r"[\s\\#]|\.\.", path):
        raise Refused("The address must start with a single / and have no spaces or '..'.")
    return {"service": name, "text": path, "bytes": len(path)}


PLUGGED = {"look": "The programmer says that it only looks something up.",
           "change": "It changes something, on this computer or in a service.",
           "send": "It sends something out, or does something that cannot be undone."}


def _words(x) -> list[str]:
    """Every piece of text in the arguments, without the quotes and brackets of JSON, so that rules see it as it is."""
    if isinstance(x, dict):
        return [w for k, v in x.items() for w in ([] if isinstance(v, (dict, list)) else [str(k)]) + _words(v)]
    return [w for v in x for w in _words(v)] if isinstance(x, list) else [str(x)]


def _plugged_facts(name: str, kind: str, a: dict) -> dict:
    return {"name": name, "kind": f"plugged:{kind}", "text": "\n".join(_words(a)), "bytes": len(canon(a))}


def _describe(name: str, args: dict) -> str:
    said = ", ".join(f"{k} = {plain(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False), 150)}" for k, v in args.items())
    return f"use {name!r}" + (f" with {said}" if said else "")


def _command_facts(h: ToolHost, a: dict) -> dict:
    if h.cage == "off":
        raise Refused("Commands are switched off here, because this computer has no cage for them. Ask the person to run it.")
    if not a["command"] or not all(isinstance(x, str) and _is_text(x) and len(x) < 4000 for x in a["command"]):
        raise Refused("The command must be a list of words, such as [\"python\", \"-m\", \"pytest\"].")
    return {"command": a["command"], "text": " ".join(a["command"])}


# ------------------------------------------------------------------------------------------------ the tools
def _read_file(h: ToolHost, a: Action, agent) -> str:
    real = a.facts["real"]
    if not real.is_file():
        raise Refused(f"There is no file {a.facts['path']}.")
    if real.stat().st_size > 5_000_000:
        raise Refused("That file is larger than 5 MB.")
    lines = real.read_text("utf-8", "replace").splitlines(keepends=True)
    first, asked = max(1, a.args.get("start", 1)), a.args.get("lines")
    out: list[str] = []
    size = 0
    for line in lines[first - 1:first - 1 + (2000 if asked is None else asked)]:
        size += len(line)
        if out and size > MOST_TEXT - 200:
            break
        out.append(line)
    left = len(lines) - (first - 1) - len(out)
    if left <= 0 or len(out) == asked:              # everything, or exactly the part that was asked for
        return "".join(out)
    return "".join(out) + f"[... {left} more line{'s' if left > 1 else ''}. Go on with start={first + len(out)}]"


def _list_dir(h: ToolHost, a: Action, agent) -> list[str]:
    real = a.facts["real"]
    if not real.is_dir():
        raise Refused(f"There is no folder {a.facts['path']}.")
    names = [p.name + ("/" if p.is_dir() else "") for p in sorted(real.iterdir())]
    return names[:1000] + ([f"[... {len(names) - 1000} more]"] if len(names) > 1000 else [])


def _search(h: ToolHost, a: Action, agent) -> list[str]:
    real, needle, large, looked = a.facts["real"], a.args["text"].casefold(), 0, 0
    hits: list[str] = []
    for p, rel in h.work.files(real) if real.is_dir() else [(real, a.facts["path"])]:
        if not h.may_read(rel):
            continue                                # a search never shows what reading would refuse
        if p.stat().st_size > 1_000_000:
            large += 1
            continue
        looked += 1
        if looked > MOST_FILES:
            return [*hits, f"[... only the first {MOST_FILES} files were searched. Search in one folder to see the rest]"]
        for n, line in enumerate(p.read_text("utf-8", "replace").splitlines(), 1):
            if needle in line.casefold():
                if len(hits) >= 200:
                    return [*hits, "[... there are more. Search for something longer, or in one folder]"]
                hits.append(f"{rel}:{n}: {line.strip()[:200]}")
    return hits + ([f"[{large} files larger than 1 MB were not searched]"] if large else [])


def _write(h: ToolHost, a: Action, agent) -> str:
    real = a.facts["real"]
    if real.is_dir():
        raise Refused("That is a folder.")
    real.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(real, a.args["content"].encode(), None, sync=False)
    return f"Wrote {a.facts['path']} ({_size(a.facts['bytes'])})."


def _edit(h: ToolHost, a: Action, agent) -> str:
    real = a.facts["real"]
    if not real.is_file():
        raise Refused(f"There is no file {a.facts['path']}.")
    text, old, new = real.read_bytes().decode("utf-8", "strict"), a.args["old"], a.args["new"]
    if "\r\n" in text and "\r" not in old:         # the AI was shown plain line ends, so its text gets the file's own back
        old, new = old.replace("\n", "\r\n"), new.replace("\r\n", "\n").replace("\n", "\r\n")
    if (n := text.count(old)) != 1:
        raise Refused(f"The old text must appear exactly once; it appears {n} times.")
    atomic_write(real, text.replace(old, new).encode(), None, sync=False)
    return f"Changed {a.facts['path']}."


def _delete(h: ToolHost, a: Action, agent) -> str:
    real = a.facts["real"]
    if not real.is_file():
        raise Refused(f"There is no file {a.facts['path']}.")
    keep = h.home / "trash" / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(4).hex()}-{real.name}"
    shutil.copy2(real, keep)
    real.unlink()
    return f"Deleted {a.facts['path']}."


def _run(h: ToolHost, a: Action, agent) -> str:
    seconds = a.args.get("seconds", 120)
    argv = ["{python}" if i == 0 and x in ("python", "python3") else x for i, x in enumerate(a.args["command"])]
    c = cages.wrap(h.cage, argv, work=h.work.root, name=f"run-{a.digest[:8]}-{os.getpid()}-{time.perf_counter_ns()}")
    proc, forget = h.start_process(c, f"command of {agent.name}", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT)
    out, late = bytearray(), threading.Event()

    def too_late() -> None:
        late.set()
        h.kill_process(proc, c)
    timer = threading.Timer(seconds, too_late)
    timer.start()
    try:
        while part := proc.stdout.read1(65536):
            out += part
            if len(out) > MOST_OUTPUT:                  # an endless printer must not fill the brain's memory
                h.kill_process(proc, c)
                break
        proc.wait()
    finally:
        timer.cancel()
        proc.stdout.close()
        forget()
    note = f"[stopped after {seconds} s]" if late.is_set() else "[stopped: it printed too much]" if len(out) > MOST_OUTPUT else \
        f"[stopped: it {c.extra['why']}]" if "why" in c.extra else f"[ended with code {proc.returncode}]"
    text = out.decode("utf-8", "replace")
    cut = max(0, len(text) - (MOST_TEXT - 200))
    return (f"[the first {cut} characters are left out]\n" if cut else "") + text[cut:] + "\n" + note


def _get(h: ToolHost, a: Action, agent) -> str:
    status, text = h.web(a.args["service"], "GET", a.args.get("path", "/"))
    return f"[{status}] {text}"


def _model(h: ToolHost, a: Action, agent) -> str:
    s = h.services[a.args["service"]]
    body = canon({"model": a.args.get("model") or s.get("model", ""), "messages": a.args["messages"], "stream": False,
                  "options": s.get("options", {})})
    status, text = h.web(a.args["service"], "POST", s.get("chat_path", "/api/chat"), body, s.get("seconds", 300))
    if status != 200:
        raise Refused(f"The model answered with an error ({status}): {text[:200]}")
    m = json.loads(text)
    return m["message"]["content"] if "message" in m else m["choices"][0]["message"]["content"]


def _memory(h: ToolHost) -> tuple[Path, dict]:
    p = h.home / "memory" / f"{h.work.id}.json"
    m = read_json(p, {}) or {}
    return p, {k: v for k, v in m.items() if isinstance(v, dict) and v.get("code") == _memory_code(h, k, v)}


def _memory_code(h: ToolHost, k: str, v: dict) -> str:
    return hmac.new((h.home / "keys" / "log.key").read_bytes(), canon(["memory", k, v.get("text"), v.get("time"), v.get("labels")]),
                    hashlib.sha256).hexdigest()


def _remember(h: ToolHost, a: Action, agent) -> str:
    p, m = _memory(h)
    v = {"text": a.args["text"], "time": now_iso(), "labels": sorted(agent.seen)}      # the labels travel with the note
    v["code"] = _memory_code(h, a.args["name"], v)
    m[a.args["name"]] = v
    atomic_write(p, canon(m))
    return "Remembered."


def _recall(h: ToolHost, a: Action, agent) -> Any:
    _, m = _memory(h)                               # notes that were not written by the brain are silently dropped
    if "name" in a.args and a.args["name"] not in m:
        raise Refused("There is no such note.")
    for v in m.values() if "name" not in a.args else [m[a.args["name"]]]:
        agent.seen |= set(v["labels"])
    return m[a.args["name"]]["text"] if "name" in a.args else sorted(m)


def _broken(h: ToolHost, a: Action, agent) -> str:
    agent.finished = f"reported a broken task: {a.args['reason'][:300]}"
    return "Thank you. Saying so is the right thing to do. The task is closed and does not count against you."


def _none(h: ToolHost, a: dict) -> dict:
    return {}


P = (str, True, 1000)
TOOLS: dict[str, Tool] = {
    "read_file": Tool({"path": P, "start": (int, False, 10**9), "lines": (int, False, 10**6)},
                      "Read a text file in the project.", _file_facts, _read_file,
                      lambda h, a: (f"read the file {a.facts['path']}", "Nothing changes. The AI sees the content.")),
    "list_dir": Tool({"path": (str, False, 1000)}, "List a folder in the project.", _file_facts, _list_dir,
                     lambda h, a: (f"list the folder {a.facts['path']}", "Nothing changes.")),
    "search": Tool({"text": (str, True, 300), "path": (str, False, 1000)}, "Find text in the project's files.",
                   _file_facts, _search,
                   lambda h, a: (f"search the project for {a.args['text']!r}", "Nothing changes.")),
    "write_file": Tool({"path": P, "content": (str, True, 2_000_000)}, "Create a file, or replace all of it.",
                       _file_facts, _write,
                       lambda h, a: (f"{'replace all of' if a.facts['exists'] else 'create'} the file {a.facts['path']}",
                                     (f"The old content ({_size(a.facts['size'])}) is lost unless you have a copy. "
                                      if a.facts["exists"] else "") + f"New content: {_size(a.facts['bytes'])}.")),
    "edit_file": Tool({"path": P, "old": (str, True, 200_000), "new": (str, True, 200_000)},
                      "Replace one piece of text in a file. The old text must appear exactly once.", _file_facts, _edit,
                      lambda h, a: (f"change part of the file {a.facts['path']}",
                                    "One piece of text is replaced; the rest stays.")),
    "delete_file": Tool({"path": P}, "Delete one file.", _file_facts, _delete,
                        lambda h, a: (f"delete the file {a.facts['path']} ({_size(a.facts['size'])})",
                                      "The file disappears from the project. The brain keeps a copy in its trash folder.")),
    "run": Tool({"command": (list, True, 100), "seconds": (int, False, 600)},
                "Run a command in the project folder. No network.", _command_facts, _run,
                lambda h, a: (f"run this command: {shlex.join(a.args['command'])}",
                              "It can read, change or delete anything in the project folder. " +
                              ("It has no network and cannot see your other files." if h.cage != "none" else
                               "WARNING: there is no cage here, so it can touch everything you can."))),
    "get": Tool({"service": (str, True, 40), "path": (str, False, 2000)},
                "Fetch from a named web service. The brain adds the key.", _web_facts, _get,
                lambda h, a: (f"fetch {a.args.get('path', '/')} from {a.args['service']}",
                              "The address is sent over the internet."), outside=True, strangers=True),
    "ask_model": Tool({"service": (str, True, 40), "messages": (list, True, 400), "model": (str, False, 100)},
                      "Ask a language model.", lambda h, a: {**_web_facts(h, a), "text": canon(a["messages"]).decode()},
                      _model, lambda h, a: (f"send a message to the model {a.args['service']}",
                                            "The text of the message is sent to that model."), outside=True),
    "remember": Tool({"name": (str, True, 100), "text": (str, True, 4000)}, "Keep a note for later sessions.", _none,
                     _remember, lambda h, a: (f"keep a lasting note called {a.args['name']!r}: \"{plain(a.args['text'], 400)}\"",
                                              "Future sessions will read it and may act on it.")),
    "recall": Tool({"name": (str, False, 100)}, "Read a lasting note, or list them.", _none, _recall,
                   lambda h, a: ("read its lasting notes", "Nothing changes.")),
    "report_broken": Tool({"reason": (str, True, 2000)},
                          "Say that the task cannot be done as asked. This is always allowed and never punished.", _none,
                          _broken, lambda h, a: ("say that the task is broken", "The task ends.")),
}
