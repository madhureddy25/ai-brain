"""Owner keys and signatures (Ed25519). Two different keys are needed to restart, or to change rules or code."""
from __future__ import annotations

import base64
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .util import Refused, atomic_write, canon, read_json, sha

THRESHOLD = 2


def _message(purpose: str, payload: dict) -> bytes:
    # The purpose is part of what is signed: a signature for a rule change can never be used as a restart.
    return b"aibrain/1:" + purpose.encode() + b"\0" + canon(payload)


class Signer:
    def __init__(self, private: Ed25519PrivateKey, name: str = "") -> None:
        self._private = private
        self.name = name
        self.public = private.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
        self.id = sha(self.public)[:16]

    @classmethod
    def new(cls, name: str = "") -> Signer:
        return cls(Ed25519PrivateKey.generate(), name)

    @classmethod
    def load(cls, path: Path, passphrase: str | None = None) -> Signer:
        try:
            key = ser.load_pem_private_key(Path(path).read_bytes(), passphrase.encode() if passphrase else None)
        except OSError as e:
            raise Refused(f"Key file not found: {path} ({e.strerror})") from e
        except (ValueError, TypeError) as e:
            raise Refused(f"Could not open key {path}: wrong passphrase, or not a key file.") from e
        if not isinstance(key, Ed25519PrivateKey):
            raise Refused(f"{path} is not an AI Brain key.")
        return cls(key, Path(path).stem)

    def save(self, path: Path, passphrase: str | None = None) -> None:
        how = ser.BestAvailableEncryption(passphrase.encode()) if passphrase else ser.NoEncryption()
        pem = self._private.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, how)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        if Path(path).exists():
            raise Refused(f"{path} already exists. Keys are never overwritten.")
        atomic_write(Path(path), pem, 0o600)

    def sign(self, purpose: str, payload: dict) -> dict:
        return {"key": self.id, "sig": base64.b64encode(self._private.sign(_message(purpose, payload))).decode()}

    def card(self) -> dict:
        return {"id": self.id, "name": self.name, "public": base64.b64encode(self.public).decode()}


class Trust:
    """The list of owner keys. It is signed by every key on it, so it cannot be swapped quietly."""

    def __init__(self, body: dict, sigs: list) -> None:
        self.body, self.sigs = body, sigs
        self.home_id = body["home"]
        self.keys: dict[str, Ed25519PublicKey] = {}
        for card in body["keys"]:
            raw = base64.b64decode(card["public"])
            if sha(raw)[:16] != card["id"]:
                raise Refused("The list of owner keys is damaged.")
            self.keys[card["id"]] = Ed25519PublicKey.from_public_bytes(raw)
        if len(self.keys) < THRESHOLD:
            raise Refused("At least two different owner keys are needed.")
        self.check("trust", body, sigs, need=len(self.keys))

    @classmethod
    def create(cls, signers: list[Signer]) -> Trust:
        body = {"home": os.urandom(8).hex(), "keys": [s.card() for s in signers]}
        return cls(body, [s.sign("trust", body) for s in signers])

    @classmethod
    def load(cls, home: Path) -> Trust:
        data = read_json(home / "trust.json")
        if not isinstance(data, dict):
            raise Refused(f"The AI Brain is not set up in {home}. Run: aibrain init")
        try:
            return cls(data["body"], data["sigs"])
        except (KeyError, TypeError, ValueError) as e:
            raise Refused("The list of owner keys is damaged.") from e

    def save(self, home: Path) -> None:
        atomic_write(home / "trust.json", canon({"body": self.body, "sigs": self.sigs}))

    def check(self, purpose: str, payload: dict, sigs, need: int = THRESHOLD) -> list[str]:
        """Returns the ids of the keys that signed. Raises unless enough *different* owner keys did."""
        good: set[str] = set()
        message = _message(purpose, payload)
        for s in sigs if isinstance(sigs, list) else []:
            try:
                self.keys[s["key"]].verify(base64.b64decode(s["sig"], validate=True), message)
                good.add(s["key"])
            except (KeyError, TypeError, ValueError, InvalidSignature):
                continue
        if len(good) < need:
            raise Refused(f"Needs {need} different owner keys; {len(good)} valid.")
        return sorted(good)
