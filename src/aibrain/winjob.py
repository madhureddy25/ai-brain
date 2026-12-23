"""Windows only: looking at processes, and "jobs". A job is a box around a process and everything it starts.

The brain holds the only handle to the box, so if the brain dies, Windows itself closes the box and the agent dies too.
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes as w

KILL_ON_CLOSE, ACTIVE_LIMIT, JOB_MEMORY = 0x2000, 0x8, 0x200
SUSPENDED = 0x4
SEE, WAIT_FOR = 0x1000, 0x100000                    # the rights to look at a process and to wait for it
STILL_RUNNING, NOT_ALLOWED = 0x102, 5


class _Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]


class _Io(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes", "Other")]


class _Extended(ctypes.Structure):
    _fields_ = [("Basic", _Basic), ("Io", _Io), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


_libraries = None


def _windows():
    """The two Windows libraries we use, told once what their functions take and give back."""
    global _libraries
    if _libraries is None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)                                     # type: ignore[attr-defined,unused-ignore]
        nt = ctypes.WinDLL("ntdll")                                                            # type: ignore[attr-defined,unused-ignore]
        k.CreateJobObjectW.restype = k.OpenProcess.restype = w.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        k.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.WaitForSingleObject.argtypes, k.WaitForSingleObject.restype = [w.HANDLE, w.DWORD], w.DWORD
        k.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
        nt.NtResumeProcess.argtypes, nt.NtResumeProcess.restype = [w.HANDLE], ctypes.c_long
        _libraries = k, nt
    return _libraries


def _last_error() -> int:
    return ctypes.get_last_error()                                                             # type: ignore[attr-defined,unused-ignore]


def born(pid: int) -> str | None:
    """When this process was started, or None if no such process is running. "?" means: it runs, but we may not look."""
    k, _ = _windows()
    h = k.OpenProcess(SEE | WAIT_FOR, False, pid)
    if not h:
        return "?" if _last_error() == NOT_ALLOWED else None
    try:
        if k.WaitForSingleObject(h, 0) != STILL_RUNNING:
            return None                             # it has ended; only its number is still taken
        t = [w.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(h, *(ctypes.pointer(x) for x in t)):
            return "?"
        return str(t[0].dwHighDateTime << 32 | t[0].dwLowDateTime)
    finally:
        k.CloseHandle(h)


class Job:
    def __init__(self, memory_mb: int, processes: int) -> None:
        self._k, self._nt = _windows()
        self._lock = threading.Lock()
        self._h = self._k.CreateJobObjectW(None, None)
        info = _Extended()
        info.Basic.LimitFlags = KILL_ON_CLOSE | ACTIVE_LIMIT | JOB_MEMORY
        info.Basic.ActiveProcessLimit = processes
        info.JobMemoryLimit = memory_mb << 20
        if not self._h or not self._k.SetInformationJobObject(self._h, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise OSError(_last_error(), "could not make a Windows job")

    def adopt(self, proc) -> None:
        """Put a process that was started suspended into the box, and only then let it run."""
        if not self._k.AssignProcessToJobObject(self._h, int(proc._handle)):
            proc.kill()
            raise OSError(_last_error(), "could not put the agent in its job")
        if self._nt.NtResumeProcess(int(proc._handle)) < 0:
            proc.kill()
            raise OSError("the program could not be woken up in its job")

    def end(self) -> None:
        with self._lock:                            # a handle closed twice could be somebody else's by then
            h, self._h = self._h, None
        if h:
            self._k.TerminateJobObject(h, 137)
            self._k.CloseHandle(h)
