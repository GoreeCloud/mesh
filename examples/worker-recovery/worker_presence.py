# SPDX-License-Identifier: Apache-2.0
"""Kernel-observed presence of one fixed-code worker launch, Linux only.

The coordinator, watchdog and worker share one open file description that
holds an exclusive flock. The kernel releases it only after the last of them
has exited or closed it, so no timeout or process ID is trusted. Never call
LOCK_UN on it: that would release the lock for every remaining holder.
"""
import fcntl
import os
import stat
from contextlib import contextmanager
from pathlib import Path

from worker_ledger import Unavailable

NAME = "worker.presence"
DIGEST_BYTES = 64


@contextmanager
def hold(directory, *, create):
    """Yield the locked descriptor, or refuse at once while anyone holds it.

    Callers validate the private directory first, by opening its ledger.
    """
    path = Path(directory) / NAME
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | (os.O_CREAT if create else 0)
    try:
        fd = os.open(path, flags, 0o600)
    except OSError:
        raise Unavailable("presence unavailable") from None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            info, named = os.fstat(fd), path.lstat()
        except OSError:
            raise Unavailable("presence held") from None
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or (info.st_dev, info.st_ino) != (named.st_dev, named.st_ino)):
            raise Unavailable("private presence file required")
        yield fd
    finally:
        os.close(fd)


def announce(fd, digest):
    """Durably name the lease this lock covers, before its admission commits."""
    data = digest.encode("ascii")
    if len(data) != DIGEST_BYTES or os.pwrite(fd, data, 0) != DIGEST_BYTES:
        raise Unavailable("presence unavailable")
    os.ftruncate(fd, DIGEST_BYTES)
    os.fsync(fd)


def announced(fd):
    # One extra byte detects unexpected trailing content.
    return os.pread(fd, DIGEST_BYTES + 1, 0).decode("ascii", "replace")
