"""Rule packs: signed JSON files that say what is allowed, what a person must approve, and what is blocked.

How a decision is made:
  * in the base pack the strictest matching rule wins, and no matching rule means "block";
  * every other pack is a "stricter" pack: it can only turn a yes into a question or a no, never the other way round;
  * the files are read and compared again before every action, so an edit is noticed before it can matter.
"""
from __future__ import annotations

import functools
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .keys import Signer, Trust
from .util import Refused, atomic_write, canon, read_json, sha

ALLOW, ASK, BLOCK = "allow", "ask", "block"
STRICT = {ALLOW: 0, ASK: 1, BLOCK: 2}
CONDITIONS = {"path", "max_bytes", "text_has", "service", "service_not", "command_starts", "command_not", "labels_any", "agent_has_seen",
              "name", "name_not", "after_strangers"}
LIMITS = {"questions_per_10_min": 10, "questions_waiting": 3, "actions_per_minute": 600, "answer_within_s": 120}


class RulesChanged(Refused):
    """The rules on disk are not the rules the owners signed."""


@dataclass(frozen=True)
class Decision:
    tier: str
    rule: str
    because: str

    def stricter(self, other: Decision) -> Decision:
        return other if STRICT[other.tier] > STRICT[self.tier] else self


@functools.lru_cache(maxsize=4096)
def _glob(pattern: str) -> re.Pattern:
    out = ""
    for part in re.split(r"(\*\*/|\*\*|\*|\?)", pattern.casefold()):
        out += {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
    return re.compile(out + r"\Z", re.S)


def path_matches(path: str, patterns) -> bool:
    """Capital letters never matter, because on Windows and Mac `.GIT/config` is `.git/config`."""
    p = path.casefold()
    return any(_glob(g).match(p) for g in patterns)


def _applies(rule: dict, tool: str, facts: dict) -> bool:
    if tool not in rule["tool"] and "*" not in rule["tool"]:
        return False
    for key, want in rule.get("if", {}).items():
        if key == "path":
            path = facts.get("path")
            if path is None or not path_matches(path, want.get("in", ["**"])) or path_matches(path, want.get("not_in", [])):
                return False
        elif key == "max_bytes":
            if facts.get("bytes", 0) > want:
                return False
        elif key == "text_has":
            if not any(re.search(x, facts.get("text", ""), re.I) for x in want):
                return False
        elif key == "service":
            if facts.get("service") not in want:
                return False
        elif key == "service_not":
            if facts.get("service") in want:
                return False
        elif key == "command_starts":
            if not any(facts.get("command", [])[:len(w)] == w for w in want):
                return False
        elif key == "command_not":
            if any(facts.get("command", [])[:len(w)] == w for w in want):
                return False
        elif key == "name":
            if facts.get("name") not in want:
                return False
        elif key == "name_not":
            if facts.get("name") in want:
                return False
        elif key == "after_strangers":
            if ("strangers" in facts.get("seen", ())) != want:
                return False
        elif key == "labels_any":
            if not set(want) & set(facts.get("labels", ())):
                return False
        elif key == "agent_has_seen":
            if not set(want) & set(facts.get("seen", ())):
                return False
    return True


def _check_shape(name: str, pack: dict) -> None:
    def bad(why: str):
        raise Refused(f"Rule pack {name}: {why}")
    if not isinstance(pack, dict) or pack.get("kind") not in ("base", "stricter"):
        bad("'kind' must be 'base' or 'stricter'.")
    if not isinstance(pack.get("rules"), list):
        bad("'rules' must be a list.")
    for r in pack["rules"]:
        if not isinstance(r, dict) or not {"id", "tool", "then", "because"} <= set(r):
            bad("every rule needs id, tool, then and because.")
        if isinstance(r["tool"], str):
            r["tool"] = [r["tool"]]
        if r["then"] not in STRICT:
            bad(f"rule {r['id']}: 'then' must be allow, ask or block.")
        if pack["kind"] == "stricter" and r["then"] == ALLOW:
            bad(f"rule {r['id']}: a stricter pack cannot allow anything.")
        if unknown := set(r.get("if", {})) - CONDITIONS:
            bad(f"rule {r['id']}: unknown condition {sorted(unknown)}. An unread condition could loosen the rule.")
        for x in r.get("if", {}).get("text_has", []):
            re.compile(x)
    if unknown := set(pack.get("limits", {})) - set(LIMITS):
        bad(f"unknown limit {sorted(unknown)}.")


# ------------------------------------------------------------------------------------------------ signing
def pack_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob("*.json") if p.name not in ("SIGNED.json", "pack.schema.json"))


