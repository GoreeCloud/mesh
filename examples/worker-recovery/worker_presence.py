# SPDX-License-Identifier: Apache-2.0
"""Kernel-observed presence of one fixed-code worker launch, Linux only.

The coordinator, watchdog and worker share one open file description that
holds an exclusive flock. The kernel releases it only after the last of them
has exited or closed it, so no timeout or process ID is trusted. Never call
LOCK_UN on it: that would release the lock for every remaining holder.
"""
import fcntl
import hashlib
import hmac
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path

from worker_ledger import Unavailable

NAME = "worker.presence"
DIGEST_BYTES = 64
RECORD_BYTES = 2 * DIGEST_BYTES
# Neither value can equal a SHA-256 hex digest.
NO_LEASE = "-" * DIGEST_BYTES
NO_HOST = "-" * DIGEST_BYTES


def host_binding(boot):
    """Name one boot of this machine without storing its machine ID."""
    try:
        machine = Path("/etc/machine-id").read_text().strip()
    except (OSError, UnicodeError):
        machine = ""
    if not re.fullmatch(r"[0-9a-f]{32}", machine):
        return NO_HOST  # Launches still work; reboot recovery will refuse.
    return hmac.new(machine.encode(), b"goreecloud.mesh.presence.v1\0" + boot.encode(),
                    hashlib.sha256).hexdigest()


def is_host_boot(binding, boot):
    expected = host_binding(boot)
    return expected != NO_HOST and hmac.compare_digest(expected, binding)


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
        if create and info.st_size == 0:
            _sync_directory(path.parent)
        yield fd
    finally:
        os.close(fd)


def _sync_directory(directory):
    # A new file's name must survive a power loss along with its content.
    try:
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        raise Unavailable("presence unavailable") from None


def announce(fd, digest, boot):
    """Durably name the lease this lock covers, before its admission commits."""
    data = (digest + host_binding(boot)).encode("ascii")
    if len(data) != RECORD_BYTES or os.pwrite(fd, data, 0) != RECORD_BYTES:
        raise Unavailable("presence unavailable")
    os.ftruncate(fd, RECORD_BYTES)
    os.fsync(fd)


def announced(fd):
    """Return (lease digest, host binding), or empty values if malformed."""
    # One extra byte detects unexpected trailing content.
    data = os.pread(fd, RECORD_BYTES + 1, 0)
    if len(data) != RECORD_BYTES or not re.fullmatch(rb"[0-9a-f-]+", data):
        return "", ""
    text = data.decode("ascii")
    return text[:DIGEST_BYTES], text[DIGEST_BYTES:]
