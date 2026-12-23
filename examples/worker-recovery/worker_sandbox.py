# SPDX-License-Identifier: Apache-2.0
"""Fixed synthetic worker that confines itself before doing anything.

Linux x86-64 only. After enter(), the process can compute, use private
memory, sleep and exit. In status mode it can also read its standard input,
and nothing else. Every other system call fails with EPERM, including any use
of the inherited presence descriptor. If confinement cannot be
established the worker exits unsuccessfully; there is no unconfined fallback.
"""
import ctypes
import errno
import os
import platform
import resource
import signal
import socket
import struct
import sys
import time
from pathlib import Path

# Isolated Python excludes the script directory. Trust only our sibling module.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from worker_status import MAX_FRAME, project

MODES = ("ok", "hang", "status")
DEGRADED = 10  # Exit code; zero is ready and anything else is unavailable.
MEMORY_BYTES = 128 * 1024 * 1024
CPU_SECONDS = 2

# System call numbers and audit architecture for x86-64.
ARCH = 0xC000003E
READ, MMAP, MPROTECT = 0, 9, 10
ALLOWED = {
    11: "munmap", 12: "brk", 15: "rt_sigreturn", 24: "sched_yield",
    25: "mremap", 28: "madvise", 60: "exit", 202: "futex",
    228: "clock_gettime", 230: "clock_nanosleep", 231: "exit_group",
}
PROT_EXEC, MAP_ANONYMOUS = 4, 0x20

# Classic BPF opcodes, seccomp return values and seccomp_data offsets.
LOAD, JUMP_EQ, JUMP_SET, RETURN = 0x20, 0x15, 0x45, 0x06
KILL, ALLOW = 0x80000000, 0x7FFF0000
DENY = 0x00050000 | errno.EPERM
NR, ARCH_AT = 0, 4


def argument(n):
    return 16 + 8 * n  # Low half; these flags all fit in 32 bits.


def program(source=False):
    """Return the filter as (code, jump if true, jump if false, value)."""
    code = [(LOAD, 0, 0, ARCH_AT), (JUMP_EQ, 1, 0, ARCH), (RETURN, 0, 0, KILL),
            (LOAD, 0, 0, NR)]
    for number in sorted(ALLOWED):
        code += [(JUMP_EQ, 0, 1, number), (RETURN, 0, 0, ALLOW)]
    if source:
        # Standard input only. The kernel also uses just the low half.
        code += [(JUMP_EQ, 0, 4, READ), (LOAD, 0, 0, argument(0)), (JUMP_EQ, 0, 1, 0),
                 (RETURN, 0, 0, ALLOW), (RETURN, 0, 0, DENY)]
    # Anonymous, non-executable memory only: no file, so also no writing to
    # the presence file through a shared mapping.
    code += [(JUMP_EQ, 0, 7, MMAP),
             (LOAD, 0, 0, argument(2)), (JUMP_SET, 0, 1, PROT_EXEC), (RETURN, 0, 0, DENY),
             (LOAD, 0, 0, argument(3)), (JUMP_SET, 0, 1, MAP_ANONYMOUS), (RETURN, 0, 0, ALLOW),
             (RETURN, 0, 0, DENY)]
    code += [(JUMP_EQ, 0, 4, MPROTECT),
             (LOAD, 0, 0, argument(2)), (JUMP_SET, 0, 1, PROT_EXEC), (RETURN, 0, 0, DENY),
             (RETURN, 0, 0, ALLOW)]
    return code + [(RETURN, 0, 0, DENY)]


class _Program(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ushort), ("code", ctypes.c_void_p)]


def enter(parent, source=False):
    """Confine this single-threaded process for good, or raise."""
    if sys.platform != "linux" or platform.machine() != "x86_64" or sys.maxsize < 2**32:
        raise RuntimeError("unsupported platform")
    libc = ctypes.CDLL(None, use_errno=True)

    def prctl(option, value, pointer=None):
        if libc.prctl(ctypes.c_int(option), ctypes.c_ulong(value), pointer,
                      ctypes.c_ulong(0), ctypes.c_ulong(0)) != 0:
            raise OSError(ctypes.get_errno(), "confinement unavailable")

    for limit, value in ((resource.RLIMIT_AS, MEMORY_BYTES), (resource.RLIMIT_CPU, CPU_SECONDS),
                         (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0)):
        resource.setrlimit(limit, (value, value))
    prctl(4, 0)  # PR_SET_DUMPABLE: same-user processes cannot attach.
    prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG: never outlive the watchdog.
    if os.getppid() != parent:
        raise RuntimeError("watchdog already gone")
    prctl(38, 1)  # PR_SET_NO_NEW_PRIVS, required for an unprivileged filter.
    code = b"".join(struct.pack("=HBBI", *step) for step in program(source))
    buffer = ctypes.create_string_buffer(code, len(code))
    filt = _Program(len(code) // 8, ctypes.cast(buffer, ctypes.c_void_p))
    prctl(22, 2, ctypes.byref(filt))  # PR_SET_SECCOMP, SECCOMP_MODE_FILTER


def confined():
    """Confirm the filter with calls that are harmless if it is missing."""
    for attempt in (lambda: os.open("/", os.O_RDONLY), socket.socket, lambda: os.dup(0),
                    lambda: os.kill(os.getpid(), 0)):
        try:
            attempt()
        except PermissionError:
            continue
        return False
    return True


def owner_status():
    frame = b""
    while len(frame) <= MAX_FRAME:
        data = os.read(0, MAX_FRAME + 1 - len(frame))
        if not data:
            return project(frame, time.time())
        frame += data
    return None


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in MODES:
        return 2
    # Untrusted owner bytes are read only after confinement is confirmed.
    enter(int(sys.argv[2]), source=sys.argv[1] == "status")
    if not confined():
        return 3
    if sys.argv[1] == "status":
        return {"ok": 0, "degraded": DEGRADED}.get(owner_status(), 5)
    if sys.argv[1] == "hang":
        time.sleep(60)
    return 0


if __name__ == "__main__":
    code = 4
    try:
        code = main()
    except BaseException:
        pass  # No traceback or host detail.
    # Ordinary interpreter shutdown would need calls that are now denied.
    os._exit(code)
