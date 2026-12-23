"""The Windows code, run with stand-ins for the parts of Windows it talks to. This finds slips in our own code. It does not
show that Windows itself behaves as we think: for that, somebody has to run it on Windows (docs/WINDOWS.md)."""
import ctypes
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

from aibrain import core, setup, winjob
from aibrain.util import IS_WIN

pytestmark = pytest.mark.skipif(IS_WIN, reason="the real thing is there")


class Func:
    """Stands in for one function of a Windows library and writes down how it was called."""

    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, *args):
        self.calls.append(args)
        return self.answer(*args) if callable(self.answer) else self.answer


@pytest.fixture
def windows(monkeypatch):
    """Two running "processes": 100 and 200. Handles are the process number plus 7000."""
    procs, error, opened = {100: 1111, 200: 2222}, [0], []

    def open_process(_access, _inherit, pid):
        error[0] = 0 if pid in procs else 87
        if pid in procs:
            opened.append((pid + 7000,))
        return pid + 7000 if pid in procs else 0

    def times(h, born, *_):
        ctypes.cast(born, ctypes.POINTER(ctypes.c_uint64))[0] = procs[h - 7000]
        return 1
    kernel = SimpleNamespace(OpenProcess=Func(open_process), CloseHandle=Func(1), GetProcessTimes=Func(times),
                             WaitForSingleObject=Func(lambda h, _ms: 0x102 if h - 7000 in procs else 0), CreateJobObjectW=Func(9000),
                             SetInformationJobObject=Func(1), AssignProcessToJobObject=Func(1), TerminateJobObject=Func(1))
    nt = SimpleNamespace(NtResumeProcess=Func(0))
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **_: {"kernel32": kernel, "ntdll": nt}[name], raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: error[0], raising=False)
    monkeypatch.setattr(core, "IS_WIN", True)
    monkeypatch.setattr(winjob, "_libraries", None, raising=False)
    killed = []

    def taskkill(argv, **_):
        assert argv[:4] == ["taskkill", "/F", "/T", "/PID"]
        killed.append(int(argv[4]))
        if int(argv[4]) != 200:                             # 200 is a stubborn one
            procs.pop(int(argv[4]), None)
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(core.subprocess, "run", taskkill)
    return SimpleNamespace(kernel=kernel, nt=nt, procs=procs, killed=killed, error=error, opened=opened)


def test_the_box_has_the_size_windows_expects(monkeypatch):
    """The sizes are those of the 64-bit Windows headers. On Linux a DWORD is wider, so it is set to Windows' width here."""
    import importlib
    from ctypes import wintypes
    monkeypatch.setattr(wintypes, "DWORD", ctypes.c_uint32)
    m = importlib.reload(winjob)
    assert (ctypes.sizeof(m._Basic), ctypes.sizeof(m._Io), ctypes.sizeof(m._Extended)) == (64, 48, 144)
    assert m._Basic.LimitFlags.offset == 16 and m._Basic.ActiveProcessLimit.offset == 40 and m._Extended.JobMemoryLimit.offset == 120
    monkeypatch.undo()
    importlib.reload(winjob)


def test_a_stop_on_windows_checks_what_is_left(windows):
    one, two = core.describe_pid(100, True), core.describe_pid(200, True)
    assert one["born"] == "1111" and core.alive(one) and core.alive(two)
    core.kill(one)
    core.kill(two)
    assert windows.killed == [100, 200] and not core.alive(one) and core.alive(two)
    c = SimpleNamespace(cv=threading.Condition(), brains={"b": SimpleNamespace(targets={"x": one, "stubborn": two})}, _wait_dead=core.Core._wait_dead)
    assert core.Core._kill_all(c) == ["stubborn"]
    assert windows.kernel.CloseHandle.calls == windows.opened                                          # every handle is given back


def test_a_recycled_process_number_is_left_alone(windows, monkeypatch):
    t = core.describe_pid(100)
    windows.procs[100] = 3333                               # the program ended, and Windows gave its number to another one
    core.kill(t)
    assert windows.killed == [] and not core.alive(t)
    windows.procs[100] = 1111
    assert core.alive(t)
    monkeypatch.setattr(winjob, "born", lambda _pid: 1 / 0)         # if looking itself fails, it counts as alive: kill it, and say so
    assert core.alive(t)
    core.kill(t)
    assert windows.killed == [100]


def test_a_job_is_filled_before_the_program_runs_and_ended_once(windows):
    job, proc = winjob.Job(1024, 64), SimpleNamespace(_handle=77, kill=Func(None))
    job.adopt(proc)
    assert windows.kernel.AssignProcessToJobObject.calls == [(9000, 77)] and windows.nt.NtResumeProcess.calls == [(77,)]
    job.end()
    job.end()                                               # a handle closed twice could be somebody else's by then
    assert len(windows.kernel.TerminateJobObject.calls) == 1 and windows.kernel.CloseHandle.calls == [(9000,)]
    windows.nt.NtResumeProcess.answer = -1073741790
    with pytest.raises(OSError):
        winjob.Job(1024, 64).adopt(proc)
    assert proc.kill.calls                                  # a program that never woke up is not left behind


