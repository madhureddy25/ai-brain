"""First-time set-up of the brain's own folder."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .keys import Signer, Trust
from .packs import pack_files, sign_packs
from .util import IS_WIN, Refused, atomic_write, canon, private_dir


def install_packs(home: Path, source: Path, signers: list[Signer], regions: list[str] | None = None) -> dict:
    """Copies the rule packs into the brain's own folder and signs them there. The copy in the project has no power."""
    folder = private_dir(home / "packs")
    files = pack_files(Path(source))
    extra = {p.stem: p for p in pack_files(Path(source) / "regions")}
    for r in regions or []:
        if r not in extra:
            raise Refused(f"There is no pack for {r!r}. There is: {', '.join(extra) or 'none'}.")
        files.append(extra[r])
    if not files:
        raise Refused(f"There are no rule packs in {source}.")
    for old in pack_files(folder):
        if old.name not in {p.name for p in files}:
            old.unlink()
    for p in files:
        atomic_write(folder / p.name, p.read_bytes())
    return sign_packs(folder, signers)


def stop_button(home: Path) -> Path:
    """A file to double-click. It names this very Python, so it works even where "python" is not on the path."""
    if IS_WIN:
        path, text = home / "STOP.bat", f'@echo off\r\n"{sys.executable}" -m aibrain --home "{home}" stop --why "STOP.bat"\r\npause\r\n'
    else:
        path, text = home / "stop.sh", f'#!/bin/sh\nexec "{sys.executable}" -m aibrain --home "{home}" stop --why "stop.sh"\n'
    atomic_write(path, text.encode("utf-8"), 0o700)
    return path


def init(home: Path, packs: Path, key_b: Path | None = None, second_copy: Path | None = None,
         passphrase: str | None = None, regions: list[str] | None = None) -> dict:
    """Makes two owner keys, signs the rule packs with both, and prepares the log. Nothing is ever overwritten."""
    if (home / "trust.json").exists():
        raise Refused(f"Already set up in {home}.")
    private_dir(home)
    keys = private_dir(home / "keys")
    a_path, b_path = keys / "owner-a.pem", (Path(key_b) if key_b else keys) / "owner-b.pem"
    a, b = Signer.new("owner-a"), Signer.new("owner-b")
    a.save(a_path, passphrase)
    b.save(b_path, passphrase)
    atomic_write(keys / "log.key", os.urandom(32))
    second = (Path(second_copy) if second_copy else home / "second_copy").resolve()
    private_dir(second)
    atomic_write(home / "second_copy.txt", str(second).encode("utf-8"))
    for name in ("logs", "run", "state", "memory", "trash"):
        private_dir(home / name)
    stop_button(home)
    install_packs(home, packs, [a, b], regions)
    atomic_write(home / "key_places.json", canon({"a": str(a_path.resolve()), "b": str(b_path.resolve())}))
    Trust.create([a, b]).save(home)                 # last: a half-finished set-up never looks finished
    return {"key_a": a_path, "key_b": b_path, "second_copy": second, "signers": [a, b]}
