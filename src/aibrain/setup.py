"""First-time set-up of the brain's own folder."""
from __future__ import annotations

import os
import platform
import shlex
import sys
import time
from pathlib import Path

from .keys import Signer, Trust
from .packs import pack_files, sign_packs
from .util import IS_WIN, Refused, atomic_write, canon, private_dir, sha


def install_packs(home: Path, source: Path, signers: list[Signer], regions: list[str] | None = None, drop: list[str] | None = None) -> dict:
    """Copies the rule packs into the brain's own folder and signs them there. The copy in the project has no power.

    The packs of a region that was chosen earlier stay in force until somebody drops them by name."""
    folder = private_dir(home / "packs")
    files = pack_files(Path(source))
    if not files:
        raise Refused(f"There are no rule packs in {source}.")
    extra, installed = {p.stem: p for p in pack_files(Path(source) / "regions")}, pack_files(folder)
    for r in [*(regions or []), *(drop or [])]:
        if r not in extra:
            raise Refused(f"There is no pack for {r!r}. There is: {', '.join(extra) or 'none'}.")
    wanted = (set(regions or []) | {p.stem for p in installed if p.stem in extra}) - set(drop or [])
    files += [extra[r] for r in sorted(wanted)]
    gone = [p for p in installed if p.name not in {f.name for f in files}]
    for old in gone:
        old.unlink()
    for p in files:
        atomic_write(folder / p.name, p.read_bytes())
    return {**sign_packs(folder, signers), "dropped": [p.stem for p in gone]}


def not_in_force(home: Path, source: Path) -> list[str]:
    """The rule packs of this folder that differ from the signed ones: after an update, or because somebody changed them."""
    try:
        signed = {p.name: p.read_bytes() for p in pack_files(home / "packs")}
        always = {p.name: p.read_bytes() for p in pack_files(source)}
        regions = {p.name: p.read_bytes() for p in pack_files(source / "regions") if p.name in signed}
    except OSError:
        return []
    return sorted(n for n, text in {**always, **regions}.items() if signed and signed.get(n) != text)


GO = Path(__file__).resolve().parents[2] / "core-go" / "bin"


def choose_service(home: Path, which: str, signers: list[Signer]) -> str:
    """Which program is the stop service from its next start on: "python", "go" (the one that comes with this), or a path."""
    chosen = home / "core_program.json"
    if which == "python":
        Trust.load(home).check("core-program", {"file": "python"}, [s.sign("core-program", {"file": "python"}) for s in signers])
        chosen.unlink(missing_ok=True)
        return "the Python version"
    machine = {"x86_64": "amd64", "AMD64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine(), platform.machine())
    path = GO / f"aibrain-core-{platform.system().lower()}-{machine}{'.exe' if IS_WIN else ''}" if which == "go" else Path(which)
    try:
        data = path.read_bytes()
    except OSError as e:
        raise Refused(f"There is no program {path}. To build it: see core-go/README.md") from e
    body = {"file": path.name, "sha256": sha(data)}
    sigs = [s.sign("core-program", body) for s in signers]
    Trust.load(home).check("core-program", body, sigs)
    private_dir(home / "bin")
    atomic_write(home / "bin" / path.name, data, 0o700)
    atomic_write(chosen, canon({"body": body, "sigs": sigs}))
    return f"{path.name} ({len(data) / 1e6:.1f} MB, fingerprint {body['sha256'][:16]})"


def stop_button(home: Path) -> Path:
    """A file to double-click. First it puts the stop file there, which needs no Python and works within a tenth of a second.
    Then it asks what happened. It names this very Python, so that works even where "python" is not on the path."""
    note = '{"who":"the stop button","why":"double-clicked"}'
    if IS_WIN:
        py, where = (str(x).replace("%", "%%") for x in (sys.executable, home))         # in a .bat file, % starts a variable
        path, text = home / "STOP.bat", (f'@echo off\r\nchcp 65001 >nul\r\n>"{where}\\state\\STOPPED" echo {note}\r\n'
                                                f'"{py}" -m aibrain --home "{where}" stop --why "STOP.bat"\r\npause\r\n')
    else:
        path, text = home / "stop.sh", (f"#!/bin/sh\nprintf '%s' '{note}' > {shlex.quote(str(home / 'state' / 'STOPPED'))}\n"
                                        f"exec {shlex.quote(sys.executable)} -m aibrain --home {shlex.quote(str(home))} stop --why stop.sh\n")
    atomic_write(path, text.encode("utf-8"), 0o700)
    return path


def init(home: Path, packs: Path, key_b: Path | None = None, second_copy: Path | None = None,
         passphrase: str | None = None, regions: list[str] | None = None) -> dict:
    """Makes two owner keys, signs the rule packs with both, and prepares the log. Nothing is ever overwritten."""
    if (home / "trust.json").exists():
        raise Refused(f"Already set up in {home}.")
    for what, folder in (("second key", key_b), ("second copy of the log", second_copy)):
        if folder and not Path(folder).is_dir():
            raise Refused(f"The folder for the {what} does not exist: {folder}. Is the USB stick plugged in?")
    if key_b and (Path(key_b) / "owner-b.pem").exists():
        raise Refused(f"There is already a key in {key_b}. It may belong to another AI Brain, so it is left alone. Choose another folder.")
    private_dir(home)
    keys = private_dir(home / "keys")
    for left in keys.glob("owner-*.pem"):            # from a set-up that never finished; such a key was never in force
        left.rename(left.with_name(f"{left.name}.unused-{time.time_ns()}"))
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
