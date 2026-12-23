"""Which code is running? The owners sign a list of the brain's own files. Start is refused if anything differs.

The check itself is software, so someone with administrator rights could replace it. It does catch accidental and ordinary
changes, and it lets an outsider check a signed statement. The key for that statement can live in the security chip of the
computer ("aibrain chip use"), so that no other computer can make one.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from .chainlog import verify_all
from .chip import NAME, Chip, good
from .keys import Signer, Trust, _message
from .util import Refused, atomic_write, canon, now_iso, read_json, sha

CODE = Path(__file__).resolve().parent


def measure(folder: Path = CODE) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in sorted(folder.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def sign_code(home: Path, signers: list[Signer], folder: Path = CODE) -> str:
    body = {"files": measure(folder)}
    sigs = [s.sign("code", body) for s in signers]
    Trust.load(home).check("code", body, sigs)
    atomic_write(home / "code.json", canon({"body": body, "sigs": sigs}))
    return f"Signed {len(body['files'])} code files."


def check_code(home: Path, folder: Path = CODE) -> str:
    signed = read_json(home / "code.json")
    if not isinstance(signed, dict):
        raise Refused("The code was never signed. Run: aibrain code sign")
    try:
        Trust.load(home).check("code", signed["body"], signed["sigs"])
        want = signed["body"]["files"]
    except (KeyError, TypeError) as e:
        raise Refused("The signed list of code files is damaged.") from e
    have = measure(folder)
    if bad := sorted(set(want.items()) ^ set(have.items())):
        raise Refused(f"The brain's own code was changed ({bad[0][0]}), so it does not start.")
    return f"The code is what the owners signed: {len(have)} files."


def _statement_key(home: Path) -> Signer:
    path = home / "keys" / "statement.pem"
    if not path.exists():
        Signer.new("statement").save(path)
    return Signer.load(path)


def prove(home: Path, code: str, folder: Path = CODE) -> dict:
    """A signed statement for someone outside: which code, which rules and which log this brain has. No contents."""
    n, head, problem, _ = verify_all(home / "logs", Path((home / "second_copy.txt").read_text("utf-8").strip()), (home / "keys" / "log.key").read_bytes())
    signed, service = read_json(home / "packs" / "SIGNED.json", {}) or {}, read_json(home / "core_program.json", {}) or {}
    body = {"your_code": code, "time": now_iso(), "code": sha(canon(measure(folder))), "rules": sha(canon(signed.get("body", {}))),
            "stop_service": (service.get("body") or {}).get("sha256", "part of the code"), "log_lines": n, "log_head": head, "log_good": problem is None}
    if chosen := read_json(home / "chip.json"):
        with Chip(chosen["name"], make=False) as c:         # no quiet fall-back to the key file: the outsider expects the chip
            return {"body": body, "key": {"id": c.id, "name": "security chip", "public": base64.b64encode(c.public).decode(), "kind": "chip"},
                    "sig": {"key": c.id, "sig": base64.b64encode(c.sign(_message("statement", body))).decode()}}
    s = _statement_key(home)
    return {"body": body, "key": s.card(), "sig": s.sign("statement", body)}


def use_chip(home: Path, on: bool = True) -> str:
    """From now on, statements are signed inside the security chip of this computer. Returns the id to give to outsiders."""
    if not on:
        (home / "chip.json").unlink(missing_ok=True)
        return ""
    with Chip() as c:
        test = b"aibrain chip test " + now_iso().encode()
        if not good(c.public, test, c.sign(test)) or good(c.public, test + b"x", c.sign(test)):
            raise Refused("The chip's signature could not be checked, so it is not used.")
        atomic_write(home / "chip.json", canon({"name": NAME, "id": c.id}))
        return c.id


def check_proof(proof: dict, code: str, known_key: str) -> dict:
    """Run by the outsider. `known_key` is the id they were given earlier, by another way."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        raw = base64.b64decode(proof["key"]["public"])
        if sha(raw)[:16] != known_key or proof["sig"]["key"] != known_key:
            raise Refused("This statement was signed by a different brain.")
        message, sig = _message("statement", proof["body"]), base64.b64decode(proof["sig"]["sig"])
        if len(raw) == 65:                                  # a key of the chip (P-256); the others are 32 bytes long
            if not good(raw, message, sig):
                raise Refused("The signature of this statement is wrong.")
        else:
            Ed25519PublicKey.from_public_bytes(raw).verify(sig, message)
    except (KeyError, TypeError, ValueError, InvalidSignature) as e:
        raise Refused("The signature of this statement is wrong.") from e
    if proof["body"]["your_code"] != code:
        raise Refused("This is an old statement: it does not carry your one-time code.")
    return json.loads(json.dumps(proof["body"]))
