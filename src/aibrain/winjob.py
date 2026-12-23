"""Windows only: a "job" is a box around a process and everything it starts. Closing the box ends all of them.

The brain holds the only handle, so if the brain dies, Windows itself closes the box and the agent dies too.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as w

KILL_ON_CLOSE, ACTIVE_LIMIT, JOB_MEMORY = 0x2000, 0x8, 0x200
SUSPENDED = 0x4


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


class Job:
    def __init__(self, memory_mb: int, processes: int) -> None:
        self._k = k = ctypes.WinDLL("kernel32", use_last_error=True)        # type: ignore[attr-defined]
        k.CreateJobObjectW.restype = w.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        k.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        k.CloseHandle.argtypes = [w.HANDLE]
        self._h = k.CreateJobObjectW(None, None)
        info = _Extended()
        info.Basic.LimitFlags = KILL_ON_CLOSE | ACTIVE_LIMIT | JOB_MEMORY
        info.Basic.ActiveProcessLimit = processes
        info.JobMemoryLimit = memory_mb << 20
        if not self._h or not k.SetInformationJobObject(self._h, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error(), "could not make a Windows job")          # type: ignore[attr-defined]

    def adopt(self, proc) -> None:
        """Put a process that was started suspended into the box, and only then let it run."""
        if not self._k.AssignProcessToJobObject(self._h, int(proc._handle)):
            proc.kill()
            raise OSError(ctypes.get_last_error(), "could not put the agent in its job")     # type: ignore[attr-defined]
        nt = ctypes.WinDLL("ntdll")                                                           # type: ignore[attr-defined]
        nt.NtResumeProcess.argtypes = [w.HANDLE]
        nt.NtResumeProcess(int(proc._handle))

    def end(self) -> None:
        self._k.TerminateJobObject(self._h, 137)
