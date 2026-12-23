"""Which code is running? The owners sign a list of the brain's own files. Start is refused if anything differs.

This is done in software only. It does not use a security chip, so someone with administrator rights could replace the
check itself. It does catch accidental and ordinary changes, and it lets an outsider check a signed statement.
"""
from __future__ import annotations

import json
from pathlib import Path

from .chainlog import verify
from .keys import Signer, Trust
from .util import Refused, atomic_write, canon, now_iso, read_json, sha

CODE = Path(__file__).resolve().parent


def measure(folder: Path = CODE) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): sha(p.read_bytes()) for p in sorted(folder.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def sign_code(home: Path, signers: list[Signer], folder: Path = CODE) -> str:
    body = {"files": measure(folder)}
    atomic_write(home / "code.json", canon({"body": body, "sigs": [s.sign("code", body) for s in signers]}))
    Trust.load(home).check("code", body, [s.sign("code", body) for s in signers])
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
    n, head, problem, _ = verify(home / "logs" / "log.jsonl", Path((home / "second_copy.txt").read_text("utf-8")) / "heads.txt",
                                 (home / "keys" / "log.key").read_bytes())
    s = _statement_key(home)
    signed = read_json(home / "packs" / "SIGNED.json", {}) or {}
    body = {"your_code": code, "time": now_iso(), "code": sha(canon(measure(folder))), "rules": sha(canon(signed.get("body", {}))),
            "log_lines": n, "log_head": head, "log_good": problem is None}
    return {"body": body, "key": s.card(), "sig": s.sign("statement", body)}


def check_proof(proof: dict, code: str, known_key: str) -> dict:
    """Run by the outsider. `known_key` is the id they were given earlier, by another way."""
    import base64

    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    from .keys import _message
    try:
        raw = base64.b64decode(proof["key"]["public"])
        if sha(raw)[:16] != known_key or proof["sig"]["key"] != known_key:
            raise Refused("This statement was signed by a different brain.")
        Ed25519PublicKey.from_public_bytes(raw).verify(base64.b64decode(proof["sig"]["sig"]), _message("statement", proof["body"]))
    except (KeyError, TypeError, ValueError, InvalidSignature) as e:
        raise Refused("The signature of this statement is wrong.") from e
    if proof["body"]["your_code"] != code:
        raise Refused("This is an old statement: it does not carry your one-time code.")
    return json.loads(json.dumps(proof["body"]))