def sign_packs(folder: Path, signers: list[Signer]) -> dict:
    files = {}
    base = 0
    for p in pack_files(folder):
        data = p.read_bytes()
        try:
            pack = json.loads(data)
        except ValueError as e:
            raise Refused(f"Rule pack {p.name} is not valid JSON: {e}") from e
        _check_shape(p.name, pack)
        base += pack["kind"] == "base"
        files[p.name] = sha(data)
    if base != 1:
        raise Refused("There must be exactly one base pack.")
    old = read_json(folder / "SIGNED.json", {}) or {}
    body = {"files": files, "version": int(old.get("body", {}).get("version", 0)) + 1}
    atomic_write(folder / "SIGNED.json", canon({"body": body, "sigs": [s.sign("rules", body) for s in signers]}), 0o644)
    return body


# ------------------------------------------------------------------------------------------------ using them
class Packs:
    def __init__(self, folder: Path, trust: Trust, at_least: int = 0) -> None:
        self.folder = folder
        try:
            self._signed = (folder / "SIGNED.json").read_bytes()
            signed = json.loads(self._signed)
            trust.check("rules", signed["body"], signed["sigs"])
            files, self.version = signed["body"]["files"], signed["body"]["version"]
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise RulesChanged("The rule packs are not signed. Sign them with: aibrain sign") from e
        except Refused as e:
            raise RulesChanged(f"The rule packs are not signed by the owners. {e}") from e
        if self.version < at_least:
            raise RulesChanged(f"These are old rules (version {self.version}; version {at_least} was already in use).")
        self._pinned: dict[str, str] = files
        packs = []
        for name, data in self._read_checked().items():     # the very bytes that were checked are the ones used
            packs.append(json.loads(data))
            _check_shape(name, packs[-1])
        self.base = next(p for p in packs if p["kind"] == "base")
        self.stricter = [p for p in packs if p["kind"] == "stricter"]
        self.names = [p.get("pack", "?") for p in packs]
        self.traps = [t for p in packs for t in p.get("traps", [])]
        self.labels: dict[str, list[str]] = {}
        for p in packs:
            for label, globs in p.get("labels", {}).items():
                self.labels.setdefault(label, []).extend(globs)
        self.limits = dict(LIMITS)
        for p in packs:                             # the smallest number wins
            for k, v in p.get("limits", {}).items():
                self.limits[k] = v if p["kind"] == "base" else min(self.limits[k], v)
        self.digest = sha(canon(files))

    def _read_checked(self) -> dict[str, bytes]:
        out = {}
        try:
            if (self.folder / "SIGNED.json").read_bytes() != self._signed:
                raise RulesChanged("The signature file of the rules was changed.")
            if {p.name for p in pack_files(self.folder)} != set(self._pinned):
                raise RulesChanged("A rule file was added or removed.")
            for name, want in self._pinned.items():
                out[name] = (self.folder / name).read_bytes()
                if sha(out[name]) != want:
                    raise RulesChanged(f"The rule file {name} was changed.")
        except OSError as e:
            raise RulesChanged(f"A rule file cannot be read ({type(e).__name__}).") from e
        return out

    check_unchanged = _read_checked

    def decide(self, tool: str, facts: dict) -> Decision:
        found: Decision | None = None
        for r in self.base["rules"]:
            if _applies(r, tool, facts):
                d = Decision(r["then"], r["id"], r["because"])
                found = d if found is None else found.stricter(d)
        if found is None:
            return Decision(BLOCK, "no-rule", "No rule allows this, so it is blocked.")
        for p in self.stricter:
            for r in p["rules"]:
                if _applies(r, tool, facts):
                    found = found.stricter(Decision(r["then"], f"{p.get('pack', '?')}/{r['id']}", r["because"]))
        return found

    def is_trap(self, path: str) -> bool:
        return path_matches(path, self.traps)

    def labels_of(self, path: str) -> set[str]:
        return {label for label, globs in self.labels.items() if path_matches(path, globs)}