def test_the_stop_button_for_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "IS_WIN", True)
    home = tmp_path / "my 100% home"
    home.mkdir()
    text = setup.stop_button(home).read_bytes().decode("utf-8")
    lines = text.split("\r\n")
    assert lines[:2] == ["@echo off", "chcp 65001 >nul"] and lines[2].startswith('>"') and "100%% home\\state\\STOPPED" in lines[2]
    assert "-m aibrain" not in lines[2] and f'"{sys.executable}" -m aibrain' in lines[3]


# ------------------------------------------------------------------------------------------------ the security chip
class FakeNcrypt:
    """Stands in for Windows' ncrypt.dll with a chip behind it: takes and gives back what its documentation says."""

    def __init__(self):
        self.keys, self.handles, self.next, self.freed, self.broken = {}, {}, 100, [], None

    def _new(self, out, what):
        self.next += 1
        self.handles[self.next] = what
        out._obj.value = self.next
        return 0

    def NCryptOpenStorageProvider(self, out, name, flags):
        return self._new(out, "provider") if name == "Microsoft Platform Crypto Provider" and self.broken != "no chip" else 0x80090030 - 2**32

    def NCryptOpenKey(self, provider, out, name, spec, flags):
        assert self.handles[provider.value] == "provider"
        return self._new(out, name) if name in self.keys else 0x80090016 - 2**32

    def NCryptCreatePersistedKey(self, provider, out, kind, name, spec, flags):
        from cryptography.hazmat.primitives.asymmetric import ec
        assert kind == "ECDSA_P256" and self.handles[provider.value] == "provider"
        self.keys[name] = [ec.generate_private_key(ec.SECP256R1()), False]
        return self._new(out, name)

    def NCryptFinalizeKey(self, key, flags):
        self.keys[self.handles[key.value]][1] = True
        return 0

    def NCryptExportKey(self, key, other, kind, params, buf, size, got, flags):
        k, ready = self.keys[self.handles[key.value]]
        n = k.public_key().public_numbers()
        assert ready and kind == "ECCPUBLICBLOB" and size >= 72
        ctypes.memmove(buf, b"ECS1" + (32).to_bytes(4, "little") + n.x.to_bytes(32, "big") + n.y.to_bytes(32, "big"), 72)
        got._obj.value = 72
        return 0

    def NCryptSignHash(self, key, padding, digest, n, buf, size, got, flags):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import Prehashed, decode_dss_signature
        assert padding is None and n == len(digest) == 32 and size == 64
        r, s = decode_dss_signature(self.keys[self.handles[key.value]][0].sign(digest, ec.ECDSA(Prehashed(hashes.SHA256()))))
        ctypes.memmove(buf, r.to_bytes(32, "big") + s.to_bytes(32, "big"), 64)
        got._obj.value = 64
        return 0

    def NCryptDeleteKey(self, key, flags):
        del self.keys[self.handles.pop(key.value)]
        return 0

    def NCryptFreeObject(self, handle):
        self.freed.append(self.handles.pop(handle.value))
        return 0


@pytest.fixture
def ncrypt(monkeypatch):
    from aibrain import chip
    fake = FakeNcrypt()
    monkeypatch.setattr(chip, "_library", lambda: fake)
    return fake


def test_statements_signed_in_the_chip(box, ncrypt):
    from aibrain import attest
    from aibrain.util import Refused
    known = attest.use_chip(box.home)
    p = attest.prove(box.home, "code-1")
    assert p["key"]["id"] == known and p["key"]["kind"] == "chip" and attest.check_proof(p, "code-1", known)["log_good"]
    for bad in ({**p, "body": {**p["body"], "log_lines": 0}}, {**p, "sig": {**p["sig"], "sig": "AAAA"}}):
        with pytest.raises(Refused, match="wrong"):
            attest.check_proof(bad, "code-1", known)
    with pytest.raises(Refused, match="old statement"):
        attest.check_proof(p, "code-2", known)
    ncrypt.keys.clear()                                     # another computer: the same files, but not the same chip
    with pytest.raises(Refused):
        attest.prove(box.home, "code-1")
    other = attest.use_chip(box.home)
    with pytest.raises(Refused, match="different brain"):
        attest.check_proof(attest.prove(box.home, "code-1"), "code-1", known)
    assert other != known and ncrypt.handles == {}          # everything taken from Windows was given back
    attest.use_chip(box.home, False)
    assert "kind" not in attest.prove(box.home, "code-1")["key"]


def test_no_chip_is_said_clearly(ncrypt, box):
    from aibrain import attest
    from aibrain.util import Refused
    ncrypt.broken = "no chip"
    with pytest.raises(Refused, match="find a security chip.*0x80090030"):
        attest.use_chip(box.home)
    assert ncrypt.handles == {} and not (box.home / "chip.json").exists()


def test_without_windows_the_chip_says_so():
    r = subprocess.run([sys.executable, "-m", "aibrain", "chip", "check"], capture_output=True, text=True)
    assert r.returncode == 2 and "only be used on Windows" in r.stderr
