# SPDX-License-Identifier: Apache-2.0
"""Operator-only recovery of a synthetic worker ledger; starts no worker."""
import sys
from pathlib import Path

if __name__ == "__main__":
    # Isolated Python excludes the script directory. Trust only our sibling modules.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from worker_ledger import Ledger, Unavailable
from worker_presence import NO_LEASE, announce, announced, hold, is_host_boot


def reconcile(directory):
    """Clear a lease only once the kernel shows its whole launch has ended.

    Returns True if a lease was settled as a failure, or False if none was
    outstanding. Anything uncertain raises Unavailable and changes nothing.
    """
    ledger = Ledger(directory, create=False)
    # Holding the lock also excludes a new launch until settlement commits.
    with hold(directory, create=False) as fd:
        return ledger.settle_orphan(announced(fd)[0])


def advance_boot(directory):
    """Carry a ledger from an earlier boot of this machine into this one.

    Returns True if the ledger moved, or False if it was already current.
    An outstanding lease is settled as a failure. Refusals change nothing.
    """
    ledger = Ledger(directory, create=False)
    with hold(directory, create=False) as fd:
        lease, binding = announced(fd)
        moved = ledger.advance_boot(lambda epoch: is_host_boot(binding, epoch))
        # If this write is interrupted, a rerun on the same boot repeats it.
        # Without a move, keep the name of a lease that may be outstanding.
        if moved or (lease and not is_host_boot(binding, ledger.boot)):
            announce(fd, NO_LEASE if moved else lease, ledger.boot)
        return moved


def main():
    args = sys.argv[1:]
    after_reboot = args[:1] == ["--after-reboot"]
    if len(args) != 1 + after_reboot:
        return 1
    try:
        if after_reboot:
            result = "MESH_BOOT_ADVANCED" if advance_boot(args[1]) else "MESH_BOOT_CURRENT"
        else:
            result = "MESH_ORPHAN_SETTLED" if reconcile(args[0]) else "MESH_NO_OUTSTANDING_LEASE"
    except Exception:
        # Never expose paths, ledger details or lease identifiers.
        return 1
    print(result, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
