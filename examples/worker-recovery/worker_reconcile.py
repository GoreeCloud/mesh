# SPDX-License-Identifier: Apache-2.0
"""Operator-only settlement of an orphaned synthetic lease; starts no worker."""
import sys
from pathlib import Path

if __name__ == "__main__":
    # Isolated Python excludes the script directory. Trust only our sibling modules.
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from worker_ledger import Ledger, Unavailable
from worker_presence import announced, hold


def reconcile(directory):
    """Clear a lease only once the kernel shows its whole launch has ended.

    Returns True if a lease was settled as a failure, or False if none was
    outstanding. Anything uncertain raises Unavailable and changes nothing.
    """
    ledger = Ledger(directory, create=False)
    # Holding the lock also excludes a new launch until settlement commits.
    with hold(directory, create=False) as fd:
        return ledger.settle_orphan(announced(fd))


def main():
    if len(sys.argv) != 2:
        return 1
    try:
        settled = reconcile(sys.argv[1])
    except Exception:
        # Never expose paths, ledger details or lease identifiers.
        return 1
    print("MESH_ORPHAN_SETTLED" if settled else "MESH_NO_OUTSTANDING_LEASE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
