"""The cage: where the agent runs. No network, no user files, an empty environment, limits on memory and processes.

  bwrap   Linux, and Linux inside Windows (WSL). A new, empty view of the machine made by the kernel (bubblewrap), with a
          filter for risky system calls. Used in all our tests.
  docker  Windows, Mac, Linux. Needs Docker.
  gvisor  Linux. Docker with gVisor, which puts a second, small kernel between the agent and the real one. Never run by us.
  none    NOT a cage: only an empty environment and an empty folder. For the scripted test agents.
"""
from __future__ import annotations

import atexit
import functools
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import seccomp
from .util import IS_WIN, Refused

IMAGE = "aibrain-cage:1"
MEMORY_MB, PROCESSES, CPU_SECONDS, FILE_MB = 1024, 64, 3600, 64
TOGETHER_MB = 2048                                  # an agent and everything it has started


@dataclass
class Caged:
    argv: list[str]
    env: dict[str, str]
    cwd: str | None = None
    docker_name: str | None = None
    filter: bytes | None = None                     # for system calls, see seccomp.py
    kind: str = "none"
    extra: dict = field(default_factory=dict)


def _bwrap_works() -> bool:
    exe = shutil.which("bwrap")
    if not exe:
        return False
    try:
        return subprocess.run([exe, "--unshare-all", "--ro-bind", "/", "/", "true"], capture_output=True,
                              timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@functools.lru_cache(maxsize=None)
def _bwrap_knows(option: str) -> bool:
    """Older versions (Ubuntu 22.04 has 0.6) lack some options."""
    return option in subprocess.run(["bwrap", "--help"], capture_output=True, text=True).stdout


def _docker_works() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _gvisor_works() -> bool:
    if not _docker_works():
        return False
    try:
        return '"runsc"' in subprocess.run(["docker", "info", "--format", "{{json .Runtimes}}"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return False


def pick(kind: str = "auto") -> str:
    """Which cage to use. "auto" never falls back to "none": without a real cage the answer is no."""
    if kind in ("none", "off"):                     # "off": no programs are started at all
        return kind
    if kind in ("auto", "bwrap") and not IS_WIN and _bwrap_works():
        return "bwrap"
    if kind in ("auto", "docker") and _docker_works():
        return "docker"
    if kind == "gvisor":                            # asked for by name, so nothing weaker may take its place
        if _gvisor_works():
            return "gvisor"
        raise Refused("gVisor is not ready here. It needs Docker, the image (docker build -t aibrain-cage:1 .devcontainer/cage) and gVisor's runtime 'runsc'.")
    raise Refused("No working cage found. On Windows use WSL with 'sudo apt install bubblewrap', or build the Docker "
                  "image with: docker build -t aibrain-cage:1 .devcontainer/cage")


def wrap(kind: str, argv: list[str], files: Path | None = None, work: Path | None = None, name: str = "x") -> Caged:
    """`files` is shown read-only as /agent. `work`, only for approved commands, is shown read-write as /work."""
    if kind == "bwrap":
        out = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--cap-drop", "ALL",
               "--hostname", "cage", "--ro-bind", "/usr", "/usr"]
        for d in ("/lib", "/lib64", "/lib32", "/bin", "/sbin"):
            if os.path.islink(d):
                out += ["--symlink", os.readlink(d), d]
            elif os.path.isdir(d):
                out += ["--ro-bind", d, d]
        for f in ("/etc/ld.so.cache", "/etc/alternatives"):
            if os.path.exists(f):
                out += ["--ro-bind", f, f]
        out += ["--proc", "/proc", "--dev", "/dev", *(["--size", str(FILE_MB << 20)] if _bwrap_knows("--size") else []), "--tmpfs", "/tmp"]
        if files:
            out += ["--ro-bind", str(files), "/agent"]
        if work:
            out += ["--bind", str(work), "/work"]
        out += ["--chdir", "/work" if work else "/tmp", "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp"]
        limits = ["prlimit", f"--as={MEMORY_MB << 20}", f"--cpu={CPU_SECONDS}", f"--fsize={FILE_MB << 20}",
                  "--nofile=256", "--core=0"] if shutil.which("prlimit") else []
        python = os.path.realpath(sys.executable)
        exe = python if python.startswith("/usr/") else "/usr/bin/python3"
        inside = ["prlimit", f"--nproc={PROCESSES}"] if limits and _counts_per_cage() else []
        program = seccomp.program()
        out += ["--seccomp", "{filter}"] if program else []
        return Caged(limits + out + ["--"] + inside + _python(argv, exe), {"PATH": "/usr/bin:/bin"}, kind=kind, filter=program)
    if kind == "off":
        raise Refused("There is no cage on this computer, so no programs are started. See docs/WINDOWS.md.")
    if kind in ("docker", "gvisor"):
        cname = f"aibrain-{name}"
        out = ["docker", "run", *(["--runtime", "runsc"] if kind == "gvisor" else []), "--rm", "-i", "--name", cname, "--network", "none", "--read-only", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--pids-limit", str(PROCESSES), "--memory", f"{MEMORY_MB}m",
               "--memory-swap", f"{MEMORY_MB}m", "--cpus", "1", "--user", "65534:65534",
               "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m", "--workdir", "/work" if work else "/tmp"]
        if files:
            out += ["--mount", f"type=bind,source={files},target=/agent,readonly"]
        if work:
            out += ["--mount", f"type=bind,source={work},target=/work"]
        return Caged(out + [IMAGE] + _python(argv, "python3"), dict(os.environ), docker_name=cname, kind=kind)
    if kind == "none":
        keep = {k: os.environ[k] for k in ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR") if k in os.environ} if IS_WIN else \
            {"PATH": "/usr/bin:/bin"}               # Windows programs do not start without SYSTEMROOT; it is no secret
        real = [str(files / a[len("/agent/"):]) if files and a.startswith("/agent/") else a for a in argv]
        return Caged(_python(real, sys.executable), keep, cwd=str(work or _empty_folder()), kind=kind)
    raise Refused(f"unknown cage {kind!r}")


def start(c: Caged, **pipes) -> subprocess.Popen:
    """Starts a caged program on Linux. (For Windows see brain.py: there it needs a job first.)"""
    if c.filter is None:
        return subprocess.Popen(c.argv, env=c.env, cwd=c.cwd, start_new_session=True, close_fds=True, **pipes)
    fd = os.memfd_create("filter")                  # type: ignore[attr-defined,unused-ignore]      # bubblewrap reads the filter from an open file
    try:
        os.write(fd, c.filter)
        os.lseek(fd, 0, os.SEEK_SET)
        argv = [str(fd) if a == "{filter}" else a for a in c.argv]
        return subprocess.Popen(argv, env=c.env, cwd=c.cwd, start_new_session=True, close_fds=True, pass_fds=(fd,), **pipes)
    finally:
        os.close(fd)


def end(proc: subprocess.Popen, c: Caged) -> None:
    """Ends a caged program and everything it has started."""
    if c.docker_name:                               # ending "docker run" would leave the container at work
        subprocess.run(["docker", "kill", c.docker_name], capture_output=True)
    if IS_WIN and "job" in c.extra:
        c.extra["job"].end()
    elif not IS_WIN and proc.returncode is None:    # once it has been collected, its number may belong to another program
        try:
            os.killpg(proc.pid, 9)                  # type: ignore[attr-defined,unused-ignore]
        except OSError:
            pass
    if proc.poll() is None:
        proc.kill()


def memory_of(pids: list[int]) -> dict[int, float]:
    """MB of memory in use by each of these programs together with everything it has started. One look at /proc for all."""
    page, use, children = os.sysconf("SC_PAGE_SIZE") / 2**20, {}, {}        # type: ignore[attr-defined,unused-ignore,var-annotated]
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                with open(f"/proc/{d}/stat", "rb") as fh:
                    tail = fh.read().rsplit(b")", 1)[1].split()
            except (OSError, IndexError):
                continue
            use[int(d)] = int(tail[21]) * page
            children.setdefault(int(tail[1]), []).append(int(d))
    out = {}
    for pid in pids:
        todo, total = [pid], 0.0
        while todo:
            p = todo.pop()
            total += use.get(p, 0.0)
            todo += children.get(p, [])
        out[pid] = total
    return out


def _empty_folder() -> str:
    d = tempfile.mkdtemp(prefix="agent-")
    atexit.register(shutil.rmtree, d, ignore_errors=True)
    return d


def _counts_per_cage() -> bool:
    """Since Linux 5.14 the process limit is counted separately for each cage. Before that it counts the whole user."""
    try:
        major, minor = (int(x) for x in platform.release().split(".")[:2])
        return (major, minor) >= (5, 14)
    except (ValueError, AttributeError):
        return False


def _python(argv: list[str], exe: str) -> list[str]:
    return [exe if a == "{python}" else a for a in argv]
