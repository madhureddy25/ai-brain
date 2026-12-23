"""A filter for system calls: a small program that Linux runs before every call a caged program makes to the kernel.

The cage already takes away the network, the files and all special rights. This takes away the rarely used, risky doors of
the kernel itself, through which programs have broken out of cages before: tracing other programs, mounting, new
namespaces, loading kernel code, the kernel's key store, io_uring and others. Such a call simply fails with "not permitted".

Written for bubblewrap's --seccomp. Tested on x86-64. The numbers for 64-bit ARM were compared with the kernel's list, but
the filter was not run there.
"""
from __future__ import annotations

import platform
import struct

EPERM, ENOSYS = 1, 38
ALLOW, KILL, ERRNO = 0x7FFF0000, 0x80000000, 0x00050000
LOAD, EQUAL, AT_LEAST, ANY_BIT, RETURN = 0x20, 0x15, 0x35, 0x45, 0x06
NEW_NAMESPACES = 0x7E020000                         # all CLONE_NEW... flags together
TYPE_INTO_TERMINAL = (0x5412, 0x541C)               # TIOCSTI, TIOCLINUX

# name: (x86-64, 64-bit ARM). None: that machine does not have it.
DENIED: dict[str, tuple[int | None, int | None]] = {
    "ptrace": (101, 117), "process_vm_readv": (310, 270), "process_vm_writev": (311, 271), "kcmp": (312, 272), "pidfd_getfd": (438, 438),
    "mount": (165, 40), "umount2": (166, 39), "pivot_root": (155, 41), "chroot": (161, 51), "open_tree": (428, 428), "move_mount": (429, 429),
    "fsopen": (430, 430), "fsconfig": (431, 431), "fsmount": (432, 432), "fspick": (433, 433), "mount_setattr": (442, 442),
    "setns": (308, 268), "unshare": (272, 97), "keyctl": (250, 219), "add_key": (248, 217), "request_key": (249, 218),
    "bpf": (321, 280), "perf_event_open": (298, 241), "userfaultfd": (323, 282),
    "init_module": (175, 105), "finit_module": (313, 273), "delete_module": (176, 106), "kexec_load": (246, 104), "kexec_file_load": (320, 294),
    "io_uring_setup": (425, 425), "io_uring_enter": (426, 426), "io_uring_register": (427, 427),
    "open_by_handle_at": (304, 265), "name_to_handle_at": (303, 264), "fanotify_init": (300, 262),
    "reboot": (169, 142), "swapon": (167, 224), "swapoff": (168, 225), "acct": (163, 89), "syslog": (103, 116), "quotactl": (179, 60),
    "settimeofday": (164, 170), "clock_settime": (227, 112), "clock_adjtime": (305, 266), "adjtimex": (159, 171),
    "sethostname": (170, 161), "setdomainname": (171, 162), "personality": (135, 92),
    "iopl": (172, None), "ioperm": (173, None), "modify_ldt": (154, None), "uselib": (134, None), "lookup_dcookie": (212, 18), "vhangup": (153, 58),
}
MACHINES = {"x86_64": (0, 0xC000003E, 56, 435, 16), "aarch64": (1, 0xC00000B7, 220, 435, 29)}     # column, code, clone, clone3, ioctl


def _step(code: int, value: int, yes: int = 0, no: int = 0) -> bytes:
    return struct.pack("=HBBI", code, yes, no, value)


def program(machine: str | None = None) -> bytes | None:
    """The filter for this machine, or None if there is no table for it."""
    if (machine or platform.machine()) not in MACHINES:
        return None
    column, arch, clone, clone3, ioctl = MACHINES[machine or platform.machine()]
    numbers = sorted(n[column] for n in DENIED.values() if n[column] is not None)          # type: ignore[type-var]
    # The end of the program, counted from its first line:   not permitted / does not exist / allowed / end the program
    ends = [_step(RETURN, ERRNO | EPERM), _step(RETURN, ERRNO | ENOSYS), _step(RETURN, ALLOW), _step(RETURN, KILL)]
    body: list[tuple[int, int, str | None, str | None]] = [
        (LOAD, 4, None, None), (EQUAL, arch, None, "kill"),                 # another kind of machine code: end it
        (LOAD, 0, None, None), (AT_LEAST, 0x40000000, "deny", None),        # the second numbering of x86 (x32) would slip past the list
        *((EQUAL, int(n), "deny", None) for n in numbers if n is not None),
        (EQUAL, clone3, "missing", None),                                   # its flags cannot be read here. "Does not exist" makes programs
        (EQUAL, clone, "clone", None), (EQUAL, ioctl, "ioctl", "allow"),    # use the older call, whose flags can
        (LOAD, 16, None, None), (ANY_BIT, NEW_NAMESPACES, "deny", "allow"),
        (LOAD, 24, None, None), (EQUAL, TYPE_INTO_TERMINAL[0], "deny", None), (EQUAL, TYPE_INTO_TERMINAL[1], "deny", "allow")]
    n = len(body)
    where = {"deny": n, "missing": n + 1, "allow": n + 2, "kill": n + 3, "clone": n - 5, "ioctl": n - 3}
    out = b""
    for i, (code, value, yes, no) in enumerate(body):
        out += _step(code, value, where[yes] - i - 1 if yes else 0, where[no] - i - 1 if no else 0)
    return out + b"".join(ends)
